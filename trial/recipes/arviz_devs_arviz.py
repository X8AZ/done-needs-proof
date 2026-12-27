"""Recipe for arviz-devs/arviz (pure Python; two different layouts inside the 24-month window).

Legacy line, up to 2025-12-19 (commit c7f56c5 turned the library into a meta-package):
    setup.py + requirements*.txt, package at arviz/, tests inside the package at arviz/tests/.
Meta-package line, 1.0.0rc0 onwards:
    pyproject.toml (flit_core), package at src/arviz/ (one __init__.py that re-exports arviz_base, arviz_stats
    and arviz_plots), tests at tests/.

Notes are in trial/recipes/arviz_devs_arviz.NOTES.md.
"""
from __future__ import annotations

import datetime
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from .. import config as C
from . import _base

REPO = "arviz-devs/arviz"
PACKAGE = "arviz"
PYTHON = "3.12"     # legacy CI ran 3.10-3.12 (optional dependencies on 3.12); the meta-package needs >=3.12

# Dependencies are resolved as of each fix commit's own time. The nine candidates are 29 days to 7 months
# apart and the meta-package pins its three sibling packages to one release line per commit, so a date window
# would only make dependencies older without making two candidates share an environment.
ENV_STEP_DAYS = 0

# The codebase's own addopts are "--strict -rsf --durations=20 -p no:warnings" (pytest.ini, both lines).
# Kept: "-p no:warnings" (how its CI runs the suite) and the marker check under its current name ("--strict"
# means more than that from pytest 9). Dropped: report and timing options.
PYTEST_ARGS = ["-o", "addopts=-p no:warnings --strict-markers"]

# The two plotting test files hold about 1,000 tests between them and are run whole, three times per bug.
# Measured on the shared machine at load 25-30: see the notes. The default 1800 s would be too close.
TEST_TIMEOUT = 3600

ENV = {
    "NUMBA_DISABLE_JIT": "1",        # as in the codebase's CI (.azure-pipelines): no JIT compile, no numba cache
    "ARVIZ_REQUIRE_ALL_DEPS": "1",   # as in its CI: a missing optional dependency is an error, never a silent skip
}

# What the legacy test files under arviz/tests need beyond requirements.txt and requirements-optional.txt.
# From requirements-external.txt only numpyro is installed (two candidates change its tests). torch, pyro-ppl,
# pystan, cmdstanpy and emcee are left out: gigabytes, or they need a Stan toolchain; see the notes.
LEGACY_TEST_REQUIREMENTS = ["pytest", "cloudpickle"]
LEGACY_EXTERNAL = ["numpyro"]

# A requirement written as a bare git URL: "name[extras] @ git+https://github.com/owner/repo" with no revision.
GIT_REQ = re.compile(r"([A-Za-z0-9_.-]+)\s*(\[[^\]\"']*\])?\s*@\s*git\+(https://github\.com/[\w.-]+/[\w.-]+?)(?:\.git)?(?=[\s\"',;]|$)")


def is_meta(ctx) -> bool:
    """True from the commit that made arviz a flit meta-package (pyproject.toml has a [project] table)."""
    text = ctx.show("pyproject.toml") or ""
    return bool(re.search(r"^\[project\]", text, re.M))


def _req_file(ctx, name: str) -> list[str]:
    out = []
    for line in (ctx.show(name) or "").splitlines():
        line = line.split("#", 1)[0].strip()
        if line and not line.startswith("-"):
            out.append(line)
    return out


def _git(*args, **kw) -> str:
    return subprocess.run(["git", *map(str, args)], check=True, capture_output=True, text=True, timeout=900, **kw).stdout


