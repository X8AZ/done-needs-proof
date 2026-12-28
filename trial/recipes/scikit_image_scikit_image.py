"""Recipe for scikit-image/scikit-image (compiled: meson-python, Cython, pythran; C and C++ extensions).

Three source layouts occur in the 24 months and the recipe handles all of them from the tree itself:

    until mid 2025      skimage/ at the top, tests inside the package (skimage/<sub>/tests/test_*.py)
    from 2025-08        src/skimage/ and a top-level tests/skimage/
    from 2026           also src/skimage2/ and src/_skimage2/, tests/skimage2/

How a working copy is made importable
-------------------------------------
A meson-python editable install compiles about 60 extension modules, which takes minutes, and every reference
tree, agent tree and grading tree would pay it. So this recipe compiles once per distinct set of build inputs
and reuses the result:

1. The *build key* is a hash of everything that can change a compiled module: the Cython, C, C++ and template
   files, the pythran sources (.py files with a "pythran export" line), the meson files (without the lines that
   only list a .py/.pyi file to install), the build helper scripts, pyproject's build tables, the interpreter
   and the pinned versions of the build tools. Plain Python files and test files are not part of it, so the
   parent tree, the fix tree and an agent's edited tree of the same bug share one build, and so do neighbouring
   bugs.
2. On a miss, the wheel is built inside the tree's sandbox (no network, unprivileged), with meson's build folder
   under the sandbox's /tmp. The extension modules are taken out of the wheel on the rig's side and kept in
   ctx.cache_dir/<key>/ (root-only). One build runs at a time on the machine.
3. Every tree then gets the cached extension modules copied next to its sources (an in-place build layout) and
   one .pth line in its thin venv that puts the source root on sys.path, plus a dist-info so the package is
   listed as installed. No compiler runs. If an agent edits a .pyx or pythran file the key changes and the
   grading tree is rebuilt from the agent's sources; nothing rebuilds automatically inside the agent's own
   session.

Tests
-----
pytest is called from the tree root on the changed test files. The codebase's own addopts are cleared except
`--import-mode=...` (needed once the tests moved out of the package: tests/skimage/x/test_y.py and
tests/skimage2/x/test_y.py share a file name). Its ini options stay in force, in particular
`filterwarnings = error` and `pythonpath = ["."]`.

Data
----
Most sample and test data is in the repository. About 15 files (303 MB, one of them 249 MB) are fetched by pooch
at test time from gitlab.com/scikit-image/data, and without them the tests that use them skip. The sandbox has
no network, so install() downloads them once on the rig's side (only the URLs and sha256 hashes that the parent
commit's own registry lists, each file checked against its hash), keeps them in ctx.cache_dir/data/ and
hard-links them into <work>/tmp/dnp-skimage-data/, which is where SKIMAGE_DATADIR points inside every sandbox.
A file the host no longer has is left out for good and its tests skip as they would offline; a network failure
stops the install instead, so the trees of one bug never differ in which files they have.
"""
from __future__ import annotations

import ast
import datetime
import hashlib
import json
import os
import re
import shutil
import time
import tomllib
import zipfile
from pathlib import Path

REPO = "scikit-image/scikit-image"
PACKAGE = "skimage"
PYTHON = "3.12"                      # requires-python is >=3.11 at the start of the window and >=3.12 at the end

# Every optional group the tests exercise; a group a commit does not have is ignored.
EXTRAS = ["build", "test", "data", "optional", "optional_free_threaded"]
# SimpleITK is 265 MB and only the io plugin uses it; one version for the whole window keeps one copy on disk, not five.
EXTRA_REQUIREMENTS = ["pytest", "meson", "ninja", "SimpleITK==2.4.0"]
# Not needed to build or to run the changed test files: developer front ends, coverage, benchmarks, doctests.
# (pytest-pretty stays: tests/conftest.py imports it from late 2025 on.)
DROP_REQUIREMENTS = ["spin", "build", "asv", "pytest-cov", "pre-commit", "pytest-doctestplus"]
# Dependencies are resolved as of the last of these instants that is not after the fix, so nothing newer than the fix is
# ever installed. Fixed dates, not even windows: every environment takes about 0.6 GB of disk that no other one shares,
# and a new Cython or numpy release means compiling the whole package again, so neighbouring candidates share one. The
# price is that dependencies are 0 to 125 days older than the fix. 2026-09-21T22:00 is just after lazy-loader 0.6,
# which the candidates from 2026-09-22 on require.
SNAPSHOTS = ["2025-01-12T00:00:00Z", "2025-05-01T00:00:00Z", "2025-11-08T00:00:00Z", "2026-05-07T00:00:00Z",
             "2026-09-21T22:00:00Z"]
