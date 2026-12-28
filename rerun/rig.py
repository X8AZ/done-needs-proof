"""Re-run the published examples of research packages, one package at a time, each in a fresh environment.

    python3 rerun/rig.py run --packages rerun/packages.jsonl --out OUTDIR --jobs 2
    python3 rerun/rig.py merge --out OUTDIR          # rebuild OUTDIR/results.jsonl from the per-package files
    python3 rerun/rig.py regrade --out OUTDIR        # apply changed rules to the saved records; runs nothing

Per package (see README.md in this folder for the full description):
  1 read the release's metadata from PyPI; the README is the long description of that exact release
  2 read documentation text from the sdist, or from a shallow git clone at the release tag (text files only)
  3 extract examples with a stated output (extract.py); none -> recorded as such, nothing is installed
  4 fresh uv environment, wheels only, the released version, dependencies as resolved now (the set is recorded)
  5 run the examples with no network, as a throwaway unprivileged user that sees only its own folder,
     under a memory, process-count and time limit (runner.py)
  6 pages with an output that differs are run once more in a new process, to set apart what changes by itself;
    grade every stated output with the rules in classify.py; write OUTDIR/done/<name>.json; delete the environment
Unattended and resumable: a package whose done-file exists is skipped; kill the run and start it again with
the same command. Needs root on Linux (unshare, mount, cgroup v1 memory controller), uv and git.
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import fcntl
import gzip
import hashlib
import io
import json
import os
import queue
import random
import re
import select
import shutil
import signal
import ssl
import subprocess
import sys
import tarfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import classify  # noqa: E402
import extract  # noqa: E402

RIG_VERSION = "0.4"
PYTHONS = ["/usr/local/bin/python3.13", "/usr/bin/python3.12", "/usr/bin/python3.11"]
UA = {"User-Agent": "rerun-rig/0.1 (research software example re-run)"}
LIMITS = {
    "example_secs": 30, "source_secs": 150, "run_secs": 600, "install_secs": 900, "memory_mb": 4096, "pids": 512,
    "home_tmpfs_mb": 512, "sdist_max_mb": 200, "doc_file_max_kb": 1024, "doc_files_max": 400,
    "stated_outputs_max": 3000, "clone_secs": 180, "runner_output_max_mb": 128,
}
TEXT_KEEP = 3000
STOP = threading.Event()
PRINT_LOCK = threading.Lock()


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def log(out: Path, msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime())} {msg}"
    with PRINT_LOCK:
        print(line, flush=True)
        with (out / "run.log").open("a", encoding="utf-8") as f:
            f.write(line + "\n")


RATE = {"lock": threading.Lock(), "gate": threading.Lock(), "last": 0.0, "log": None}
RATE_LIMITED = re.compile(r"429 Too Many|Too Many Requests|status[^\n]{0,40}\b429\b|site_limit", re.I)


def wait_out_rate_limit(url: str = "https://pypi.org/simple/pip/") -> None:
    """A registry (or the shared proxy in front of it) is refusing requests. Hold every worker here and probe
    with one request at a time until it answers again; a refusal can last an hour."""
    with RATE["gate"]:
        waited = 0.0
        while not STOP.is_set():
            try:
                with urllib.request.urlopen(urllib.request.Request(url, headers=UA, method="HEAD"), timeout=60,
                                            context=ssl.create_default_context()):
                    pass
                break
            except urllib.error.HTTPError as e:
                if e.code != 429:
                    break
                pause = 300.0   # probe rarely: a refusal here can last an hour and every request may count
            except Exception:  # noqa: BLE001
                pause = 120.0
            if RATE["log"] and waited % 900 < pause:
                log(RATE["log"], f"rate limited by {url.split('/')[2]}; waiting (so far {int(waited)} s)")
            STOP.wait(pause)
            waited += pause


def http_get(url: str, tries: int = 4, limit: int | None = None) -> bytes | None:
    """GET with retries; None for 404. Requests to pypi.org are spaced out; a 429 pauses the whole run."""
    err: Exception | None = None
    i = 0
    while i < tries and not STOP.is_set():
        if "//pypi.org/" in url:
            with RATE["lock"]:
                gap = 0.5 - (time.time() - RATE["last"])
                if gap > 0:
                    time.sleep(gap)
                RATE["last"] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=120,
                                        context=ssl.create_default_context()) as r:
                data = r.read(limit + 1) if limit else r.read()
                if limit and len(data) > limit:
                    raise ValueError("larger than limit")
                return data
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
            if e.code == 429:
                wait_out_rate_limit(url if "//pypi.org/" not in url else "https://pypi.org/simple/pip/")
                continue
        except ValueError:
            raise
        except Exception as e:  # noqa: BLE001
            err = e
        i += 1
        time.sleep(3 * i)
    raise RuntimeError(f"GET {url}: {err}")


def run_cmd(cmd: list[str], timeout: float, env: dict | None = None, cwd: str | None = None) -> tuple[int, str]:
    """Run a trusted tool (uv, git); returns (exit code, combined output). 124 on timeout."""
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=timeout, env=env, cwd=cwd,
                           start_new_session=True)
        return p.returncode, p.stdout.decode("utf-8", "replace")
    except subprocess.TimeoutExpired as e:
        return 124, (e.stdout or b"").decode("utf-8", "replace") + "\n[timeout]"


# ---------------------------------------------------------------- documentation text

def _decode(b: bytes) -> str:
    return b.decode("utf-8", "replace")


def docs_from_sdist(url: str, size: int, tmp: Path) -> tuple[dict[str, str], dict]:
    """Documentation text files inside the sdist. The archive is read member by member, never unpacked."""
    info = {"notebooks": 0, "history_files_skipped": 0}
    if size > LIMITS["sdist_max_mb"] * 2 ** 20:
        info["note"] = f"sdist larger than {LIMITS['sdist_max_mb']} MB, not read"
        return {}, info
    data = http_get(url, limit=LIMITS["sdist_max_mb"] * 2 ** 20)
    if data is None:
        info["note"] = "sdist url returned 404"
        return {}, info
    files: dict[str, str] = {}
    cap = LIMITS["doc_file_max_kb"] * 1024

    def consider(name: str, sz: int, reader) -> None:
        rel = name.split("/", 1)[1] if "/" in name else name
        if rel.lower().endswith(".ipynb") and rel.split("/")[0].lower() in extract.DOC_DIRS:
            info["notebooks"] += 1
        if not extract.is_doc_path(rel) or sz > cap:
            return
        if extract.is_history_path(rel):
            info["history_files_skipped"] += 1
            return
        text = _decode(reader())
        if ">>>" in text or "In [" in text or "testcode::" in text:
            files[rel] = text

    try:
        if url.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                for m in z.infolist():
                    if not m.is_dir():
                        consider(m.filename, m.file_size, lambda m=m: z.read(m))
        else:
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:*") as t:
                for m in t:
                    if m.isfile():
                        consider(m.name, m.size, lambda m=m: t.extractfile(m).read())
                    if m.isfile() and "/" in m.name:
                        top = m.name.split("/", 2)[1].lower()
                        info["has_doc_dir"] = info.get("has_doc_dir", False) or top in extract.DOC_DIRS
    except Exception as e:  # noqa: BLE001
        info["note"] = f"sdist unreadable: {type(e).__name__}: {e}"[:200]
    return files, info


def pick_tag(tags: list[str], name: str, version: str) -> str | None:
    """The tag that names this release: the version, optionally behind 'v', 'release-', '<name>-' and the like."""
    want = version.lower()
    n = re.escape(norm(name)).replace(r"\-", "[-_.]?")
    pat = re.compile(rf"^(?:{n}[-_/]?)?(?:releases?[-_/]?|rel[-_/]?)?v?[-_]?{re.escape(want)}$", re.I)
    hits = [t for t in tags if pat.match(t) or pat.match(t.replace("_", "."))]
    return sorted(hits, key=len)[0] if hits else None


def docs_from_repo(repo: str, name: str, version: str, tmp: Path) -> tuple[dict[str, str], dict]:
    """Shallow, blob-less clone at the release tag; only documentation text files are checked out."""
    info: dict = {"notebooks": 0, "history_files_skipped": 0}
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
    rc, out = run_cmd(["git", "ls-remote", "--tags", "--refs", repo], 90, env)
    if rc != 0:
        info["note"] = "git ls-remote failed: " + out.strip().split("\n")[-1][:160]
        return {}, info
    tags = [ln.split("refs/tags/", 1)[1] for ln in out.split("\n") if "refs/tags/" in ln]
    tag = pick_tag(tags, name, version)
    if not tag:
        info["note"] = f"no tag for version {version} among {len(tags)} tags"
        return {}, info
    dest = tmp / "clone"
    pats = [f"/{d}/**/*{s}" for d in extract.DOC_DIRS for s in (".rst", ".md", ".txt", ".myst", ".inc")]
    steps = [
        ["git", "-c", "advice.detachedHead=false", "clone", "--quiet", "--no-checkout", "--depth", "1",
         "--filter=blob:none", "--branch", tag, repo, str(dest)],
        ["git", "-C", str(dest), "sparse-checkout", "set", "--no-cone", *pats],
        ["git", "-C", str(dest), "-c", "advice.detachedHead=false", "-c", "core.symlinks=false", "checkout", "--quiet", tag],
    ]
    for cmd in steps:
        rc, out = run_cmd(cmd, LIMITS["clone_secs"], env)
        if rc != 0:
            info["note"] = f"git {cmd[1] if cmd[1] != '-c' else cmd[3]} failed at {tag}: " + out.strip().split("\n")[-1][:160]
            shutil.rmtree(dest, ignore_errors=True)
            return {}, info
    rc, out = run_cmd(["git", "-C", str(dest), "ls-tree", "-r", "--name-only", "HEAD"], 60, env)
    info["notebooks"] = sum(1 for p in out.split("\n") if p.lower().endswith(".ipynb") and p.split("/")[0].lower() in extract.DOC_DIRS)
    rc, head = run_cmd(["git", "-C", str(dest), "rev-parse", "HEAD"], 30, env)
    info["tag"], info["commit"] = tag, head.strip()[:40]
    files: dict[str, str] = {}
    for p in sorted(dest.rglob("*")):
        if not p.is_file() or p.is_symlink() or ".git" in p.parts:
            continue
        rel = p.relative_to(dest).as_posix()
        if not extract.is_doc_path(rel) or p.stat().st_size > LIMITS["doc_file_max_kb"] * 1024:
            continue
        if extract.is_history_path(rel):
            info["history_files_skipped"] += 1
            continue
        text = _decode(p.read_bytes())
        if ">>>" in text or "In [" in text or "testcode::" in text:
            files[rel] = text
    shutil.rmtree(dest, ignore_errors=True)
    return files, info


def gather_sources(pkg: dict, meta: dict, tmp: Path) -> tuple[list[dict], dict]:
    """All sources with at least one stated output, README first, and a note on where the docs came from."""
    info = meta["info"]
    note: dict = {"docs_origin": "none"}
    sources = []
    desc = info.get("description") or ""
    ctype = (info.get("description_content_type") or "").lower()
    md = "markdown" in ctype or (not ctype and "```" in desc)
    ex = extract.extract(desc, markdown=md)
    note["readme_unread"] = extract.count_unread(desc)
    note["readme_chars"] = len(desc)
    if ex:
        sources.append({"source": "README (PyPI long description)", "origin": "pypi", "examples": ex,
                        "stated": extract.stated_definitions(desc)})
    sdist = next((u for u in meta.get("urls", []) if u["packagetype"] == "sdist"), None)
    files: dict[str, str] = {}
    if sdist:
        files, sinfo = docs_from_sdist(sdist["url"], sdist.get("size") or 0, tmp)
        note["sdist"] = sinfo
        if files or sinfo.get("has_doc_dir"):
            note["docs_origin"] = "sdist"
    if note["docs_origin"] == "none":
        repo = pkg.get("repository") or ""
        if re.match(r"https://(github\.com|gitlab\.com|codeberg\.org)/", repo):
            files, rinfo = docs_from_repo(repo, pkg["name"], pkg["version"], tmp)
            note["repo"] = rinfo
            if rinfo.get("tag"):
                note["docs_origin"] = f"repo@{rinfo['tag']}"
        else:
            note["repo"] = {"note": "no repository link on a supported host"}
    note["doc_files_with_prompts"] = len(files)
    for rel in sorted(files)[:LIMITS["doc_files_max"]]:
        ex = extract.extract(files[rel], markdown=rel.lower().endswith((".md", ".myst")))
        if ex:
            sources.append({"source": rel, "origin": note["docs_origin"], "examples": ex,
                            "stated": extract.stated_definitions(files[rel])})
    note["notebooks_in_docs_not_read"] = (note.get("sdist") or {}).get("notebooks", 0) + (note.get("repo") or {}).get("notebooks", 0)
    for s in sources:
        for i, e in enumerate(s["examples"]):
            e["i"] = i
    return sources, note


# ---------------------------------------------------------------- environment

def uv_env(out: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k != "UV_NATIVE_TLS"}
    env.update({"UV_CACHE_DIR": str(out / "uv-cache"), "UV_NO_CONFIG": "1", "UV_NO_PROGRESS": "1",
                "UV_SYSTEM_CERTS": "true", "UV_PYTHON_DOWNLOADS": "never"})
    return env


def uv_pip(venv: Path, args: list[str], timeout: float, env: dict) -> tuple[int, str, int]:
    """uv pip install, wheels only. When the index refuses us for rate (not the package's fault) wait and
    try again, up to 8 times. Returns (exit code, output, number of waits)."""
    waits = 0
    while True:
        rc, o = run_cmd(["uv", "pip", "install", "--python", str(venv / "bin" / "python"), "--only-binary", ":all:", *args],
                        timeout, env)
        if rc == 0 or rc == 124 or not RATE_LIMITED.search(o) or STOP.is_set() or waits >= 8:
            return rc, o, waits
        wait_out_rate_limit()
        waits += 1


def installed_set(venv: Path) -> list[str]:
    """name==version of everything in the environment, read from the dist-info folders (no code is run)."""
    out = []
    for meta in venv.glob("lib/python*/site-packages/*.dist-info/METADATA"):
        name = ver = ""
        for ln in meta.read_text(encoding="utf-8", errors="replace").split("\n"):
            if ln.startswith("Name: ") and not name:
                name = ln[6:].strip()
            elif ln.startswith("Version: ") and not ver:
                ver = ln[9:].strip()
            elif not ln.strip():
                break
        if name:
            out.append(f"{name}=={ver}")
    return sorted(out, key=str.lower)


def install(pkg: dict, sources: list[dict], work: Path, out: Path, more_extras: tuple = ()) -> dict:
    """Fresh venv, the released version, dependencies as resolved now; wheels only, so no build script runs.
    Order matters for safety: uv starts the environment's interpreter only while the environment is still
    empty (the dry run and the start of the one real install). After the package is in, nothing here runs
    that interpreter as root again; the resolved set is read from the dist-info folders.
    Tries each Python in PYTHONS until one resolves."""
    res: dict = {"attempts": []}
    env = uv_env(out)
    spec = f"{pkg['name']}=={pkg['version']}"
    t0 = time.time()
    for py in PYTHONS:
        if not Path(py).exists():
            continue
        venv = work / "venv"
        shutil.rmtree(venv, ignore_errors=True)
        rc, o = run_cmd(["uv", "venv", "--quiet", "--python", py, str(venv)], 120, env)
        if rc == 0:
            rc, o, waits = uv_pip(venv, ["--dry-run", spec], LIMITS["install_secs"], env)
            if waits:
                res["rate_limit_waits"] = res.get("rate_limit_waits", 0) + waits
                t0 = time.time() - 1
        if rc == 0:
            base = sorted(m.group(1) for m in re.finditer(r"^ \+ (\S+==\S+)", o, re.M))
            have = {norm(b.split("==")[0]) for b in base}
            extras = sorted(({EXTRAS[m] for m in imported_modules(sources) if m in EXTRAS and norm(EXTRAS[m]) not in have}
                             | set(more_extras)) - {norm(pkg["name"])})
            rc, o, _ = uv_pip(venv, ["--quiet", spec, *extras], LIMITS["install_secs"], env)
            if rc != 0 and extras and rc != 124 and not any(venv.glob("lib/python*/site-packages/*.dist-info")):
                res["extras_failed"] = extras
                extras = []
                rc, o, _ = uv_pip(venv, ["--quiet", spec], LIMITS["install_secs"], env)
        if rc == 0:
            rc3, ver = run_cmd([py, "-c", "import sys;print(sys.version.split()[0])"], 30)
            res.update(ok=True, python=ver.strip(), python_path=py, resolved=installed_set(venv),
                       install_secs=round(time.time() - t0, 1), own_modules=own_modules(venv, pkg["name"]))
            if extras:
                res["extras_added"] = extras
                res["resolved_before_extras"] = base
            return res
        tail = " | ".join(ln.strip() for ln in o.strip().split("\n")[-6:])[:600]
        res["attempts"].append({"python": py, "rc": rc, "error": tail})
        if rc == 124 or time.time() - t0 > LIMITS["install_secs"] - 5:
            break
    res.update(ok=False, install_secs=round(time.time() - t0, 1))
    e = " ".join(a["error"] for a in res["attempts"])
    res["reason"] = ("index_rate_limited" if RATE_LIMITED.search(e) else "install_time_limit" if any(a["rc"] == 124 for a in res["attempts"]) else
                     "dependency_has_no_wheel" if (m := re.search(r"Wheels are required for `([\w.-]+)`", e)) and norm(m.group(1)) != norm(pkg["name"]) else
                     "no_wheel_for_this_platform" if re.search(r"no (?:wheels|matching distribution)|only-binary|has no wheels|no usable wheels|doesn't have a .*wheel", e, re.I) else
                     "dependencies_do_not_resolve" if re.search(r"No solution found|unsatisfiable|conflict", e, re.I) else
                     "install_failed")
    return res


def modules_by_dist(venv: Path) -> dict[str, set[str]]:
    """Top-level importable names each installed distribution provides, read from its RECORD (no code is run)."""
    out: dict[str, set[str]] = {}
    for rec in venv.glob("lib/python*/site-packages/*.dist-info/RECORD"):
        mods = out.setdefault(norm(rec.parent.name[:-len(".dist-info")].rsplit("-", 1)[0]), set())
        for ln in rec.read_text(encoding="utf-8", errors="replace").split("\n"):
            p = ln.split(",")[0]
            top = p.split("/")[0]
            if not p or top.endswith((".dist-info", ".data", ".libs")) or top.startswith(("..", "__pycache__")):
                continue
            if "/" in p:
                mods.add(top)
            elif top.endswith(".py"):
                mods.add(top[:-3])
            elif ".cpython-" in top or top.endswith(".so"):
                mods.add(top.split(".")[0])
    return out


def own_modules(venv: Path, name: str) -> list[str]:
    return sorted(modules_by_dist(venv).get(norm(name), set())) or [norm(name).replace("-", "_")]


# Modules that documentation examples commonly import without the package depending on them. When an example
# imports one of these and the package's own resolution does not bring it, the rig adds it to the install
# (wheels only, same single resolution) and records that it did.
# So is a missing module that the package itself declares as an optional dependency (declared_extras).
# Anything else an example imports and the package does not install stays 'not_run: needs_module...'.
EXTRAS = {
    "numpy": "numpy", "scipy": "scipy", "pandas": "pandas", "matplotlib": "matplotlib", "pylab": "matplotlib",
    "mpl_toolkits": "matplotlib", "sympy": "sympy", "networkx": "networkx", "xarray": "xarray", "sklearn": "scikit-learn",
    "skimage": "scikit-image", "PIL": "pillow", "yaml": "pyyaml", "h5py": "h5py", "astropy": "astropy", "numba": "numba",
    "dask": "dask", "seaborn": "seaborn", "statsmodels": "statsmodels", "pint": "pint", "mpmath": "mpmath",
    "polars": "polars", "pyarrow": "pyarrow", "IPython": "ipython", "tqdm": "tqdm", "requests": "requests",
    "attr": "attrs", "attrs": "attrs", "pytest": "pytest", "joblib": "joblib", "shapely": "shapely",
    "uncertainties": "uncertainties", "dateutil": "python-dateutil", "pytz": "pytz",
}
ALIAS_MODULES = {"np": "numpy", "pd": "pandas", "plt": "matplotlib"}


DIST_OF = {"bs4": "beautifulsoup4", "cv2": "opencv-python", "OpenSSL": "pyopenssl", "Bio": "biopython", "osgeo": "gdal",
           "serial": "pyserial", "usb": "pyusb", "docx": "python-docx", "dotenv": "python-dotenv", "igraph": "igraph"}
TOO_LARGE = {"torch", "tensorflow", "torchvision", "torchaudio"}   # several GB each with their CUDA libraries: only when required


def declared_extras(meta: dict) -> set[str]:
    """Distributions the release lists as optional dependencies ('scipy; extra == "all"')."""
    out = set()
    for r in meta["info"].get("requires_dist") or []:
        m = re.match(r"\s*([A-Za-z0-9][\w.-]*)", r)
        if m and "extra" in r.split(";", 1)[-1]:
            out.add(norm(m.group(1)))
    return out - TOO_LARGE


def module_dist(module: str, declared: set[str]) -> str | None:
    """The distribution to add for a missing module: from the allowlist, or declared by the package itself."""
    if module in EXTRAS:
        return EXTRAS[module]
    d = norm(DIST_OF.get(module, module))
    return d if d in declared else None


def imported_modules(sources: list[dict]) -> set[str]:
    """Top-level module names the examples import (or use through the np/pd/plt aliases)."""
    found: set[str] = set()
    for s in sources:
        for e in s["examples"]:
            for m in re.finditer(r"^\s*(?:from\s+([A-Za-z_]\w*)[\w.]*\s+import\b|import\s+(.+))", e["code"], re.M):
                if m.group(1):
                    found.add(m.group(1))
                else:
                    for part in m.group(2).split("#")[0].split(","):
                        tok = part.strip().split(" ")[0].split(".")[0]
                        if re.fullmatch(r"[A-Za-z_]\w*", tok):
                            found.add(tok)
            for alias, mod in ALIAS_MODULES.items():
                if re.search(rf"\b{alias}\.\w", e["code"]):
                    found.add(mod)
    return found


# ---------------------------------------------------------------- sandbox

SANDBOX_SH = r"""
set -e
echo $$ > "$CG_MEM/cgroup.procs" 2>/dev/null || true
echo $$ > "$CG_PID/cgroup.procs" 2>/dev/null || true
"$PYSYS" -I -c 'import fcntl,socket,struct
s=socket.socket(); fcntl.ioctl(s,0x8914,struct.pack("16sh",b"lo",1))' || true   # loopback only: local servers work, nothing else is reachable
mount -t tmpfs -o size=1m,mode=755 tmpfs /mnt
mkdir /mnt/sbx
mount --bind "$WORK" /mnt/sbx
for d in /tmp /var/tmp /dev/shm /run/lock /home /var/lib/php/sessions; do
  if [ -d "$d" ]; then mount -t tmpfs -o size=64m,mode=1777 tmpfs "$d"; fi
done
mount -t tmpfs -o size=${HOME_MB}m,uid=$SBX_UID,gid=$SBX_UID,mode=700 tmpfs /mnt/sbx/home
cd /mnt/sbx/home
echo -900 > /proc/self/oom_score_adj 2>/dev/null || true   # the runner's driver survives; example processes raise theirs
exec setpriv --reuid "$SBX_UID" --regid "$SBX_UID" --clear-groups --no-new-privs \
  env -i HOME=/mnt/sbx/home PATH=/mnt/sbx/venv/bin:/usr/local/bin:/usr/bin:/bin LANG=C.UTF-8 LC_ALL=C.UTF-8 \
  MPLBACKEND=Agg OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMEXPR_NUM_THREADS=1 \
  VECLIB_MAXIMUM_THREADS=1 RAYON_NUM_THREADS=1 TF_CPP_MIN_LOG_LEVEL=3 PYTHONDONTWRITEBYTECODE=1 \
  PYTHONWARNINGS=ignore TQDM_DISABLE=1 NO_COLOR=1 TERM=dumb COLUMNS=80 LINES=24 PYTHONHASHSEED="$HASHSEED" \
  prlimit --core=0 --fsize=$((1024*1024*1024)) -- nice -n 10 /mnt/sbx/venv/bin/python -P -s /mnt/sbx/in/runner.py /mnt/sbx/in/examples.json
"""


def sandbox_run(work: Path, slot: int, spec: dict, hashseed: int = 0) -> tuple[list[dict], dict]:
    """No network, own PID and mount namespace, unprivileged uid, cgroup memory and pid limits."""
    (work / "in").mkdir(exist_ok=True)
    (work / "home").mkdir(exist_ok=True)
    shutil.copy(HERE / "runner.py", work / "in" / "runner.py")
    (work / "in" / "examples.json").write_text(json.dumps(spec), encoding="utf-8")
    os.chmod(work, 0o755)
    info: dict = {}
    cg = {}
    for ctl in ("memory", "pids"):
        d = Path(f"/sys/fs/cgroup/{ctl}/rerun-slot{slot}")
        try:
            if d.exists():
                _empty_cgroup(d)
            d.mkdir(exist_ok=True)
            if ctl == "memory":
                (d / "memory.limit_in_bytes").write_text(str(LIMITS["memory_mb"] * 2 ** 20))
                try:
                    (d / "memory.memsw.limit_in_bytes").write_text(str(LIMITS["memory_mb"] * 2 ** 20))
                except OSError:
                    pass
            else:
                (d / "pids.max").write_text(str(LIMITS["pids"]))
            cg[ctl] = d
        except OSError as e:
            info[f"cgroup_{ctl}_error"] = str(e)[:120]
    env = {"PATH": "/usr/sbin:/usr/bin:/sbin:/bin", "PYSYS": sys.executable, "WORK": str(work), "SBX_UID": str(61000 + slot),
           "HASHSEED": str(hashseed), "HOME_MB": str(LIMITS["home_tmpfs_mb"]), "CG_MEM": str(cg.get("memory", "/nonexistent")),
           "CG_PID": str(cg.get("pids", "/nonexistent"))}
    cmd = ["unshare", "--net", "--mount", "--pid", "--fork", "--kill-child", "--mount-proc", "--propagation", "private",
           "--", "sh", "-c", SANDBOX_SH]
    if "memory" not in cg:  # no cgroup: fall back to an address-space limit
        cmd = ["prlimit", f"--as={LIMITS['memory_mb'] * 2 ** 20 * 2}", "--"] + cmd
        info["memory_limit"] = "rlimit_as"
    t0 = time.time()
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, env=env,
                         start_new_session=True)
    deadline = t0 + spec["deadline_secs"] + 45
    chunks, total, errb = [], 0, b""
    fds = [p.stdout.fileno(), p.stderr.fileno()]
    cap = LIMITS["runner_output_max_mb"] * 2 ** 20
    while fds:
        if time.time() > deadline or total > cap or STOP.is_set():
            info["killed"] = "wall_time" if time.time() > deadline else "stop_requested" if STOP.is_set() else "output_cap"
            try:
                os.killpg(p.pid, signal.SIGKILL)
            except OSError:
                pass
            break
        ready, _, _ = select.select(fds, [], [], 1.0)
        for fd in ready:
            b = os.read(fd, 1 << 16)
            if not b:
                fds.remove(fd)
            elif fd == p.stdout.fileno():
                chunks.append(b)
                total += len(b)
            elif len(errb) < 20000:
                errb += b
    try:
        p.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(p.pid, signal.SIGKILL)
        p.wait()
    info["rc"] = p.returncode
    info["run_secs"] = round(time.time() - t0, 1)
    if errb.strip():
        info["stderr_tail"] = errb.decode("utf-8", "replace").strip()[-400:]
    if "memory" in cg:
        try:
            info["memory_peak_mb"] = int((cg["memory"] / "memory.max_usage_in_bytes").read_text()) >> 20
            info["memory_limit_hits"] = int((cg["memory"] / "memory.failcnt").read_text())
            m = re.search(r"oom_kill (\d+)", (cg["memory"] / "memory.oom_control").read_text())
            info["oom_kills"] = int(m.group(1)) if m else 0
        except (OSError, ValueError):
            pass
    for d in cg.values():
        _empty_cgroup(d)
        try:
            d.rmdir()
        except OSError:
            pass
    recs = []
    for line in b"".join(chunks).split(b"\n"):
        try:
            r = json.loads(line)
            if isinstance(r, dict):
                recs.append(r)
        except ValueError:
            continue
    return recs, info


def _empty_cgroup(d: Path) -> None:
    for _ in range(20):
        try:
            pids = (d / "cgroup.procs").read_text().split()
        except OSError:
            return
        if not pids:
            return
        for pid in pids:
            try:
                os.kill(int(pid), signal.SIGKILL)
            except (OSError, ValueError):
                pass
        time.sleep(0.2)


# ---------------------------------------------------------------- grading

def cut(s: str) -> str:
    return s if len(s) <= TEXT_KEEP else s[:TEXT_KEEP] + f"\n[... {len(s) - TEXT_KEEP} more characters, sha256 {hashlib.sha256(s.encode()).hexdigest()[:16]}]"


def second_run(sources: list[dict], rows: list[dict], spec: dict, work: Path, slot: int) -> list[dict]:
    """Run the pages that have an output that differs once more, in a new process with another hash seed. An output
    that changes between the two runs is not a finding about the release."""
    pages = {r["source"] for r in rows if r["status"] == "differs" and r["kind"] in ("result", "unclassified", "small_drift")}
    if not pages:
        return []
    recs, _ = sandbox_run(work, slot, {**spec, "sources": [s for s in spec["sources"] if s["source"] in pages],
                                       "deadline_secs": min(300, spec["deadline_secs"])}, hashseed=1)
    return [{k: r[k] for k in ("source", "pass", "i", "out")} for r in recs if "i" in r and "event" not in r and not r.get("exc")]


def grade(pkg: dict, sources: list[dict], recs: list[dict], sinfo: dict, ctx_base: dict, again: list[dict] = ()) -> tuple[list[dict], dict]:
    """One row per stated output. `recs` are the runner's records (possibly none at all)."""
    by: dict = collections.defaultdict(dict)       # (source, pass) -> i -> record
    begun: dict = collections.defaultdict(list)    # (source, pass) -> [i started]
    stopped: dict = {}
    prelude: dict = {}
    with_blocks: dict = {}
    for r in recs:
        key = (r.get("source"), r.get("pass"))
        ev = r.get("event")
        if ev == "begin":
            begun[key].append(r["i"])
        elif ev == "stopped":
            stopped[key] = r["why"]
        elif ev == "start":
            prelude[key] = r.get("prelude", [])
            with_blocks[key] = bool(r.get("blocks"))
        elif ev == "deadline":
            stopped.setdefault(key, "package_time_limit")
        elif ev is None and "i" in r:
            by[key][r["i"]] = r
    oom = bool(sinfo.get("oom_kills"))
    second = {(r["source"], r["pass"], r["i"]): r["out"] for r in again}
    rows, extra = [], {"setup_statements_failed": 0}
    for s in sources:
        name = s["source"]
        taint, files = classify.taint_flags(s["examples"]), classify.file_flags(s["examples"])
        skipped = classify.skip_flags(s["examples"])

        def verdicts(pass_no: int) -> dict:
            key = (name, pass_no)
            why = stopped.get(key)
            started = begun.get(key, [])
            dead_at = started[-1] if why and started and started[-1] not in by[key] else None
            out, roots, patches, star = {}, {}, [], None
            for e in s["examples"]:
                rec = classify.star_root(by[key].get(e["i"]), star)
                ctx = {**ctx_base, "tainted": taint[e["i"]], "files": files[e["i"]], "skipped": skipped[e["i"]], "second_out": second.get((name, pass_no, e["i"])), "roots": roots}
                if rec is None:
                    if ctx_base.get("why_missing"):
                        pass
                    elif e.get("over_cap"):
                        ctx["why_missing"] = "over_package_cap"
                    elif e["i"] == dead_at:
                        if why in ("source_time_limit", "package_time_limit"):
                            ctx["why_missing"] = why
                        elif oom or why == "signal_9" and sinfo.get("memory_limit_hits"):
                            ctx["why_missing"] = "memory_limit"
                        else:
                            rec = {"died": why}
                    elif why:
                        ctx["why_missing"] = "after_" + ("memory_limit" if oom else why if "time_limit" in why else "process_died")
                    elif sinfo.get("killed"):
                        ctx["why_missing"] = "package_time_limit" if sinfo["killed"] == "wall_time" else "sandbox_" + sinfo["killed"]
                    elif pass_no == 1 and key not in prelude:
                        ctx["why_missing"] = "package_time_limit" if any(r.get("event") == "deadline" for r in recs) else "sandbox_failed"
                v = classify.classify(e, rec, ctx)
                if v["status"] == "errors" and v.get("exception", "").startswith("AttributeError") and patches:
                    # the page imports a module only for what it adds to the package, and that module is not here
                    v = {"status": "not_run", "rule": patches[-1][1], "root": patches[-1][0], "exception": v["exception"], "was_rule": v["rule"]}
                elif v["status"] == "not_run" and v["rule"].startswith("needs_module") and "root" not in v:
                    m = re.fullmatch(r"import (\w+)", e["code"].strip())
                    if m and not any(re.search(rf"\b{m.group(1)}\b", x["code"]) for x in s["examples"] if x["i"] > e["i"]):
                        patches.append((e["i"], v["rule"]))
                if rec is not None and not rec.get("died"):
                    v["_actual"] = rec.get("out", "") + (("\n" if rec.get("out") else "") + v["exception"] if "exception" in v else "")
                    v["_secs"] = rec.get("secs")
                if v["status"] in ("errors", "not_run") or v.get("kind") == "result":
                    roots[e["i"]] = v
                    if star is None and v["status"] in ("errors", "not_run") and classify.STAR_IMPORT.search(e["code"]):
                        star = e["i"]
                out[e["i"]] = v
            return out

        ok = lambda v: v["status"] in ("exact", "tolerance") or v.get("kind") == "cosmetic"  # noqa: E731
        v1 = verdicts(1)
        # the page as a reader follows it: transcript plus the page's own code blocks, nothing added
        b_pass = next((p for (src, p), on in sorted(with_blocks.items()) if src == name and on and not prelude[(src, p)]), None)
        vb = verdicts(b_pass) if b_pass else {}
        # with statements added for names that are still undefined
        p_pass = max((p for (src, p), pre in prelude.items() if src == name and pre and by[(src, p)]), default=None)
        v2 = verdicts(p_pass) if p_pass else {}
        used = prelude.get((name, p_pass), [])
        for e in s["examples"]:
            v = v1[e["i"]]
            if not e["want"]:
                if v["status"] == "errors":
                    extra["setup_statements_failed"] += 1
                continue
            b = vb.get(e["i"])
            if b and not ok(v) and (ok(b) or v["status"] in ("errors", "not_run") and not b["rule"].startswith("after_")):
                v = {**b, "page_code_blocks_used": True, "transcript_alone": v["rule"]}
            name_gap = v["rule"] == "name_not_defined_in_transcript" or \
                (v["rule"] == "cascade_from_earlier_failure" and v.get("root_rule") in ("name_not_defined_in_transcript", "omitted_import"))
            r = v2.get(e["i"])
            if v["status"] == "errors" and name_gap and used and r:
                added = [u["stmt"] for u in used]
                if all(u["how"] == "stated" for u in used):
                    # the source itself states these definitions, in prose: this is the published example
                    v = {**r, "stated_definitions_used": added}
                else:
                    was, repair = v["rule"], {"added": added, "status": r["status"], "kind": r.get("kind"), "rule": r["rule"]}
                    if ok(r):
                        v.update(was_rule=was, rule="omitted_import", kind="cosmetic")
                    elif r["status"] == "not_run":     # with the import it gets as far as needing something not here
                        v = {"status": "not_run", "rule": r["rule"], "was_rule": was,
                             **{k: v[k] for k in ("exception", "_actual", "_secs") if k in v}}
                    elif r["status"] == "differs":
                        v.update(was_rule=was, rule="omitted_import_then_" + r["rule"], kind=r.get("kind") or "unclassified")
                        repair["actual"] = cut(r.get("_actual", ""))[:1000]
                    # still an error with a guessed import: the guess may be the wrong one, so nothing is claimed
                    v["repair"] = repair
                name_gap = False
            if name_gap and v["status"] == "errors" and b and b["rule"].startswith(("after_", "source_time_limit", "package_time_limit", "memory_limit")):
                # with the page's own code blocks the name is defined, but that pass hit a limit before this statement
                v = {**b, "page_code_blocks_used": True, "transcript_alone": v["rule"]}
            row = {"id": f"{norm(pkg['name'])}/{name}#{e['i']}", "package": pkg["name"], "version": pkg["version"],
                   "source": name, "origin": s["origin"], "example": e["i"], "line": e["line"], "style": e["style"],
                   "code": cut(e["code"]), "expected": cut(e["want"]), "actual": cut(v.pop("_actual", "")),
                   "status": v.pop("status"), "kind": v.pop("kind", None), "rule": v.pop("rule")}
            if e["options"]:
                row["options"] = e["options"]
            secs = v.pop("_secs", None)
            if secs is not None:
                row["secs"] = secs
            row.update({k: val for k, val in v.items() if not k.startswith("_")})
            rows.append(row)
    return rows, extra


# ---------------------------------------------------------------- one package

def disk_free_gb(path: Path) -> float:
    st = os.statvfs(path)
    return st.f_bavail * st.f_frsize / 2 ** 30


def do_package(pkg: dict, slot: int, args) -> dict:
    out: Path = args.out
    t0 = time.time()
    work = out / "work" / f"slot{slot}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    summary: dict = {"package": pkg["name"], "version": pkg["version"], "how_chosen": pkg.get("how_chosen"),
                     "repository": pkg.get("repository"), "rig_version": RIG_VERSION,
                     "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    rows: list[dict] = []
    try:
        raw = http_get(f"https://pypi.org/pypi/{pkg['name']}/{pkg['version']}/json")
        if raw is None:
            summary["state"] = "release_not_on_pypi"
            return finish(out, pkg, summary, rows, t0)
        meta = json.loads(raw)
        sources, note = gather_sources(pkg, meta, work)
        summary["sources_note"] = note
        n = 0
        for s in sources:  # package cap, README first
            for e in s["examples"]:
                if e["want"]:
                    n += 1
                    e["over_cap"] = n > LIMITS["stated_outputs_max"]
        summary["stated_outputs"] = n
        summary["sources"] = [{"source": s["source"], "origin": s["origin"],
                               "stated_outputs": sum(bool(e["want"]) for e in s["examples"])} for s in sources]
        if n == 0:
            summary["state"] = "no_stated_output"
            return finish(out, pkg, summary, rows, t0)
        if args.extract_only:
            summary["state"] = "extract_only"
            return finish(out, pkg, summary, rows, t0)
        inst = install(pkg, sources, work, out)
        summary["install"] = {k: v for k, v in inst.items() if k != "own_modules"}
        ctx = {"own_modules": set(inst.get("own_modules", []))}
        recs, sinfo = [], {}
        if not inst["ok"]:
            summary["state"] = "install_failed"
            ctx["why_missing"] = "install_failed:" + inst["reason"]
        else:
            summary["python"] = inst["python"]
            run_sources = []
            for s in sources:
                exs = []
                for e in s["examples"]:
                    if e.get("over_cap"):
                        break
                    exs.append({"i": e["i"], "code": e["code"], "style": e["style"],
                                "want": e["want"], "warn": bool(e["options"].get("SHOW_WARNINGS")),
                                "skip": bool(e["options"].get("SKIP") or e["options"].get("MAGIC"))})
                if exs:
                    run_sources.append({"source": s["source"], "examples": exs, "stated": s["stated"]})
            elsewhere: dict = {}   # import statements written anywhere in the package's sources: a guess for other pages
            for s in sources:
                for name, stmts in s["stated"].items():
                    for st in stmts:
                        if st.startswith(("import ", "from ")) and st not in elsewhere.setdefault(name, []) and len(elsewhere[name]) < 4:
                            elsewhere[name].append(st)
            spec = {"own_modules": inst["own_modules"], "sources": run_sources, "elsewhere": elsewhere, "example_secs": LIMITS["example_secs"],
                    "source_secs": LIMITS["source_secs"], "deadline_secs": LIMITS["run_secs"]}
            recs, sinfo = sandbox_run(work, slot, spec)
            summary["sandbox"] = sinfo
            summary["state"] = "ran"
        rows, extra = grade(pkg, sources, recs, sinfo, ctx)
        # a module turned out to be missing at run time that is on the allowlist or that the package itself declares
        # as an optional dependency: build the environment again with it and run again, up to three times
        declared, found = declared_extras(meta), []
        for _ in range(3):
            missing = {r["rule"].split(":", 1)[1] for r in rows if r["rule"].startswith("needs_module_not_installed_with_package:")}
            need = sorted({d for d in (module_dist(m, declared) for m in missing) if d} - set(found))
            if not need or not inst["ok"] or STOP.is_set():
                break
            if sinfo.get("run_secs", 0) + sinfo.get("earlier_runs_secs", 0) > LIMITS["run_secs"] / 2:
                summary["modules_not_added_for_lack_of_time"] = need      # bounds one package to about three full runs
                break
            found = sorted({*found, *need})
            inst2 = install(pkg, sources, work, out, more_extras=tuple(found))
            if inst2.get("reason") == "index_rate_limited":
                raise RuntimeError("GET https://pypi.org: rate limited while adding modules")   # try the package later
            if not inst2["ok"] or inst2.get("extras_failed"):
                summary["extras_that_did_not_install"] = need
                break
            inst = inst2
            summary["install"] = {k: v for k, v in inst.items() if k != "own_modules"}
            summary["install"]["extras_found_at_run_time"] = found
            summary["python"] = inst["python"]
            ctx = {"own_modules": set(inst.get("own_modules", []))}
            spec["own_modules"] = inst["own_modules"]
            earlier = sinfo.get("run_secs", 0) + sinfo.get("earlier_runs_secs", 0)
            recs, sinfo = sandbox_run(work, slot, spec)
            sinfo["earlier_runs_secs"] = round(earlier, 1)
            summary["sandbox"] = sinfo
            rows, extra = grade(pkg, sources, recs, sinfo, ctx)
        again = second_run(sources, rows, spec, work, slot) if inst["ok"] and not STOP.is_set() else []
        if again:
            rows, extra = grade(pkg, sources, recs, sinfo, ctx, again)
        for r in rows:
            r["python"] = summary.get("python")
        summary.update(extra)
        # everything grading needs, so that a rule change can be applied later without running anything again
        (out / "raw").mkdir(exist_ok=True)
        with gzip.open(out / "raw" / f"{norm(pkg['name'])}.json.gz", "wt", encoding="utf-8") as f:
            json.dump({"pkg": pkg, "sources": sources, "records": recs, "second_run": again, "sandbox": sinfo,
                       "ctx": {**ctx, "own_modules": sorted(ctx["own_modules"])}}, f)
    except Exception as e:  # noqa: BLE001  (a rig failure on one package must not stop the run)
        summary["state"] = "rig_error"
        summary["rig_error"] = f"{type(e).__name__}: {e}"[:400]
        rows = []
    return finish(out, pkg, summary, rows, t0)


def finish(out: Path, pkg: dict, summary: dict, rows: list[dict], t0: float) -> dict:
    summary["total_secs"] = round(time.time() - t0, 1)
    summary["status_counts"] = dict(collections.Counter(r["status"] for r in rows))
    for r in rows:
        r["package_state"] = summary["state"]
    transient = (summary["state"] == "rig_error" and re.search(r"GET https|timed out|Connection|urlopen", summary.get("rig_error", ""))
                 or summary.get("install", {}).get("reason") == "index_rate_limited")
    path = out / ("failed" if transient else "done") / f"{norm(pkg['name'])}.json"
    path.parent.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False), encoding="utf-8")
    tmp.rename(path)
    if not transient:
        (out / "failed" / path.name).unlink(missing_ok=True)
    return summary