def _as_of_tree(ctx, url: str, when: datetime.datetime, found: dict) -> Path:
    """Plain export of `url`'s default branch as it was at `when`, with the same rule applied to its own bare
    git requirements. Fills `found` with {distribution name: export folder} for everything reached.

    Why: for a few weeks before 1.0 arviz, arviz-plots and arviz-stats required each other's *unreleased* main
    branches ("pkg @ git+https://github.com/arviz-devs/pkg", no revision). Installed today that means today's
    main, which no longer matches the February 2026 code. A bare git requirement means "the default branch on
    the day of the commit", so each one is pinned to the last commit before the fix commit's time. The nested
    requirements live in the dependency's own metadata and uv refuses two different URLs for one package, so
    the exports' pyproject.toml files are rewritten to point at each other (nothing else in them is touched)."""
    repo = url.rsplit("/", 1)[1]
    root = ctx.cache_dir / "git-deps"
    mirror = root / (repo + ".git")
    with C.file_lock(f"arviz-gitdep-{repo}"):
        if not mirror.exists():
            root.mkdir(parents=True, exist_ok=True)
            _git("clone", "-q", "--bare", url, mirror)             # needs github.com, root side only
        sha = _git("-C", mirror, "rev-list", "-1", f"--before={when.isoformat()}", "HEAD").strip()
        if not sha:
            raise RuntimeError(f"no commit of {url} before {when.isoformat()}")
        # the commit is part of the folder name, so the lock file of the environment records it
        dest = root / ("asof-" + when.strftime("%Y%m%dT%H%M%SZ")) / f"{repo}-{sha[:12]}"
        text = _git("-C", mirror, "show", f"{sha}:pyproject.toml")
        name = _base._norm(tomllib.loads(text)["project"]["name"])
        if name in found:
            return found[name]
        found[name] = dest
        if not (dest / ".dnp_export").exists():
            if dest.exists():
                shutil.rmtree(dest)
            dest.mkdir(parents=True)
            tar = subprocess.run(["git", "-C", str(mirror), "archive", sha], check=True, capture_output=True, timeout=900)
            subprocess.run(["tar", "-x", "-C", str(dest)], input=tar.stdout, check=True, timeout=900)
            (dest / ".dnp_export").write_text(f"{url}@{sha}\n")
    # outside the lock: the nested repositories take their own
    def nested(m: re.Match) -> str:
        sub = _as_of_tree(ctx, m.group(3), when, found)
        return f"{m.group(1)}{m.group(2) or ''} @ file://{sub}"
    patched = GIT_REQ.sub(nested, text)
    if patched != (dest / "pyproject.toml").read_text():
        (dest / "pyproject.toml").write_text(patched)
    return dest


def _pin_git(ctx, reqs: list[str]) -> list[str]:
    """Replace bare git requirements (and whatever they pull in the same way) by as-of-date exports."""
    if not any(GIT_REQ.fullmatch(r.strip()) for r in reqs):
        return reqs
    when = datetime.datetime.fromisoformat(ctx.task["date"]).astimezone(datetime.timezone.utc)
    found: dict = {}
    extras: dict = {}
    for r in reqs:
        m = GIT_REQ.fullmatch(r.strip())
        if m:
            tree = _as_of_tree(ctx, m.group(3), when, found)
            extras[next(n for n, t in found.items() if t == tree)] = m.group(2) or ""
    # a package reached through a git requirement replaces any released version of it asked for by number
    out = [r for r in reqs if not GIT_REQ.fullmatch(r.strip()) and _base._norm(r) not in found]
    for r in reqs:
        if not GIT_REQ.fullmatch(r.strip()) and _base._norm(r) in found:
            m = re.search(r"\[[^\]]*\]", r)
            extras.setdefault(_base._norm(r), m.group(0) if m else "")
    return out + [f"{n}{extras.get(n, '')} @ file://{t}" for n, t in sorted(found.items())]


def requirements(ctx) -> list[str]:
    if is_meta(ctx):
        reqs = _pin_git(ctx, _base.pyproject_requirements(ctx, ["test"]) + ["pytest"])
    else:
        reqs = _req_file(ctx, "requirements.txt") + _req_file(ctx, "requirements-optional.txt")
        reqs += [r for r in _req_file(ctx, "requirements-external.txt") if _base._norm(r) in LEGACY_EXTERNAL]
        reqs += LEGACY_TEST_REQUIREMENTS
    return sorted({r.strip() for r in reqs if _base._norm(r) != "arviz"})
