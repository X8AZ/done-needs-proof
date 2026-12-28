"""Recipe for pymc-devs/pymc (pure Python, setuptools + versioneer, tests in tests/).

pymc itself needs no compiler to install, but its engine does at test time: pytensor 2.x compiles C with g++
and pytensor 3.x compiles with numba, both into $HOME/.pytensor, which is the run's own home folder. A fresh
tree therefore starts with an empty compile cache, and that is where most of a test run's time goes.

Dependencies live in three places and move during the window, so `requirements` is written out here:
  runtime   requirements.txt (until 2026-10-07), then [project].dependencies in pyproject.toml
  build     [build-system].requires (setuptools, versioneer)
  tests     conda-envs/environment-test.yml, or the jax / alternative-backends file for a fix whose changed
            tests are the ones pymc's CI runs there (numpyro, blackjax, nutpie). Conda names are mapped to PyPI
            names; lint and BLAS-vendor lines are dropped.

pymc pins pytensor to one minor version and moves the pin every few weeks, usually within a day of the release
it asks for. `exclude_newer` is therefore the later of the pin's adoption and the start of the fix's 30-day
window: bugs fixed under one pin in one window share one environment.
"""
import datetime
import re
import tomllib

from . import _base

REPO = "pymc-devs/pymc"
PACKAGE = "pymc"
PYTHON = "3.12"          # python_requires is >=3.10 at the start of the window and >=3.12 at the end
ENV_STEP_DAYS = 30       # used by exclude_newer below
TEST_TIMEOUT = 3600      # one changed test file with a cold compile cache can take most of an hour
# pymc's CI pins numba's code generation target (since 2026-07-21) because AVX-512 code generation crashes
# LLVM's loop vectorizer; this machine has AVX-512. Set for every commit so results do not depend on the CPU.
# PYTENSOR_FLAGS sets only the BLAS to link (needs `apt-get install libopenblas-dev`): installed from PyPI,
# pytensor finds none by itself and warns, and pymc's tests turn warnings into errors. The mode is left alone:
# each pytensor version runs in its own default mode.
ENV = {"NUMBA_CPU_NAME": "generic", "NUMBA_CPU_FEATURES": "", "PYTENSOR_FLAGS": "blas__ldflags=-lopenblas"}
# pyproject's addopts is only "--color=yes", so the default PYTEST_ARGS (clear addopts) is right.
# xfail_strict = true stays in force from [tool.pytest.ini_options].

# pymc's CI runs every test file in one of two conda environments. The same split is used here.
ENV_FILES = {"test": ["conda-envs/environment-test.yml"],
             "alt": ["conda-envs/environment-alternative-backends.yml", "conda-envs/environment-jax.yml"]}
ALT_TESTS = {"tests/sampling/test_jax.py", "tests/sampling/test_mcmc_external.py",
             "tests/distributions/test_random_alternative_backends.py"}
CONDA_TO_PYPI = {"python-graphviz": "graphviz", "netcdf4": "netCDF4"}
# Not needed to run tests (lint, coverage, conda plumbing, BLAS vendor choice). pytensor is dropped from the
# conda files because the runtime file is the authority for its pin.
SKIP = {"blas", "libblas", "mkl-service", "pip", "python", "pre-commit", "mypy", "types-cachetools", "pytest-cov",
        "pytensor"}
# The v3 branch of pytensor that pymc tracked from 2026-03-24 to 2026-05-05, before pytensor 3.0.0 was released.
# A branch name is not a pin; a commit of that branch is chosen by date in `_git_pin`.
GIT_REQ = re.compile(r"^\s*([A-Za-z0-9_.-]+)\s*@\s*git\+(https://github\.com/[^@\s]+?)(?:\.git)?@(\S+)\s*$")

_cache: dict = {}


def _runtime(ctx, rev=None) -> list[str]:
    text = ctx.show("requirements.txt", rev)
    if text is not None:
        return [ln.strip() for ln in text.splitlines() if ln.strip() and not ln.lstrip().startswith("#")]
    data = tomllib.loads(ctx.show("pyproject.toml", rev) or "")
    return list(data.get("project", {}).get("dependencies", []))


def _conda(text: str) -> list[str]:
    """Requirement strings from the `dependencies:` part of a conda environment file (and its nested pip list)."""
    out, on = [], False
    for line in text.splitlines():
        if line.startswith("dependencies:"):
            on = True
            continue
        m = re.match(r"\s*-\s+(.*?)\s*(#.*)?$", line)
        if not (on and m) or m.group(1).endswith(":") or "git+" in m.group(1):
            continue
        req = m.group(1)
        name = _base._norm(re.split(r"[\s=<>!~]", req, maxsplit=1)[0])
        if name in SKIP or req.count("=") > 1 and "==" not in req and ">=" not in req and "<=" not in req:
            continue                                        # e.g. libblas=*=*mkl
        rest = req[len(re.split(r"[\s=<>!~]", req, maxsplit=1)[0]):].strip()
        rest = re.sub(r"^=(?=[^=])", "==", rest)            # conda "mypy=1.5.1" is pip "mypy==1.5.1"
        out.append(CONDA_TO_PYPI.get(name, name) + rest.replace(" ", ""))
    return out


