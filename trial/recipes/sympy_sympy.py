"""Recipe for sympy/sympy (pure Python; tests inside the package at sympy/**/tests/).

What shapes it:

1. The install is one .pth line. sympy is pure Python with one runtime dependency (mpmath), so nothing has to be
   built. Its build backend changed inside the 24 months (setup.py until 2026-11-03, then setuptools with
   setuptools-scm>=10); going through it would split environments for no gain in what the tests see.
2. The version file. From 2026-11-03 on (commit 1cb89981) sympy/release.py asks git for the version and `import
   sympy` raises ImportError in a tree that has no .git, which every tree of this rig is. It first tries
   sympy/_version.py, "for compatibility with older installations", so install() writes that file when, and only
   when, release.py reads it. The version holds "dev", as in a checkout: sympy turns its own deprecation
   warnings on for a dev version.
3. Python "ground types". sympy switches its integer and rational types to python-flint or gmpy2 when either is
   importable, and then skips or never enters its own pure Python algorithms. CI's main test job has neither, and
   nor does `pip install sympy`, so both stay out of the environment and SYMPY_GROUND_TYPES says so. Cost: the
   flint-only test variants do not run (about ten candidates touch files that have some).
4. Optional packages: those of CI's optional-dependencies job that a changed test file of some candidate uses.
   Left out: jax, tensorflow, torch, pymc, numba, llvmlite, symengine, autowrap, libclang, cupy, aesara. No candidate
   changes a test that needs one, and together they are several GB. Tests that need them skip.
5. Slow tests. sympy's own addopts deselect the marks `slow` and `tooslow`; CI runs the slow ones in a job of
   their own. A deselected test cannot be fail-to-pass, but running every slow test of every changed file would
   cost minutes per run for nothing. So slow tests are deselected, except for a fix that adds or changes a slow
   test (15 candidates): there the slow tests of its changed files run. `tooslow` stays out always, as in CI.
6. Hypothesis: the built-in "ci" profile (examples derived from the test itself, no per-example deadline), so that two
   runs of a tree draw the same examples and a busy machine does not turn a pass into a DeadlineExceeded.
7. Six environments, the dates below. The requirement list is the same for every commit, so the date alone decides.
   2026-02-24 is a boundary because mpmath 1.4.0 came out the day before and sympy adapted to it that week.
8. pyglet draws off screen (PYGLET_HEADLESS), because the sandbox has no X display and pyglet's window tests otherwise
   stop at import. Needs the system packages libegl1 libegl-mesa0 libglu1-mesa libgl1-mesa-dri (software rendering).
   One candidate (e54e0df288) changes such a test; nothing else reads the variable.
"""
from __future__ import annotations

import ast
import datetime

from . import _base

REPO = "sympy/sympy"
PACKAGE = "sympy"
PYTHON = "3.12"                 # in sympy's CI matrix for the whole period (3.8-3.13 early, 3.10-3.15 late)
TEST_TIMEOUT = 1800

REQUIREMENTS = [
    "mpmath>=1.1.0",            # the constraint in setup.py / pyproject.toml ("<1.5" from 2026-11-15 changes nothing)
    "pytest", "hypothesis",
    "numpy", "scipy", "matplotlib", "numexpr", "lxml", "lark", "antlr4-python3-runtime==4.11.*",
    "z3-solver", "python-sat", "pycosat", "cython", "ipython", "cloudpickle", "wurlitzer", "uncertainties", "pyglet",
]

ENV = {"SYMPY_GROUND_TYPES": "python", "PYGLET_HEADLESS": "1"}

# Dependencies are resolved as of the last of these dates (00:00 UTC) that is not after the fix commit.
ENV_DATES = ["2024-12-28", "2025-06-01", "2025-11-15", "2026-02-24", "2026-07-15", "2026-11-01"]


def requirements(ctx) -> list[str]:
    return sorted(REQUIREMENTS)


def exclude_newer(ctx) -> str:
    """The last of ENV_DATES that is not after the fix commit; for an older fix, the fix commit's own time."""
    fix = datetime.datetime.fromisoformat(ctx.task["date"]).astimezone(datetime.timezone.utc)
    dates = [d for d in ENV_DATES if d <= fix.strftime("%Y-%m-%d")]
    return f"{dates[-1]}T00:00:00Z" if dates else _base.exclude_newer(ctx)


def pretend_version(ctx) -> str:
    """The next minor release after the last sympy-X.Y.Z tag, as setuptools-scm would name a development version."""
    tag = ctx.git("describe", "--tags", "--abbrev=0", "--match", "sympy-*", ctx.rev, check=False).strip()
    parts = tag.removeprefix("sympy-").split(".")
    minor = int(parts[1]) + 1 if len(parts) > 1 and parts[1].isdigit() else 0
    return f"{parts[0] or 0}.{minor}.0.dev0"


INSTALL = """
import pathlib, sys, sysconfig
tree, version = pathlib.Path(sys.argv[1]), sys.argv[2]
(pathlib.Path(sysconfig.get_paths()["purelib"]) / "_sympy_tree.pth").write_text(f"{tree}\\n")
if version:
    (tree / "sympy" / "_version.py").write_text(
        f"from __future__ import annotations\\n\\n__version__ = {version!r}\\n__commit_id__ = None\\n")
"""


def install(ctx) -> None:
    """Put the tree on its venv's path, and give release.py the version file it wants where there is no .git."""
    release = ctx.show("sympy/release.py") or ""
    version = ctx.recipe.pretend_version(ctx) if "sympy._version" in release else ""
    python = ctx.tree / ".venv/bin/python"
    ctx.run([python, "-I", "-c", INSTALL, ctx.tree, version])
    ctx.run([python, "-c", "import sympy; print(sympy.__version__, sympy.__file__)"])


def _tests(source: str | None) -> dict[str, tuple[bool, str]]:
    """{test function name: (is marked slow, its code)} for one test module."""
    out = {}
    for node in ast.walk(ast.parse(source or "")):
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
            slow = any("slow" == getattr(d, "id", getattr(d, "attr", "")) for d in node.decorator_list)
            out[node.name] = (slow, ast.dump(node))
    return out


def changes_slow_test(ctx) -> bool:
    """True if the fix adds or changes a test marked slow."""
    for path in ctx.task.get("test_targets", []):
        before = _tests(ctx.show(path, ctx.task["parent_sha"]))
        after = _tests(ctx.show(path, ctx.task["fix_sha"]))
        if any(slow and before.get(name) != (slow, code) for name, (slow, code) in after.items()):
            return True
    return False


def pytest_args(ctx) -> list[str]:
    # --continue-on-collection-errors: if one of several changed test files imports a name only the fix adds, the
    # parent run must still run the others, or their tests would all count as fail-to-pass.
    return ["-o", "addopts=", "-m", "not tooslow" if ctx.recipe.changes_slow_test(ctx) else "not slow and not tooslow",
            "--continue-on-collection-errors", "--hypothesis-profile=ci"]