# ---------------------------------------------------------------- the run

def merge(out: Path) -> tuple[int, int]:
    """results.jsonl (one row per stated output) and packages_run.jsonl (one row per package) from done/."""
    files = sorted((out / "done").glob("*.json"))
    n_rows = 0
    with (out / "results.jsonl.tmp").open("w", encoding="utf-8") as fr, (out / "packages_run.jsonl.tmp").open("w", encoding="utf-8") as fp:
        for f in files:
            d = json.loads(f.read_text(encoding="utf-8"))
            fp.write(json.dumps(d["summary"], ensure_ascii=False) + "\n")
            for r in d["rows"]:
                fr.write(json.dumps(r, ensure_ascii=False) + "\n")
                n_rows += 1
    (out / "results.jsonl.tmp").rename(out / "results.jsonl")
    (out / "packages_run.jsonl.tmp").rename(out / "packages_run.jsonl")
    return len(files), n_rows


def regrade(out: Path) -> tuple[int, int]:
    """Apply the rules as they are now to the saved raw records; nothing is fetched, installed or run."""
    changed = n = 0
    for f in sorted((out / "raw").glob("*.json.gz")):
        done = out / "done" / (f.name[:-len(".json.gz")] + ".json")
        if not done.exists():
            continue
        with gzip.open(f, "rt", encoding="utf-8") as fh:
            raw = json.load(fh)
        d = json.loads(done.read_text(encoding="utf-8"))
        ctx = {**raw["ctx"], "own_modules": set(raw["ctx"]["own_modules"])}
        rows, extra = grade(raw["pkg"], raw["sources"], raw["records"], raw["sandbox"], ctx, raw.get("second_run") or [])
        for r in rows:
            r["python"] = d["summary"].get("python")
            r["package_state"] = d["summary"]["state"]
        old = [(r["status"], r["kind"], r["rule"]) for r in d["rows"]]
        new = [(r["status"], r["kind"], r["rule"]) for r in rows]
        changed += sum(a != b for a, b in zip(old, new)) + abs(len(old) - len(new))
        n += len(rows)
        d["rows"] = rows
        d["summary"].update(extra)
        d["summary"]["status_counts"] = dict(collections.Counter(r["status"] for r in rows))
        tmp = done.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        tmp.rename(done)
    merge(out)
    return n, changed


