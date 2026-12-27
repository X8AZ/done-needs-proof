"""Recipe for MDAnalysis/mdanalysis: compiled (Cython + C, setuptools), two distributions in one repository.

Layout of every commit in the 24-month window:

    package/      the library; pyproject.toml, setup.py and 13 Cython extensions under package/MDAnalysis/
    testsuite/    MDAnalysisTests, a separate distribution; its data files (about 100 MB) are in the repository,
                  so no test data has to be fetched

What this recipe does differently from the defaults, and why:

* requirements: there is no pyproject.toml at the top, so the list is read from package/pyproject.toml of the
  commit (build requirements, dependencies, and the optional groups the tests exercise) plus what the project's
  own CI adds and PyPI can supply.
* install: the extensions are compiled ONCE per distinct set of build inputs, from a pristine export of the
  commit, in a sandbox, and kept in the root-only build cache. Every working copy whose build inputs are the
  commit's own gets the cached modules copied in (a few seconds); a working copy whose build inputs differ (an
  agent edited a .pyx or setup.py) is compiled in place and never written to the cache. Binaries found in a
  working copy are always thrown away first, so a grading tree never runs a binary an agent left behind.
  Both distributions are then made importable with one .pth file in the tree's thin venv.
* pytest: run from the top of the tree with testsuite/pyproject.toml as the configuration (the project's own
  filterwarnings), ids relative to the top so they match the changed paths, and a per-test timeout. A small plugin
  takes the working copy's own path out of the ids that contain one (test_universe.py, for example); without it
  such a test has a different id in every copy and could never be graded.

See trial/recipes/MDAnalysis_mdanalysis.notes.md for what was measured.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import re
import shutil
import time
import tomllib
from pathlib import Path

REPO = "MDAnalysis/mdanalysis"
PACKAGE = "MDAnalysis"
PYTHON = "3.12"            # requires-python is >=3.10 at the start of the window and >=3.11 at the end
# Dependencies are resolved as of the latest of these days that is not after the fix (00:00 UTC). Fixed 30-day
# windows would need 23 environments of about 600 MB each beyond what they share, more disk than there is; these six
# days sit just before the six clusters the 56 fixes fall into, so a fix's dependencies are 0 to 138 days older
# than the fix and never newer. 2026-06-23 is the day of the numpy 2.5 compatibility fix.
ENV_DAYS = ["2024-12-28", "2025-07-20", "2025-11-14", "2026-03-06", "2026-06-23", "2026-10-04"]
TEST_TIMEOUT = 2400        # seconds for one reference run of the changed test files

# Optional-dependency groups of package/pyproject.toml that the tests exercise ("doc" is left out).
EXTRAS = ["extra_formats", "analysis", "parallel"]
# pytest + hypothesis are the test suite's own requirements (testsuite/setup.py). pytest-timeout, openmm and
# duecredit are what the project's CI installs on top (.github/actions/setup-deps) and PyPI has for Linux.
# Not installable here, so the tests that need them are skipped and show up in skipped_at_fix_count:
# distopia >= 0.4 (conda only; PyPI stops at 0.2.0), and the HOLE2 and ClustalW binaries (conda only).
EXTRA_REQUIREMENTS = ["pytest", "hypothesis", "pytest-timeout", "openmm", "duecredit"]
# Three MDAKits in the dependency list (waterdynamics, pathsimanalysis, mdahole2) depend on MDAnalysis, so the
# resolver adds a released MDAnalysis (always older than the fix: dependencies are resolved as of a date no
# later than the fix commit). The rig uninstalls it from the shared environment before anything runs.
DROP_REQUIREMENTS = ["MDAnalysisTests", "distopia"]

PER_TEST_TIMEOUT = 300     # CI uses 200 on idle runners; a test that hangs before the fix then fails by itself
                           # instead of taking the whole reference run with it
ID_PLUGIN = "_dnp_mda_ids"
ID_PLUGIN_SOURCE = '''"""Test ids must be the same in every working copy: drop the copy's own path from them."""
import os

import pytest


@pytest.hookimpl(tryfirst=True)
def pytest_itemcollected(item):
    for top in {str(item.config.rootpath), os.path.realpath(item.config.rootpath)}:
        if top + os.sep in item._nodeid:
            item._nodeid = item._nodeid.replace(top + os.sep, "")