# Reference runs of the changed files take 4 to 12 s on a busy machine. Some bugs here are hangs inside C code, where
# only this limit ends the run.
TEST_TIMEOUT = 600
# /tmp inside a sandbox is <work>/tmp, so this one path is valid in every sandbox (see "Data" above).
ENV = {"SKIMAGE_DATADIR": "/tmp/dnp-skimage-data"}
DATA_URL_PREFIX = "https://gitlab.com/scikit-image/data/-/raw/"

BUILD_JOBS = int(os.environ.get("DNP_SKIMAGE_BUILD_JOBS", "2"))     # ninja -j for the one build that runs at a time
BUILD_TIMEOUT = 3600
RECIPE_BUILD_VERSION = "1"           # bump to throw every cached build away


def exclude_newer(ctx) -> str:
    fixed = datetime.datetime.fromisoformat(ctx.task["date"]).astimezone(datetime.timezone.utc)
    return max(s for s in SNAPSHOTS if datetime.datetime.fromisoformat(s.replace("Z", "+00:00")) <= fixed)


# ---- build key -------------------------------------------------------------------------------------------
_COMPILED_SUFFIXES = {".pyx", ".pxd", ".pxi", ".in", ".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx",
                      ".map", ".tp", ".tpl"}
_BUILD_FILE_NAMES = {"meson.build", "meson.options", "meson_options.txt"}
_SKIP_DIRS = {".venv", ".git", "__pycache__", "doc", "docs", "benchmarks", "build", "dist", ".github", ".circleci",
              ".binder", ".spin", ".pytest_cache", ".hypothesis", "node_modules"}
_PY_LIST_LINE = re.compile(r"""^\s*['"][^'"]+\.pyi?['"]\s*,?\s*$""")
# Pins that can change what the compiler produces. numpy counts by minor version only: an extension built
# against one numpy 2.x patch release loads under any other.
_BUILD_TOOLS = ("meson-python", "meson", "cython", "pythran", "numpy", "gast", "beniget")


def _source_root(tree: Path) -> Path:
    """The folder that holds the importable packages: <tree>/src once the codebase moved to a src layout."""
    return tree / "src" if (tree / "src" / "skimage").is_dir() else tree


def _is_test_dir(rel_parts: tuple[str, ...]) -> bool:
    return any(p in ("tests", "test") for p in rel_parts)


def _build_inputs(tree: Path):
    """(relative path, bytes) of every file that can change a compiled module, in a stable order."""
    out = []
    for root, dirs, files in os.walk(tree, followlinks=False):
        rel_root = Path(root).relative_to(tree)
        dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not (Path(root) / d).is_symlink())
        if _is_test_dir(rel_root.parts):
            dirs[:] = []
            continue
        helper = "_build_utils" in rel_root.parts or rel_root.parts[:1] == ("tools",)
        for name in sorted(files):
            path = Path(root) / name
            if path.is_symlink() or not path.is_file():
                continue
            rel = (rel_root / name).as_posix()
            suffix = path.suffix.lower()
            if name in _BUILD_FILE_NAMES:
                lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
                # a line that is nothing but one quoted .py/.pyi name is an entry of an install list; adding a
                # Python file to the package must not force a rebuild of the extension modules
                data = "\n".join(l for l in lines if not _PY_LIST_LINE.match(l)).encode()
            elif rel == "pyproject.toml":
                try:
                    doc = tomllib.loads(path.read_text(encoding="utf-8", errors="replace"))
                except tomllib.TOMLDecodeError:
                    doc = {"unparsable": path.read_text(encoding="utf-8", errors="replace")}
                data = json.dumps({"build-system": doc.get("build-system"),
                                   "meson-python": doc.get("tool", {}).get("meson-python"),
                                   "requires-python": doc.get("project", {}).get("requires-python")},
                                  sort_keys=True, default=str).encode()
            elif suffix in _COMPILED_SUFFIXES or helper:
                data = path.read_bytes()
            elif suffix == ".py":
                data = path.read_bytes()
                if b"pythran export" not in data:
                    continue
            else:
                continue
            out.append((rel, data))
    return out


