"""Recipe for lmfit/lmfit-py (pure Python, setuptools + setuptools_scm, tests in tests/).

Held-back codebase: environments and reference runs only until the analysis plan is frozen.
Its addopts are only coverage options (--cov=lmfit --cov-report html), so the default (clear them) is right.
"""
import re

from . import _base

REPO = "lmfit/lmfit-py"
PACKAGE = "lmfit"
PYTHON = "3.12"          # requires-python moves from >=3.9 to >=3.11 inside the window; CI runs 3.12 throughout
EXTRAS = ["test"]
# lmfit's CI installs every optional group ("all"). These are the packages of its "doc" group that the tests
# import, plus IPython (which "doc" brings in through ipykernel); the Sphinx tools of that group are left out.
EXTRA_REQUIREMENTS = ["pytest", "emcee>=3.0.0", "numdifftools", "matplotlib", "pandas", "sympy", "ipython", "corner"]
ENV_STEP_DAYS = 30       # 12 candidates in clusters days apart: neighbours share one environment


def requirements(ctx) -> list[str]:
    """The default list without lines meant for Python 3.15 only (dill from its git main branch)."""
    return [r for r in _base.requirements(ctx) if not re.search(r"python_version\s*>=\s*['\"]3\.15", r)]
