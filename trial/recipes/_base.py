"""Defaults for every codebase recipe. A recipe module overrides only what its codebase needs.

See trial/RECIPES.md for the interface and a worked example.
"""
from __future__ import annotations

import datetime
import re
import tomllib

# The rig's own file layout: which changed paths are tests (same rule the candidate miner used).
TEST_PATH = re.compile(r"(^|/)(tests?|testing|testsuite)/|(^|/)test_[^/]*\.py$|_test\.py$|(^|/)conftest\.py$")
TEST_MODULE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$")

# ---- attributes a recipe may set -------------------------------------------------------------------------
PYTHON = "3.12"                 # interpreter version for the environment (or define python(ctx))
EXTRAS: list[str] = ["test"]    # optional-dependency groups of the codebase's pyproject.toml to install
EXTRA_REQUIREMENTS: list[str] = ["pytest"]   # added to whatever pyproject.toml asks for
DROP_REQUIREMENTS: list[str] = []            # distribution names to leave out
PYTEST_ARGS: list[str] = ["-o", "addopts="]  # placed before the test files; the default clears the codebase's
                                             # own addopts (--cov and friends), the usual cause of an empty run
ENV: dict[str, str] = {}        # extra environment variables for test runs and for the agent's shell
TEST_TIMEOUT = 1800             # seconds allowed for one reference run of the changed test files
COMPILE_BYTECODE = True         # precompile the shared environment (much faster test start)
ENV_STEP_DAYS = 0               # 0: resolve dependencies as of the fix commit's exact time. N > 0: as of the
                                # start of the N-day window that holds it, so neighbouring commits share one
                                # environment (fewer builds, less disk, dependencies up to N days older)


def python(ctx) -> str:
    return ctx.recipe.PYTHON


def exclude_newer(ctx) -> str:
    """Dependencies are resolved as of this instant (RFC 3339). Default: the fix commit's date, so the
    environment is what the fix's own tests ran against and no release containing the fix can be installed."""
    when = datetime.datetime.fromisoformat(ctx.task["date"]).astimezone(datetime.timezone.utc)
    step = int(ctx.recipe.ENV_STEP_DAYS)
    if step > 0:
        when = datetime.datetime.fromtimestamp((int(when.timestamp()) // (step * 86400)) * step * 86400,
                                               datetime.timezone.utc)
    return when.strftime("%Y-%m-%dT%H:%M:%SZ")


def _norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", re.split(r"[\s\[<>=!~;@(]", name.strip(), maxsplit=1)[0]).lower()


def pyproject_requirements(ctx, extras: list[str]) -> list[str]:
    """build-system.requires + project.dependencies + the named optional-dependency groups, read from the
    pyproject.toml of the commit being built. Self-references such as "pint[test]" are expanded."""
    text = ctx.show("pyproject.toml")
    if text is None:
        return []
    data = tomllib.loads(text)
    project = data.get("project", {})
    own = _norm(project.get("name", ctx.recipe.PACKAGE))
    optional = project.get("optional-dependencies", {})
    out = list(data.get("build-system", {}).get("requires", [])) + list(project.get("dependencies", []))
    todo, seen = list(extras), set()
    while todo:
        group = todo.pop()
        if group in seen:
            continue
        seen.add(group)
        for req in optional.get(group, []):
            if _norm(req) == own:
                m = re.search(r"\[([^\]]*)\]", req)
                todo += [g.strip() for g in m.group(1).split(",")] if m else []
            else:
                out.append(req)
    return out


def requirements(ctx) -> list[str]:
    """Everything the shared environment must hold: build backend, runtime and test dependencies, pytest.
    Never the codebase itself: each working copy installs its own source on top."""
    reqs = pyproject_requirements(ctx, ctx.recipe.EXTRAS) + list(ctx.recipe.EXTRA_REQUIREMENTS)
    drop = {_norm(d) for d in ctx.recipe.DROP_REQUIREMENTS} | {_norm(ctx.recipe.PACKAGE)}
    return sorted({r.strip() for r in reqs if _norm(r) not in drop})


def pretend_version(ctx) -> str:
    """Version given to setuptools_scm / hatch-vcs, because the export has no .git folder."""
    tag = ctx.git("describe", "--tags", "--abbrev=0", ctx.rev, check=False).strip()
    m = re.search(r"\d+(\.\d+)+", tag)
    return (m.group(0) if m else "0.0") + ".post1"


def install(ctx) -> None:
    """Make the export at ctx.tree importable from ctx.tree/.venv. Runs inside the sandbox: no network, as the
    unprivileged owner of the tree. Default: an editable install with the build backend from the shared
    environment. Raise (or let ctx.run raise) if it fails."""
    ctx.run([ctx.uv, "pip", "install", "--python", ctx.tree / ".venv/bin/python", "--offline", "--no-deps",
             "--no-build-isolation", "-e", ctx.tree],
            env={"SETUPTOOLS_SCM_PRETEND_VERSION": ctx.recipe.pretend_version(ctx)})


def pytest_args(ctx) -> list[str]:
    return list(ctx.recipe.PYTEST_ARGS)


def is_test(path: str) -> bool:
    """True for a path that belongs to the test suite. Changed paths for which this is true are the held-back
    part of a fix; everything else that is a .py file is the fix itself."""
    return bool(TEST_PATH.search(path))


def test_targets(ctx, changed_tests: list[str]) -> list[str]:
    """Which of the fix's changed test files are handed to pytest (helpers and data files are not)."""
    return [p for p in changed_tests if TEST_MODULE.search(p)]