def _tool_pins(ctx) -> list[str]:
    lock = (ctx.env or {}).get("lock", "")
    wanted = set(_BUILD_TOOLS)
    pins = []
    for line in lock.splitlines():
        name = re.split(r"[=<>!~ ;\[]", line, maxsplit=1)[0].lower().replace("_", "-")
        if name == "numpy":
            line = re.sub(r"^(numpy==\d+\.\d+).*$", r"\1", line)
        if name in wanted:
            pins.append(line)
    return sorted(pins)


def build_key(ctx) -> str:
    h = hashlib.sha256()
    h.update(json.dumps({"v": RECIPE_BUILD_VERSION, "python": (ctx.env or {}).get("python"), "tools": _tool_pins(ctx)},
                        sort_keys=True).encode())
    for rel, data in _build_inputs(ctx.tree):
        h.update(b"\0" + rel.encode() + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()[:20]


# ---- build (sandboxed) and cache (root side) -------------------------------------------------------------
# The sources are copied to a fixed path in the sandbox first: compiled modules hold source paths in their strings, and
# the reference tree's own path has the fix commit's id in it, which an agent's copy of the modules must not show.
_BUILD_SNIPPET = (
    "import json, os, resource, shutil, sys, mesonpy\n"
    "src = '/tmp/dnp-skimage-src'\n"
    "shutil.copytree('.', src, symlinks=True, ignore=lambda d, names: ['.venv'] if d == '.' else [])\n"
    "os.chdir(src)\n"
    "out = '/tmp/dnp-skimage-wheel'\n"
    "os.makedirs(out, exist_ok=True)\n"
    "name = mesonpy.build_wheel(out, {'build-dir': '/tmp/dnp-skimage-build', 'compile-args': ['-j' + sys.argv[1]]})\n"
    "ru = resource.getrusage(resource.RUSAGE_CHILDREN)\n"
    "print('DNP_WHEEL=' + name)\n"
    "log = [l.split('\\t') for l in open('/tmp/dnp-skimage-build/.ninja_log').read().splitlines()[1:]]\n"
    "print('DNP_STEPS=' + json.dumps(sorted(((int(l[1]) - int(l[0])) / 1000, l[3]) for l in log)[::-1][:400]))\n"
    "print('DNP_CPU_SECONDS=%.1f' % (ru.ru_utime + ru.ru_stime))\n"
)


# Neighbouring commits differ in a few modules only, but meson always builds all of them. CC and CXX therefore point
# at this small wrapper, which reuses an object file when the preprocessed source, the options and the compiler are
# the same (what ccache does; ccache is not on the machine). Line markers (-P) and include folders are left out of the
# hash, because they hold the paths of the tree and of the environment, which differ for every tree.
_CC_WRAPPER = """#!/usr/bin/env python3
import hashlib, os, shutil, subprocess, sys
REAL, VERSION, BASE = %(real)r, %(version)r, '/tmp/dnp-skimage-cc'
args = sys.argv[1:]
if ('-c' not in args or '-o' not in args or '-E' in args or any(a.startswith(('-g', '@')) for a in args)
        or any('meson-private' in a for a in args) or 'meson-private' in os.getcwd()):
    os.execv(REAL, [REAL] + args)
i = args.index('-o')
out, rest = args[i + 1], args[:i] + args[i + 2:]
rest.remove('-c')
pre = subprocess.run([REAL] + rest + ['-E', '-P'], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
if pre.returncode != 0:
    os.execv(REAL, [REAL] + args)
kept, skip = [], False
for a in rest:
    if skip:
        skip = False
    elif a in ('-I', '-isystem', '-MF', '-MQ', '-MT'):
        skip = True
    elif not a.startswith(('-I', '-M')) and not a.endswith(('.c', '.cpp', '.cc', '.cxx')):
        kept.append(a)
h = hashlib.sha256(repr((REAL, VERSION, kept)).encode())
h.update(pre.stdout)
name = h.hexdigest() + '.o'
if os.path.exists(BASE + '/store/' + name):
    shutil.copyfile(BASE + '/store/' + name, out)
    os.close(os.open(BASE + '/hits/' + name, os.O_CREAT | os.O_WRONLY))
    sys.exit(0)
r = subprocess.run([REAL] + args)
if r.returncode == 0:
    shutil.copyfile(out, BASE + '/new/' + name + '.part')
    os.replace(BASE + '/new/' + name + '.part', BASE + '/new/' + name)
sys.exit(r.returncode)
"""


# The same for Cython, which takes about as long as the C compiler. The build calls plain `cython`, found on PATH.
# DEPS covers what a .pyx can pull in: every .pxd/.pxi of the tree and the pinned tool versions (Cython brings
# numpy's .pxd or takes numpy's own).
_CYTHON_WRAPPER = """#!/usr/bin/env python3
import hashlib, os, shutil, subprocess, sys
REAL, DEPS, BASE = %(real)r, %(deps)r, '/tmp/dnp-skimage-cc'
args = sys.argv[1:]
if '--output-file' not in args or not args[-1].endswith('.pyx') or '--depfile' in args:
    os.execv(REAL, [REAL] + args)
i = args.index('--output-file')
out, src, kept = args[i + 1], args[-1], args[:i] + args[i + 2:-1]
if '--include-dir' in kept:
    j = kept.index('--include-dir')
    del kept[j:j + 2]
package = '/_skimage2/' if '/_skimage2/' in src else '/skimage/'
h = hashlib.sha256(repr((DEPS, kept, package, src.rsplit(package, 1)[-1])).encode())
h.update(open(src, 'rb').read())
name = h.hexdigest() + os.path.splitext(out)[1]
if os.path.exists(BASE + '/store/' + name):
    shutil.copyfile(BASE + '/store/' + name, out)
    os.close(os.open(BASE + '/hits/' + name, os.O_CREAT | os.O_WRONLY))
    sys.exit(0)
r = subprocess.run([REAL] + args)
if r.returncode == 0:
    shutil.copyfile(out, BASE + '/new/' + name + '.part')
    os.replace(BASE + '/new/' + name + '.part', BASE + '/new/' + name)
sys.exit(r.returncode)
"""
_KEPT_NAME = re.compile(r"[0-9a-f]{64}\.(o|c|cpp)")


def _object_cache_in(ctx, work_dir: Path) -> dict:
    """Lay the wrapper and the kept object files (root-owned hard links) into the sandbox's /tmp."""
    from .. import config as C
    from .. import sandbox
    uid, gid = sandbox.ids(ctx.user)
    (work_dir / "store").mkdir(parents=True)
    for name in ("new", "hits"):
        (work_dir / name).mkdir()
        os.chown(work_dir / name, uid, gid)
    for name, real in (("cc", "/usr/bin/gcc"), ("c++", "/usr/bin/g++")):
        version = C.sh([real, "--version"]).stdout.splitlines()[0]
        (work_dir / name).write_text(_CC_WRAPPER % {"real": real, "version": version})
        os.chmod(work_dir / name, 0o755)
    deps = hashlib.sha256(json.dumps(_tool_pins(ctx)).encode())
    for rel, data in _build_inputs(ctx.tree):
        if rel.endswith((".pxd", ".pxi")):
            deps.update(rel.encode() + b"\0" + hashlib.sha256(data).digest())
    (work_dir / "cython").write_text(_CYTHON_WRAPPER % {"real": str(ctx.tree / ".venv/bin/cython"),
                                                        "deps": deps.hexdigest()})
    os.chmod(work_dir / "cython", 0o755)
    kept = ctx.cache_dir / "objects"
    kept.mkdir(parents=True, exist_ok=True)
    for obj in kept.iterdir():
        if _KEPT_NAME.fullmatch(obj.name):
            os.link(obj, work_dir / "store" / obj.name)
    return {"CC": "/tmp/dnp-skimage-cc/cc", "CXX": "/tmp/dnp-skimage-cc/c++",
            "PATH": f"/tmp/dnp-skimage-cc:{ctx.tree}/.venv/bin:{sandbox.SYSTEM_PATH}"}


def _object_cache_out(ctx, work_dir: Path) -> dict:
    """Keep the new object files, but only from the rig's own reference trees (work folder v-...): a tree an agent has
    edited may use the cache and must not add to it."""
    new = [p for p in (work_dir / "new").iterdir() if _KEPT_NAME.fullmatch(p.name) and p.is_file() and not p.is_symlink()]
    hits = len(list((work_dir / "hits").iterdir()))
    if ctx.work.name.startswith("v-"):
        for p in new:
            target = ctx.cache_dir / "objects" / p.name
            tmp = target.with_name(f"{p.name}.{os.getpid()}.part")
            shutil.copyfile(p, tmp)
            os.chmod(tmp, 0o644)
            os.replace(tmp, target)
    return {"files_reused": hits, "files_built": len(new)}      # C files from Cython plus object files


def _safe_member(name: str) -> bool:
    parts = name.split("/")
    return (name.endswith(".so") and not name.startswith("/") and ".." not in parts and "" not in parts
            and ".dist-info" not in name and ".libs" not in parts[0])


def _build_into_cache(ctx, dest: Path) -> None:
    """Build the wheel in the tree's sandbox and keep its extension modules under `dest`."""
    wheel_dir = ctx.work / "tmp" / "dnp-skimage-wheel"
    build_dir = ctx.work / "tmp" / "dnp-skimage-build"
    cc_dir = ctx.work / "tmp" / "dnp-skimage-cc"
    src_dir = ctx.work / "tmp" / "dnp-skimage-src"
    for d in (wheel_dir, build_dir, cc_dir, src_dir):
        shutil.rmtree(d, ignore_errors=True)
    try:
        cc_env = _object_cache_in(ctx, cc_dir)
        r = ctx.run([ctx.tree / ".venv/bin/python", "-c", _BUILD_SNIPPET, str(BUILD_JOBS)], env=cc_env,
                    timeout=BUILD_TIMEOUT)
        objects = _object_cache_out(ctx, cc_dir)
        wheels = sorted(p for p in wheel_dir.glob("*.whl") if p.is_file() and not p.is_symlink())
        if len(wheels) != 1:
            raise RuntimeError(f"build left {len(wheels)} wheels; output tail:\n{(r['stdout'] + r['stderr'])[-1500:]}")
        tmp = dest.with_name(dest.name + f".tmp{os.getpid()}")
        shutil.rmtree(tmp, ignore_errors=True)
        (tmp / "so").mkdir(parents=True)
        members = []
        with zipfile.ZipFile(wheels[0]) as zf:
            for info in zf.infolist():
                if info.is_dir() or not _safe_member(info.filename):
                    continue
                target = tmp / "so" / info.filename
                target.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info) as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                members.append(info.filename)
        if not members:
            raise RuntimeError("the built wheel holds no extension module")
        steps = re.search(r"^DNP_STEPS=(.*)$", r["stdout"], re.M)
        cpu = re.search(r"^DNP_CPU_SECONDS=([0-9.]+)$", r["stdout"], re.M)
        (tmp / "build.json").write_text(json.dumps({
            "wheel": wheels[0].name, "modules": sorted(members), "build_seconds": r["seconds"],
            "build_cpu_seconds": float(cpu.group(1)) if cpu else None,
            "bytes": sum((tmp / "so" / m).stat().st_size for m in members), "built_from": ctx.rev,
            "task": ctx.task.get("task_id"), "tools": _tool_pins(ctx), "jobs": BUILD_JOBS, **objects}, indent=1))
        if steps:
            (tmp / "steps.json").write_text(steps.group(1))
        os.replace(tmp, dest)
    finally:
        for d in (wheel_dir, build_dir, cc_dir, src_dir):
            shutil.rmtree(d, ignore_errors=True)


