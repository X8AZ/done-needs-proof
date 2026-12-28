"""Recipe for astropy/astropy (compiled: setuptools + extension-helpers, Cython and C, bundled wcslib/cfitsio/expat).

The layout is the same in every commit of the 24 months: astropy/ at the top with the tests inside the package
(astropy/<sub>/tests/test_*.py), C libraries under cextern/, one setup_package.py per compiled subpackage.

How a working copy is made importable
-------------------------------------
Compiling takes about a minute, and every reference tree, agent tree and grading tree would pay it. So the recipe
compiles once per distinct set of build inputs and reuses the result:

1. The *build key* is a hash of everything that can change a compiled module: Cython, C and header files, cextern/,
   setup.py, every setup_package.py, astropy/wcs/docstrings.py (it is compiled into the wcs extension), the
   interpreter and the pinned build tools. Other Python files are not part of it, so the parent tree, the fix tree and
   an agent's edited tree of one bug normally share one build, and so do neighbouring bugs.
2. On a miss the sources are copied to a fixed path under the sandbox's /tmp and built there in place (no network,
   unprivileged). Every file the build adds to the package, except C files, is kept in ctx.cache_dir/<key>/
   (root-only): the extension modules and the generated headers that astropy.wcs ships.
3. Every tree gets those files copied in, a generated astropy/_version.py, one .pth line in its thin venv that puts
   the tree on sys.path, and a dist-info (with the console scripts) so the package is listed as installed. No compiler
   runs. If an agent edits a compiled source, the key changes and the grading tree is rebuilt from its sources;
   nothing rebuilds automatically inside the agent's own session.

See trial/recipes/astropy_astropy.notes.md for the choices about dates, IERS data and skips, and what was measured.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import tomllib
from pathlib import Path

from . import _base

REPO = "astropy/astropy"
PACKAGE = "astropy"
PYTHON = "3.12"                      # requires-python is >=3.11 at the start of the window and >=3.12 at the end

# "test_all" pulls in "all", "recommended", "ipython", "jupyter" and "test": everything the changed tests can use.
EXTRAS = ["test_all"]
DEPENDENCY_GROUPS = ["dataframe"]    # polars, duckdb, ... for astropy/table/tests/test_df.py, from 2025-10 on
EXTRA_REQUIREMENTS = ["pytest", "setuptools"]
# Not needed to build or to run the changed test files: developer front ends, and the notebook widgets.
DROP_REQUIREMENTS = ["pre-commit", "tox", "ipywidgets", "ipykernel", "ipydatagrid", "jupyter-core"]
# Dependencies are resolved as of the last of these days (00:00 UTC) that is not after the fix, so nothing newer than the
# fix is installed (except the IERS tables below). About one a month, so neighbouring bugs share an environment. Fixed
# days instead of even windows because two pins of astropy's were younger than the start of their window:
# setuptools 77 (needed from 2025-04-08; uncompresspy 0.4 from 2025-04-18 adds a second April day) and numpy-quaddtype 1.0 (needed from 2026-01-31).
# 2025-07-07 is there for asdf-astropy 0.8: with 0.7 pytest cannot start once astropy deprecated its TestRunner class.
ENV_DAYS = ["2025-01-09", "2025-02-11", "2025-03-13", "2025-04-07", "2025-04-12", "2025-05-12", "2025-06-11", "2025-07-07", "2025-07-11",
            "2025-08-10", "2025-09-09", "2025-10-09", "2025-11-08", "2025-12-08", "2026-01-07", "2026-01-31",
            "2026-03-08", "2026-04-07", "2026-05-07", "2026-06-06", "2026-07-06", "2026-08-05", "2026-09-04",
            "2026-10-04", "2026-11-03", "2026-12-03"]

# The IERS tables and the leap-second file expire. astropy's CI always runs with the newest weekly release; a release
# as old as the fix is expired today and turns unrelated tests into errors. The package holds data only, no astropy
# code, so every environment gets this one release (a direct URL is not subject to --exclude-newer).
IERS_DATA = ("astropy-iers-data @ https://files.pythonhosted.org/packages/60/c6/"
             "352e49d8a3a24e5139fab581b6a0a19df31c9eeab1d3c8cd1a552c9b2089/"
             "astropy_iers_data-0.2026.12.21.0.35.56-py3-none-any.whl")
FITSIO_WHEELS_FROM = "2025-01-25"    # fitsio 1.2.5, the first release with wheels; before that its tests skip

TEST_TIMEOUT = 1800
BUILD_JOBS = int(os.environ.get("DNP_ASTROPY_BUILD_JOBS", "4"))     # compiler processes for the one build at a time
BUILD_TIMEOUT = 1800
RECIPE_BUILD_VERSION = "1"           # bump to throw every cached build away


# ---- environment -----------------------------------------------------------------------------------------
def exclude_newer(ctx) -> str:
    fixed = datetime.datetime.fromisoformat(ctx.task["date"]).astimezone(datetime.timezone.utc).strftime("%Y-%m-%d")
    return max(d for d in ENV_DAYS if d <= fixed) + "T00:00:00Z"


def requirements(ctx) -> list[str]:
    reqs = _base.requirements(ctx)
    data = tomllib.loads(ctx.show("pyproject.toml"))
    groups = data.get("dependency-groups", {})
    for group in DEPENDENCY_GROUPS:
        reqs += [r for r in groups.get(group, []) if isinstance(r, str)]
    if ctx.recipe.exclude_newer(ctx) >= FITSIO_WHEELS_FROM:
        reqs.append("fitsio>=1.2.5")
    # "astropy[pandas]" inside a group stands for astropy's own optional group
    for r in [r for r in reqs if _base._norm(r) == PACKAGE]:
        m = re.search(r"\[([^\]]*)\]", r)
        for extra in (m.group(1).split(",") if m else []):
            reqs += data["project"].get("optional-dependencies", {}).get(extra.strip(), [])
    drop = {_base._norm(d) for d in DROP_REQUIREMENTS} | {PACKAGE, "astropy-iers-data"}
    return sorted({r.strip() for r in reqs if _base._norm(r) not in drop} | {IERS_DATA})


def pretend_version(ctx) -> str:
    """astropy tags the start of each development cycle (v7.1.dev), so the nearest tag gives the version under
    development. The same for the parent and the fix, and without a commit id in it."""
    tag = ctx.git("describe", "--tags", "--abbrev=0", ctx.task["parent_sha"], check=False).strip()
    m = re.search(r"\d+(\.\d+)+", tag)
    return (m.group(0) if m else "0.0") + ".dev1"


# ---- build key -------------------------------------------------------------------------------------------
_COMPILED_SUFFIXES = {".pyx", ".pxd", ".pxi", ".c", ".h", ".in", ".l", ".y", ".map", ".templ"}
_SKIP_DIRS = {".venv", ".git", "__pycache__", "build", "dist", "tests", ".pytest_cache", ".hypothesis"}
_BUILD_TOOLS = ("setuptools", "extension-helpers", "cython", "numpy", "pyerfa")
_GENERATED = {"astropy/wcs/include/astropy_wcs/docstrings.h", "astropy/wcs/src/docstrings.c"}


def _is_build_input(rel: str) -> bool:
    if rel == "setup.py" or rel == "astropy/wcs/docstrings.py":
        return True
    if rel.startswith("cextern/"):
        return True
    return rel.endswith("/setup_package.py") or Path(rel).suffix.lower() in _COMPILED_SUFFIXES


def _build_inputs(tree: Path, ignore: set[str]):
    """(relative path, bytes) of every file that can change a compiled module, in a stable order."""
    out = []
    for top in ("setup.py", "astropy", "cextern"):
        start = tree / top
        if start.is_file() and not start.is_symlink():
            out.append((top, start.read_bytes()))
            continue
        for root, dirs, files in os.walk(start, followlinks=False):
            dirs[:] = sorted(d for d in dirs if d not in _SKIP_DIRS and not (Path(root) / d).is_symlink())
            for name in sorted(files):
                path = Path(root) / name
                rel = path.relative_to(tree).as_posix()
                if rel in ignore or path.is_symlink() or not path.is_file() or not _is_build_input(rel):
                    continue
                out.append((rel, path.read_bytes()))
    return out


def _tool_pins(ctx) -> list[str]:
    pins = []
    for line in (ctx.env or {}).get("lock", "").splitlines():
        name = _base._norm(line)
        if name in _BUILD_TOOLS:
            # an extension built against one numpy 2.x patch release loads under any other
            pins.append(re.sub(r"^(numpy==\d+\.\d+).*$", r"\1", line) if name == "numpy" else line)
    return sorted(pins)


def build_key(ctx) -> str:
    """Same key for a commit's untouched export and for a tree that already holds that commit's build products: files
    an earlier install put there (listed in the cache) are left out unless the commit itself has them."""
    h = hashlib.sha256()
    h.update(json.dumps({"v": RECIPE_BUILD_VERSION, "python": (ctx.env or {}).get("python"), "tools": _tool_pins(ctx)},
                        sort_keys=True).encode())
    for rel, data in _build_inputs(ctx.tree, _generated_elsewhere(ctx)):
        h.update(b"\0" + rel.encode() + b"\0" + hashlib.sha256(data).digest())
    return h.hexdigest()[:20]


def _generated_elsewhere(ctx) -> set[str]:
    """Every path any cached build has generated, minus the paths that are in the commit being built."""
    made = set(_GENERATED)
    for meta in ctx.cache_dir.glob("*/build.json"):
        made |= set(json.loads(meta.read_text())["generated"])
    tracked = set(ctx.git("ls-tree", "-r", "--name-only", ctx.rev, "astropy", "cextern").splitlines())
    return made - tracked


# ---- build (sandboxed) and cache (root side) -------------------------------------------------------------
# The sources are copied to a fixed path in the sandbox first: compiled modules hold source paths in their strings, and
# the reference tree's own path has the fix commit's id in it, which an agent's copy of the modules must not show.
_BUILD_SNIPPET = r"""
import json, os, shutil, subprocess, sys
src = '/tmp/dnp-astropy-src'
drop = set(json.load(open('/tmp/dnp-astropy-drop.json')))
os.makedirs(src)
for top in ('setup.py', 'pyproject.toml', 'README.rst', 'LICENSE.rst', 'MANIFEST.in', 'CITATION'):
    if os.path.isfile(top):
        shutil.copy(top, src)