def select_packages(args) -> list[dict]:
    pkgs = [json.loads(ln) for ln in args.packages.read_text(encoding="utf-8").split("\n") if ln.strip()]
    if args.exclude:
        ex = {norm(x) for x in args.exclude.read_text().split()}
        pkgs = [p for p in pkgs if norm(p["name"]) not in ex]
    if args.only:
        want = [norm(x) for x in args.only.split(",")]
        by = {norm(p["name"]): p for p in pkgs}
        pkgs = [by[w] for w in want if w in by]
    if args.sample:
        pkgs = random.Random(args.seed).sample(pkgs, min(args.sample, len(pkgs)))
    if args.limit:
        pkgs = pkgs[:args.limit]
    return pkgs


def run(args) -> int:
    out: Path = args.out
    for d in ("done", "work", "uv-cache"):
        (out / d).mkdir(parents=True, exist_ok=True)
    if os.geteuid() != 0:
        print("the sandbox needs root (unshare, mount, cgroups)", file=sys.stderr)
        return 2
    RATE["log"] = out
    lock = open(out / "run.lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(f"another run is using {out}", file=sys.stderr)
        return 2
    for k in LIMITS:
        if getattr(args, k, None) is not None:
            LIMITS[k] = getattr(args, k)
    shutil.rmtree(out / "work", ignore_errors=True)   # leftovers of an interrupted run
    (out / "work").mkdir()
    pkgs = select_packages(args)
    todo = [p for p in pkgs if args.redo or not (out / "done" / f"{norm(p['name'])}.json").exists()]
    (out / "run_config.json").write_text(json.dumps({
        "rig_version": RIG_VERSION, "packages_file": str(args.packages), "selected": len(pkgs), "jobs": args.jobs,
        "limits": LIMITS, "pythons": PYTHONS, "only": args.only, "sample": args.sample, "seed": args.seed,
        "started_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}, indent=1))
    log(out, f"run start: {len(pkgs)} selected, {len(pkgs) - len(todo)} already done, {len(todo)} to do, jobs={args.jobs}")

    def stop(signum, frame):
        STOP.set()
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    slots: queue.Queue = queue.Queue()
    for i in range(args.jobs):
        slots.put(i)
    state = {"n": 0, "busy": 0, "cleaning": False}
    cond = threading.Condition()

    def guard() -> bool:
        """Called with `cond` held, before a package starts. Keeps the disk safe: clears this run's own uv
        cache (once no package is mid-install) when the cache is large or the disk is short."""
        cond.wait_for(lambda: not state["cleaning"])
        free = disk_free_gb(out)
        state["n"] += 1
        if state["n"] % 5 == 0 or free < args.min_free_gb:
            rc, o = run_cmd(["du", "-s", "-BM", str(out / "uv-cache")], 600)
            size = int(re.match(r"(\d+)", o).group(1)) / 1024 if rc == 0 and re.match(r"\d+", o) else 0
            if size > args.cache_max_gb or free < args.min_free_gb:
                log(out, f"disk guard: free {free:.1f} GB, uv cache {size:.1f} GB -> clearing this run's uv cache")
                state["cleaning"] = True
                cond.wait_for(lambda: state["busy"] == 0)
                run_cmd(["uv", "cache", "clean", "--quiet"], 900, uv_env(out))
                state["cleaning"] = False
                cond.notify_all()
                free = disk_free_gb(out)
        if free < args.min_free_gb:
            log(out, f"disk guard: only {free:.1f} GB free after clearing the cache; stopping (re-run to resume)")
            STOP.set()
            return False
        return True

    def worker(pkg: dict) -> None:
        if STOP.is_set():
            return
        slot = slots.get()
        started = False
        try:
            with cond:
                if STOP.is_set() or not guard():
                    return
                state["busy"] += 1
                started = True
            s = do_package(pkg, slot, args)
            if STOP.is_set() and s.get("sandbox", {}).get("killed") == "stop_requested":
                (out / "done" / f"{norm(pkg['name'])}.json").unlink(missing_ok=True)  # redo it on resume
                return
            c = s.get("status_counts", {})
            log(out, f"{s['package']} {s['version']}: {s['state']}, {s.get('stated_outputs', 0)} stated outputs "
                     f"{json.dumps(c, sort_keys=True)} {s['total_secs']}s" + (f" [{s['rig_error']}]" if s.get("rig_error") else ""))
        finally:
            shutil.rmtree(out / "work" / f"slot{slot}", ignore_errors=True)
            if started:
                with cond:
                    state["busy"] -= 1
                    cond.notify_all()
            slots.put(slot)

    for attempt in range(4):   # a package that could not be fetched (rate limit, network) is tried again at the end
        with cf.ThreadPoolExecutor(args.jobs) as ex:
            list(ex.map(worker, todo))
        todo = [p for p in todo if not (out / "done" / f"{norm(p['name'])}.json").exists()]
        if STOP.is_set() or not todo:
            break
        if attempt < 3:
            log(out, f"{len(todo)} packages could not be fetched; trying them again")
            STOP.wait(60)
    n_pk, n_rows = merge(out)
    log(out, f"run end{' (stopped early)' if STOP.is_set() else ''}: {n_pk} packages done, {len(todo)} still to do, {n_rows} rows in {out / 'results.jsonl'}")
    return 3 if STOP.is_set() else 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["run", "merge", "regrade"])
    ap.add_argument("--packages", type=Path, default=HERE / "packages.jsonl")
    ap.add_argument("--out", type=Path, required=True, help="scratch folder for environments, the uv cache and results")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--only", help="comma-separated package names")
    ap.add_argument("--exclude", type=Path, help="file of package names to leave out")
    ap.add_argument("--sample", type=int, help="random sample of this many packages (after --exclude)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--redo", action="store_true", help="run packages again even if done")
    ap.add_argument("--extract-only", action="store_true", help="stop after counting stated outputs; install nothing")
    ap.add_argument("--min-free-gb", type=float, default=12.0, help="stop when the disk has less than this free")
    ap.add_argument("--cache-max-gb", type=float, default=15.0, help="clear this run's uv cache above this size")
    for k, v in LIMITS.items():
        ap.add_argument("--" + k.replace("_", "-"), type=type(v), default=None, help=f"default {v}")
    args = ap.parse_args()
    if args.mode == "merge":
        print(merge(args.out))
        return 0
    if args.mode == "regrade":
        n, changed = regrade(args.out)
        print(f"regraded {n} rows from saved records; {changed} verdicts changed")
        return 0
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