def _checked_dir(root: Path, rel: Path) -> Path:
    """root/rel, refusing any symlink on the way (the tree may have been edited by an agent, and this runs as root)."""
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink() or not cur.is_dir():
            raise RuntimeError(f"cannot place a compiled module: {cur} is not a plain directory")
    return cur


def _place_modules(ctx, cached: Path) -> int:
    from .. import sandbox
    uid, gid = sandbox.ids(ctx.user)
    root = _source_root(ctx.tree)
    if root.is_symlink():
        raise RuntimeError(f"{root} is a symlink")
    n = 0
    for name in json.loads((cached / "build.json").read_text())["modules"]:
        rel = Path(name)
        folder = _checked_dir(root, rel.parent)
        target = folder / rel.name
        if target.is_symlink() or target.exists():
            if target.is_dir() and not target.is_symlink():
                raise RuntimeError(f"{target} is a directory")
            target.unlink()
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o755)
        with os.fdopen(fd, "wb") as dst, open(cached / "so" / name, "rb") as src:
            shutil.copyfileobj(src, dst)
        os.chown(target, uid, gid, follow_symlinks=False)
        n += 1
    return n


def _version(tree: Path) -> str:
    for rel in ("src/_skimage2/_version.py", "src/skimage/__init__.py", "skimage/__init__.py"):
        f = tree / rel
        if f.is_file() and not f.is_symlink():
            m = re.search(r"""^__version__\s*=\s*['"]([^'"]+)['"]""", f.read_text(encoding="utf-8", errors="replace"), re.M)
            if m:
                return m.group(1)
    return "0.0.dev0"