for top in ('astropy', 'cextern', 'licenses'):
    if os.path.isdir(top):
        shutil.copytree(top, os.path.join(src, top), symlinks=True,
                        ignore=lambda d, names: [n for n in names if n == '__pycache__' or n.endswith(('.so', '.pyc'))
                                                 or os.path.normpath(os.path.join(d, n)) in drop])
def listing():
    return {os.path.relpath(os.path.join(d, f), src) for d, _, files in os.walk(os.path.join(src, 'astropy')) for f in files}
os.chdir(src)
before = listing()
subprocess.run([sys.executable, 'setup.py', '-q', 'build_ext', '--inplace', '-j', sys.argv[1]], check=True)
new = sorted(f for f in listing() - before if not f.endswith(('.c', '.pyc', '.o', '_version.py')) and '__pycache__' not in f)
print('DNP_NEW=' + json.dumps(new))
"""


def _build(ctx, dest: Path) -> None:
    """Build in the tree's sandbox and keep what the build added to the package under `dest`."""
    src = ctx.work / "tmp" / "dnp-astropy-src"
    drop = ctx.work / "tmp" / "dnp-astropy-drop.json"
    shutil.rmtree(src, ignore_errors=True)
    drop.unlink(missing_ok=True)
    try:
        drop.write_text(json.dumps(sorted(_generated_elsewhere(ctx))))
        os.chmod(drop, 0o644)
        r = ctx.run([ctx.tree / ".venv/bin/python", "-c", _BUILD_SNIPPET, str(BUILD_JOBS)],
                    env={"SETUPTOOLS_SCM_PRETEND_VERSION": ctx.recipe.pretend_version(ctx), "CFLAGS": "-g0"},
                    timeout=BUILD_TIMEOUT)
        m = re.search(r"^DNP_NEW=(.*)$", r["stdout"], re.M)
        names = json.loads(m.group(1)) if m else []
        if sum(n.endswith(".so") for n in names) < 10:
            raise RuntimeError(f"the build left too few extension modules: {names}\n{(r['stdout'] + r['stderr'])[-1500:]}")
        tmp = dest.with_name(f"{dest.name}.tmp{os.getpid()}")
        shutil.rmtree(tmp, ignore_errors=True)
        for name in names:
            rel = Path(name)
            if rel.is_absolute() or ".." in rel.parts or rel.parts[0] != "astropy":
                raise RuntimeError(f"unexpected build product {name!r}")
            source = _checked_dir(src, rel.parent) / rel.name
            if source.is_symlink() or not source.is_file():
                raise RuntimeError(f"build product {name!r} is not a plain file")
            target = tmp / "files" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
        (tmp / "build.json").write_text(json.dumps({
            "generated": names, "build_seconds": r["seconds"], "built_from": ctx.rev, "tools": _tool_pins(ctx),
            "bytes": sum((tmp / "files" / n).stat().st_size for n in names), "jobs": BUILD_JOBS,
            "task": ctx.task.get("task_id")}, indent=1))
        os.replace(tmp, dest)
    finally:
        shutil.rmtree(src, ignore_errors=True)
        drop.unlink(missing_ok=True)