'''
BUILD_JOBS = int(os.environ.get("DNP_MDA_BUILD_JOBS", "1"))   # compiler processes for one build of the extensions
BUILD_TIMEOUT = 3600

# Files that decide what the compiled modules contain. package/pyproject.toml is not one of them: with
# `setup.py build_ext` it only supplies metadata.
BUILD_INPUT = re.compile(r"^package/(setup\.py|setup\.cfg|MDAnalysis/.*\.(pyx|pxd|pxi|c|h|cc|cpp|hpp))$")


# ---- dependencies ----------------------------------------------------------------------------------------

def exclude_newer(ctx) -> str:
    when = datetime.datetime.fromisoformat(ctx.task["date"]).astimezone(datetime.timezone.utc)
    days = [d for d in ENV_DAYS if d <= when.strftime("%Y-%m-%d")]
    return f"{days[-1]}T00:00:00Z" if days else when.strftime("%Y-%m-%dT%H:%M:%SZ")


# imdclient 0.2.2 (what the project asks for from October 2025 on) was uploaded a day after the 2025-07-20 cut, so for
# that one window it is named by its file. It is still older than every fix it is used for.
IMDCLIENT_URL = ("imdclient @ https://files.pythonhosted.org/packages/26/5d/"
                 "4713dd1c4d508e7d6854ae8e7a74679e2846c2a69be6575b9ab99eba56a8/imdclient-0.2.2-py3-none-any.whl")


def _declared(ctx, rev: str) -> set[str]:
    text = ctx.show("package/pyproject.toml", rev)
    if text is None:
        raise RuntimeError(f"{rev}: no package/pyproject.toml")
    data = tomllib.loads(text)
    project = data.get("project", {})
    reqs = list(data.get("build-system", {}).get("requires", [])) + list(project.get("dependencies", []))
    for group in EXTRAS:
        reqs += project.get("optional-dependencies", {}).get(group, [])
    return {r.strip() for r in reqs}


def requirements(ctx) -> list[str]:
    """The parent's requirements together with the fix's: a fix that starts to use a new optional library (3 of the
    56) can only be tested where that library is installed. The working agent sees the library in its environment,
    not where it comes from."""
    from . import _base
    reqs = _declared(ctx, ctx.rev) | _declared(ctx, ctx.task["fix_sha"]) | set(EXTRA_REQUIREMENTS)
    drop = {_base._norm(d) for d in DROP_REQUIREMENTS} | {_base._norm(PACKAGE)}
    late_imd = exclude_newer(ctx).startswith("2025-07-20")
    return sorted({IMDCLIENT_URL if late_imd and _base._norm(r) == "imdclient" else r
                   for r in reqs if _base._norm(r) not in drop})


# ---- tests -----------------------------------------------------------------------------------------------

def is_test(path: str) -> bool:
    """The held-back part of a fix is whatever it changed under testsuite/ (tests, helpers and data files)."""
    return path.startswith("testsuite/")


def pytest_args(ctx) -> list[str]:
    # -c: the project's pytest settings live in testsuite/pyproject.toml. --rootdir=. keeps test ids relative
    # to the top of the tree ("testsuite/MDAnalysisTests/..."), the same form as the changed paths.
    # -p: a few tests put the full path of a data file in their id; the plugin (written by install) makes it relative.
    return ["-p", ID_PLUGIN, "-c", "testsuite/pyproject.toml", "--rootdir", ".", "-o", "addopts=", f"--timeout={PER_TEST_TIMEOUT}"]


# ---- install ---------------------------------------------------------------------------------------------

def _blob_sha(data: bytes) -> str:
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def _toolchain(ctx) -> str:
    """Everything outside the tree that the compiled modules depend on."""
    from .. import config as C
    pins = {line.split("==")[0]: line for line in ctx.env["lock"].splitlines()
            if line.split("==")[0] in ("numpy", "cython", "setuptools")}
    gcc = C.sh(["gcc", "-dumpfullversion"], check=False).stdout.strip()
    return json.dumps({"python": ctx.env["python"], "pins": pins, "gcc": gcc, "machine": os.uname().machine},
                      sort_keys=True)


def _key(toolchain: str, inputs: dict[str, str]) -> str:
    return hashlib.sha256((toolchain + "\n" + json.dumps(sorted(inputs.items()))).encode()).hexdigest()[:24]


def _commit_inputs(ctx) -> dict[str, str]:
    """{path: git blob id} of the build inputs at the commit being built, straight from the clone."""
    out = {}
    for line in ctx.git("ls-tree", "-r", ctx.rev, "package").splitlines():
        meta, path = line.split("\t", 1)
        mode, kind, sha = meta.split()
        if kind == "blob" and mode != "120000" and BUILD_INPUT.match(path):
            out[path] = sha
    return out


def _tree_inputs(tree: Path) -> dict[str, str]:
    """The same for a working copy on disk. A link where a build input should be makes the copy 'different'."""
    out = {}
    for root, dirs, files in os.walk(tree / "package", followlinks=False):
        dirs[:] = [d for d in dirs if d not in ("build", "doc", "__pycache__") and not (Path(root) / d).is_symlink()]
        for name in files:
            full = Path(root) / name
            rel = full.relative_to(tree).as_posix()
            if BUILD_INPUT.match(rel):
                out[rel] = "link" if full.is_symlink() else _blob_sha(full.read_bytes())
    return out


def _remove_binaries(tree: Path) -> None:
    """Delete compiled modules and build leftovers from a working copy (never follows a link)."""
    build = tree / "package" / "build"
    if build.is_symlink():
        build.unlink()
    elif build.is_dir():
        shutil.rmtree(build, ignore_errors=True)
    for root, dirs, files in os.walk(tree / "package", followlinks=False):
        dirs[:] = [d for d in dirs if not (Path(root) / d).is_symlink()]
        for name in files:
            if name.endswith((".so", ".o")):
                (Path(root) / name).unlink(missing_ok=True)


def _build_command(python, jobs: int) -> list:
    return [python, "setup.py", "build_ext", "--inplace", "-j", str(max(1, jobs))]


def _cached_build(ctx, key: str) -> Path:
    """Folder holding the compiled modules for this commit's build inputs, building them first if needed.
    The build is made from a pristine export of package/ in its own sandbox, never from a working copy."""
    from .. import config as C
    from .. import envs, sandbox
    entry = ctx.cache_dir / key
    if (entry / "build.json").exists():
        return entry
    with C.file_lock(f"mdabuild-{key}"):
        if (entry / "build.json").exists():
            return entry
        t0 = time.time()
        work = sandbox.new_workdir(f"b-mda-{key}")
        try:
            tree = work / PACKAGE
            paths = [p for p in ctx.git("ls-tree", "-r", "--name-only", ctx.rev, "package").splitlines()
                     if not p.startswith("package/doc/")]
            envs.export(ctx.repo, ctx.rev, tree, paths)
            sandbox.allow_env(work, ctx.env["path"])
            envs.thin_venv(ctx.env, tree)
            sandbox.chown_tree(work, C.GRADE_USER)
            r = sandbox.run(_build_command(tree / ".venv/bin/python", BUILD_JOBS), work=work, user=C.GRADE_USER,
                            cwd=tree / "package", net=False, timeout=BUILD_TIMEOUT,
                            env=envs.tree_env(ctx.recipe, work, tree, C.GRADE_USER))
            if r["returncode"] != 0 or r["timed_out"]:
                raise RuntimeError(f"building the extensions of {ctx.rev[:10]} failed "
                                   f"({'timeout' if r['timed_out'] else r['returncode']}):\n"
                                   f"{(r['stdout'] + r['stderr'])[-2500:]}")
            tmp = ctx.cache_dir / f".{key}.{os.getpid()}.tmp"
            shutil.rmtree(tmp, ignore_errors=True)
            modules = []
            for so in sorted((tree / "package" / "MDAnalysis").rglob("*.so")):
                if so.is_symlink() or not so.is_file():
                    continue
                rel = so.relative_to(tree)
                (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(so, tmp / rel)
                modules.append(rel.as_posix())
            if not modules:
                raise RuntimeError(f"building the extensions of {ctx.rev[:10]} produced no modules:\n{r['stdout'][-1500:]}")
            (tmp / "build.json").write_text(json.dumps({
                "key": key, "built_from": ctx.rev, "toolchain": json.loads(_toolchain(ctx)), "modules": modules,
                "build_seconds": round(time.time() - t0, 1), "build_jobs": BUILD_JOBS, "built": C.now()}, indent=1))
            shutil.rmtree(entry, ignore_errors=True)
            os.replace(tmp, entry)
        finally:
            sandbox.remove_workdir(work)
    return entry


def _version(ctx) -> str:
    text = ctx.show("package/MDAnalysis/version.py") or ""
    m = re.search(r"""^__version__\s*=\s*["']([^"']+)["']""", text, re.M)
    return (m.group(1) if m else "0.0.0").replace("-dev", ".dev")


def install(ctx) -> None:
    """Compiled modules into the tree (from the cache, or built in place if the tree's build inputs are not the
    commit's), then both distributions on the thin venv's path. Raises if MDAnalysis does not import from the tree."""
    from .. import sandbox
    tree, python = Path(ctx.tree), Path(ctx.tree) / ".venv/bin/python"
    uid, gid = sandbox.ids(ctx.user)
    if not (tree / "package" / "MDAnalysis").is_dir() or (tree / "package").is_symlink() \
            or (tree / "package" / "MDAnalysis").is_symlink():
        raise RuntimeError("package/MDAnalysis is missing from the tree or is a link")
    _remove_binaries(tree)
    toolchain, commit_inputs = _toolchain(ctx), _commit_inputs(ctx)
    if _tree_inputs(tree) == commit_inputs:
        entry = _cached_build(ctx, _key(toolchain, commit_inputs))
        root = os.path.realpath(tree)
        for rel in json.loads((entry / "build.json").read_text())["modules"]:
            dest = tree / rel
            if os.path.realpath(dest.parent) != os.path.join(root, os.path.dirname(rel)):
                raise RuntimeError(f"{os.path.dirname(rel)} in the tree is not a plain folder")
            if dest.is_symlink() or dest.exists():
                dest.unlink()
            shutil.copyfile(entry / rel, dest)
            os.chown(dest, uid, gid)
            os.chmod(dest, 0o755)
    else:
        # The tree's .pyx / .c / setup.py are not the commit's (an agent changed them): compile what is there,
        # in the tree's own sandbox, and keep the result out of the cache.
        ctx.run(["sh", "-c", 'cd package && exec "$@"', "sh", *_build_command(python, BUILD_JOBS)],
                timeout=BUILD_TIMEOUT)

    site = next((tree / ".venv" / "lib").glob("python*/site-packages"))
    version = _version(ctx)
    written = [site / "_dnp_mdanalysis.pth"]
    written[0].write_text(f"{tree}/package\n{tree}/testsuite\n")
    written.append(site / f"{ID_PLUGIN}.py")
    written[-1].write_text(ID_PLUGIN_SOURCE)
    for dist in ("MDAnalysis", "MDAnalysisTests"):     # so that `pip list` and importlib.metadata know both
        info = site / f"{dist}-{version}.dist-info"
        info.mkdir(exist_ok=True)
        (info / "METADATA").write_text(f"Metadata-Version: 2.1\nName: {dist}\nVersion: {version}\n")
        (info / "INSTALLER").write_text("dnp-trial\n")
        (info / "RECORD").write_text("")
        written += [info, info / "METADATA", info / "INSTALLER", info / "RECORD"]
    for path in written:
        os.chown(path, uid, gid)
    ctx.run([python, "-c",
             "import os, sys, MDAnalysis, MDAnalysisTests\n"
             "from MDAnalysis.lib import c_distances, _cutil, nsgrid, qcprot\n"
             "from MDAnalysis.lib.formats import libdcd, libmdaxdr\n"
             "here = os.path.realpath(os.getcwd())\n"
             "for m in (MDAnalysis, MDAnalysisTests, c_distances, libdcd):\n"
             "    assert os.path.realpath(m.__file__).startswith(here + os.sep), m.__file__\n"
             "print(MDAnalysis.__version__)"], timeout=600)