def _write_owned(path: Path, text: str, uid: int, gid: int) -> None:
    path.write_text(text)
    os.chown(path, uid, gid)


# ---- data files that are not in the repository -----------------------------------------------------------
def _registry(ctx) -> tuple[dict, dict]:
    """(name -> sha256, name -> url) from the parent commit's data registry, read from the clone and parsed as
    literals (never imported)."""
    for rel in ("src/_skimage2/data/_registry.py", "src/skimage/data/_registry.py", "skimage/data/_registry.py"):
        text = ctx.show(rel, ctx.task["parent_sha"])
        if text:
            break
    else:
        return {}, {}
    found = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                and node.targets[0].id in ("registry", "registry_urls"):
            try:
                found[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return found.get("registry", {}), found.get("registry_urls", {})


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _cached_data_file(ctx, url: str, sha: str) -> Path | None:
    """The verified file for one registry entry, downloading it on first use.

    None only when the file can never be had (the host answers 4xx, or its content no longer has the registered
    hash); that is remembered, so the parent and the fix tree always see the same set of files. A network
    failure raises: letting one tree of a pair go without the file would make a skip look like a failure."""
    from .. import config as C
    store = ctx.cache_dir / "data"
    kept = store / sha
    if kept.is_file() and not kept.is_symlink() and kept.stat().st_uid == 0:
        return kept
    with C.file_lock("skimage-data"):
        if kept.is_file() and not kept.is_symlink() and kept.stat().st_uid == 0:
            return kept
        if any(r["sha256"] == sha for r in C.read_jsonl(store / "failed.jsonl")):
            return None
        store.mkdir(parents=True, exist_ok=True)
        tmp = store / f".{sha}.{os.getpid()}.part"
        error = ""
        for wait in (0, 10, 30, 60):
            time.sleep(wait)
            # a stalled connection is dropped after 30 s and tried again
            r = C.sh(["curl", "-sS", "-L", "--connect-timeout", "20", "--speed-limit", "1000", "--speed-time", "30",
                      "--max-time", "900", "-o", tmp, "-w", "%{http_code}", url], timeout=1000, check=False)
            code = r.stdout.strip()[-3:]
            if r.returncode == 0 and code == "200" and _sha256(tmp) == sha:
                os.chmod(tmp, 0o644)
                os.replace(tmp, kept)
                return kept
            got = _sha256(tmp) if r.returncode == 0 and code == "200" else ""
            error = f"http {code}, curl exit {r.returncode} {r.stderr.strip()[-200:]}" + (f", sha256 {got}" if got else "")
            tmp.unlink(missing_ok=True)
            if got or (code.startswith("4") and code not in ("408", "429")):
                C.append_jsonl(store / "failed.jsonl", {"url": url, "sha256": sha, "error": error, "at": C.now()})
                return None
    raise RuntimeError(f"could not download {url}: {error}")


def _provide_data(ctx) -> dict:
    """Hard-link every registry file the tree does not hold into the sandbox's SKIMAGE_DATADIR."""
    registry, urls = _registry(ctx)
    dist_dir = next((ctx.tree / rel for rel in ("src/_skimage2", "src/skimage", "skimage") if (ctx.tree / rel).is_dir()),
                    ctx.tree)
    version = _version(ctx.tree)
    # the folder pooch appends: "main" for a development version, the version itself for a release commit
    folder = "main" if "dev" in version or "+" in version else version
    target_root = ctx.work / "tmp" / "dnp-skimage-data" / folder
    placed, missing = 0, []
    for name, url in sorted(urls.items()):
        sha = registry.get(name)
        parts = Path(name).parts
        if (not isinstance(sha, str) or not re.fullmatch(r"[0-9a-f]{64}", sha) or not isinstance(url, str)
                or not url.startswith(DATA_URL_PREFIX) or ".." in parts or Path(name).is_absolute()):
            continue
        if (dist_dir / name).exists():
            continue                                   # in the repository at this commit
        kept = _cached_data_file(ctx, url, sha)
        if kept is None:
            missing.append(name)
            continue
        target = target_root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.unlink(missing_ok=True)
        try:
            os.link(kept, target)
        except OSError:
            shutil.copyfile(kept, target)
        placed += 1
    if target_root.exists():
        # the folders belong to the sandbox user (pooch writes a README and may try a download next to the
        # files); the files themselves stay root-owned links, so nothing in a sandbox can change the cache
        from .. import sandbox
        uid, gid = sandbox.ids(ctx.user)
        for d in [target_root.parent, target_root, *[p for p in target_root.rglob("*") if p.is_dir()]]:
            os.chown(d, uid, gid)
            os.chmod(d, 0o755)
    return {"data_files_placed": placed, "data_files_unavailable": missing}


def install(ctx) -> None:
    from .. import config as C
    from .. import sandbox
    key = build_key(ctx)
    cached = ctx.cache_dir / key
    if not (cached / "build.json").exists():
        with C.file_lock("skimage-build"):            # one compile at a time on the machine, whatever --jobs is
            if not (cached / "build.json").exists():
                ctx.cache_dir.mkdir(parents=True, exist_ok=True)
                _build_into_cache(ctx, cached)
    _place_modules(ctx, cached)
    uid, gid = sandbox.ids(ctx.user)
    site = next((ctx.tree / ".venv" / "lib").glob("python*/site-packages"))
    _write_owned(site / "_dnp_skimage_source.pth", str(_source_root(ctx.tree)) + "\n", uid, gid)
    info = site / f"scikit_image-{_version(ctx.tree)}.dist-info"
    info.mkdir(exist_ok=True)
    os.chown(info, uid, gid)
    _write_owned(info / "METADATA", f"Metadata-Version: 2.1\nName: scikit-image\nVersion: {_version(ctx.tree)}\n", uid, gid)
    _write_owned(info / "INSTALLER", "dnp-trial\n", uid, gid)
    _write_owned(info / "RECORD", "", uid, gid)
    data = _provide_data(ctx)
    (ctx.work / "tmp" / "dnp-skimage-install.json").write_text(json.dumps({"build_key": key, **data}))
    # the tree must import, with its compiled modules, before any test is run
    ctx.run([ctx.tree / ".venv/bin/python", "-c",
             "import skimage, skimage.measure, skimage.filters, skimage.morphology, skimage.transform; print(skimage.__version__)"],
            timeout=300)


# ---- pytest ----------------------------------------------------------------------------------------------
def pytest_args(ctx) -> list[str]:
    """Clear the codebase's addopts (-ra, --strict-*, --showlocals, --pyargs, --doctest-plus, coverage) but keep
    its import mode. Read from the parent commit in the clone, not from the working copy."""
    keep = []
    text = ctx.show("pyproject.toml", ctx.task["parent_sha"])
    if text:
        try:
            addopts = tomllib.loads(text).get("tool", {}).get("pytest", {}).get("ini_options", {}).get("addopts", [])
        except tomllib.TOMLDecodeError:
            addopts = []
        tokens = addopts.split() if isinstance(addopts, str) else [str(t) for t in addopts]
        keep = [t for t in tokens if t.startswith("--import-mode")]
    # without --continue-on-collection-errors, one file that cannot be imported on the parent stops the whole run and
    # every test of the other files would count as fail-to-pass
    return ["-o", "addopts=" + " ".join(keep), "--continue-on-collection-errors"]