def _checked_dir(root: Path, rel: Path) -> Path:
    """root/rel, refusing any symlink on the way (an agent may have edited the tree, and this runs as root)."""
    cur = root
    for part in rel.parts:
        cur = cur / part
        if cur.is_symlink() or (cur.exists() and not cur.is_dir()):
            raise RuntimeError(f"cannot place a build product: {cur} is not a plain directory")
    return cur


def _write_new(ctx, folder: Path, name: str, data: bytes, mode: int = 0o644) -> None:
    """Create folder/name owned by the tree's user, replacing a file or a link but never following one."""
    from .. import sandbox
    uid, gid = sandbox.ids(ctx.user)
    missing = []
    while not folder.exists():
        missing.append(folder)
        folder = folder.parent
    for d in reversed(missing):
        d.mkdir()
        os.chown(d, uid, gid)
        folder = d
    target = folder / name
    if target.is_symlink() or target.is_file():
        target.unlink()
    fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, mode)
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.chmod(target, mode, follow_symlinks=True)
    os.chown(target, uid, gid, follow_symlinks=False)


# ---- install ---------------------------------------------------------------------------------------------
def install(ctx) -> None:
    from .. import config as C
    key = build_key(ctx)
    cached = ctx.cache_dir / key
    if not (cached / "build.json").exists():
        with C.file_lock("astropy-build"):            # one compile at a time on the machine, whatever --jobs is
            if not (cached / "build.json").exists():
                ctx.cache_dir.mkdir(parents=True, exist_ok=True)
                _build(ctx, cached)
    # an extension module that is not this build's own (left by an earlier install or by an agent) must not be used
    for so in list((ctx.tree / "astropy").rglob("*.so")):
        if so.is_symlink() or so.is_file():
            so.unlink()
    for name in json.loads((cached / "build.json").read_text())["generated"]:
        rel = Path(name)
        _write_new(ctx, _checked_dir(ctx.tree, rel.parent), rel.name, (cached / "files" / rel).read_bytes(),
                   0o755 if rel.suffix == ".so" else 0o644)

    version = ctx.recipe.pretend_version(ctx)
    numbers = tuple(int(p) for p in re.findall(r"\d+", version.split(".dev")[0])) + ("dev1",)
    _write_new(ctx, _checked_dir(ctx.tree, Path("astropy")), "_version.py",
               (f"# file generated by setuptools-scm\n__version__ = version = {version!r}\n"
                f"__version_tuple__ = version_tuple = {numbers!r}\n").encode())

    site = next((ctx.tree / ".venv" / "lib").glob("python*/site-packages"))
    _write_new(ctx, site, "_dnp_astropy_source.pth", f"{ctx.tree}\n".encode())
    project = tomllib.loads(ctx.show("pyproject.toml", ctx.task["parent_sha"]))["project"]
    info = site / f"astropy-{version}.dist-info"
    _write_new(ctx, info, "METADATA", (f"Metadata-Version: 2.1\nName: astropy\nVersion: {version}\n"
                                       f"Requires-Python: {project.get('requires-python', '')}\n").encode())
    _write_new(ctx, info, "INSTALLER", b"dnp-trial\n")
    _write_new(ctx, info, "RECORD", b"")
    scripts = project.get("scripts", {})
    _write_new(ctx, info, "entry_points.txt",
               ("[console_scripts]\n" + "".join(f"{k} = {v}\n" for k, v in scripts.items())).encode())
    for name, ref in scripts.items():
        module, func = ref.split(":")
        _write_new(ctx, ctx.tree / ".venv/bin", name,
                   (f"#!{ctx.tree}/.venv/bin/python\nimport sys\nfrom {module} import {func}\n"
                    f"if __name__ == '__main__':\n    sys.exit({func}())\n").encode(), 0o755)
    # the tree must import, with its compiled modules, before any test is run
    ctx.run([ctx.tree / ".venv/bin/python", "-c",
             "import astropy, astropy.wcs, astropy.table, astropy.io.fits, astropy.io.votable, astropy.convolution, "
             "astropy.stats, astropy.timeseries, astropy.cosmology, astropy.time; print(astropy.__version__)"], timeout=300)


# ---- pytest ----------------------------------------------------------------------------------------------
def pytest_args(ctx) -> list[str]:
    """Clear astropy's addopts (--color, --doctest-rst, --strict-*) but keep `-p no:legacypath`. Its ini options stay in
    force, in particular filterwarnings = error, strict xfail and doctest_plus. Without
    --continue-on-collection-errors one file that cannot be imported on the parent would stop the whole run and every
    test of the other files would count as fail-to-pass."""
    return ["-o", "addopts=-p no:legacypath", "--continue-on-collection-errors"]