def _git_pin(ctx, req: str) -> str:
    """`name @ git+URL@branch` -> the same with the branch replaced by its last commit before the fix date.
    Root side, read-only: `git ls-remote` cannot tell dates, so a blobless clone of the dependency is kept in
    the recipe's cache folder."""
    m = GIT_REQ.match(req)
    if not m:
        return req
    name, url, ref = m.groups()
    if re.fullmatch(r"[0-9a-f]{40}", ref):
        return req
    clone = ctx.cache_dir / ("dep-" + _base._norm(name) + ".git")
    from .. import config as C
    if not clone.exists():
        clone.parent.mkdir(parents=True, exist_ok=True)
        C.sh(["git", "clone", "--bare", "--filter=blob:none", "-q", url, clone], timeout=1800)
    sha = C.sh(["git", "-C", clone, "rev-list", "-1", "--before", ctx.task["date"], ref], check=False).stdout.strip()
    if not sha:
        raise RuntimeError(f"{req!r}: branch {ref} has no commit before {ctx.task['date']} (or no longer exists)")
    return f"{name} @ git+{url}@{sha}"


def _flavour(ctx) -> str:
    """Which of pymc's two CI environments the fix's changed test files run in."""
    changed = ctx.git("diff", "--no-renames", "--name-only", ctx.task["parent_sha"], ctx.task["fix_sha"]).split()
    return "alt" if any(p in ALT_TESTS for p in changed) else "test"


def requirements(ctx) -> list[str]:
    reqs = [_git_pin(ctx, r) for r in _runtime(ctx)]
    data = tomllib.loads(ctx.show("pyproject.toml") or "")
    reqs += data.get("build-system", {}).get("requires", [])
    reqs.append("matplotlib")                    # conda's arviz package brings it in pymc's CI; PyPI's arviz 1.x does not
    reqs += ["pytest", "betterproto>=2.0.0b1"]   # mcbackend pins a beta of betterproto; uv only considers
                                                 # pre-releases of a package asked for by name with such a specifier
    if _flavour(ctx) == "test":
        reqs += _conda(ctx.show(ENV_FILES["test"][0]) or "")
    else:
        conda = next((_conda(t) for t in map(ctx.show, ENV_FILES["alt"]) if t is not None), [])
        nutpie = data.get("project", {}).get("optional-dependencies", {}).get("nutpie", [])
        if not any(_base._norm(r) == "nutpie" for r in conda):
            # Early in the window CI has no nutpie (its tests skip themselves); from 2026-04-27 CI installs
            # nutpie's main branch on top of the conda environment, which upgrades zarr past the file's own
            # "<3". Here: the newest nutpie release as of the pin date, and zarr is left to nutpie.
            conda = [r for r in conda if _base._norm(r) != "zarr"] + (nutpie or ["nutpie"])
        reqs += conda
    # tests/progress_bar/test_marimo.py skips itself without marimo, and pymc's CI does not install it.
    # A skipped test can never show a fix, so install it wherever pymc has marimo support.
    if ctx.show("pymc/progress_bar/marimo_progress.py") is not None:
        reqs.append("marimo")
    drop = {_base._norm(d) for d in ctx.recipe.DROP_REQUIREMENTS} | {"pymc"}
    return sorted({r.strip() for r in reqs if _base._norm(r) not in drop})


def _pytensor_pin(ctx, rev) -> str:
    return "\n".join(sorted(r.replace(" ", "") for r in _runtime(ctx, rev) if _base._norm(r) == "pytensor"))


def exclude_newer(ctx) -> str:
    """The later of (a) the commit time at which the pytensor pin in force at the parent commit was adopted and
    (b) the start of the fix's ENV_STEP_DAYS window; never later than the fix. Bugs fixed under one pin in one
    window resolve to the same date and share one environment, the dependencies are at most ENV_STEP_DAYS older
    than the fix, and the pytensor release the pin asks for always exists at that date (a plain window start
    can fall before it: the pin is usually moved within a day of the release)."""
    parent = ctx.task["parent_sha"]
    if parent not in _cache:
        pin, when = _pytensor_pin(ctx, parent), None
        log = ctx.git("log", "--first-parent", "--format=%H %cI", parent, "--", "requirements.txt", "pyproject.toml")
        for line in log.splitlines():
            sha, date = line.split()
            if _pytensor_pin(ctx, sha) != pin:
                break
            when = date
        fix = datetime.datetime.fromisoformat(ctx.task["date"])
        adopted = datetime.datetime.fromisoformat(when) if when else fix
        step = ENV_STEP_DAYS * 86400
        window = datetime.datetime.fromtimestamp(int(fix.timestamp()) // step * step, datetime.timezone.utc)
        _cache[parent] = min(max(adopted, window), fix).astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return _cache[parent]
