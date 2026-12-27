"""Recipe for mwaskom/seaborn (pure Python, flit_core, tests in tests/ outside the package).

No compiler, no build step and no data files: the editable install is one .pth line written by flit_core, and
the only tests that want data (load_dataset in tests/test_utils.py) skip themselves when the network is away.
"""
import tomllib

from . import _base

REPO = "mwaskom/seaborn"
PACKAGE = "seaborn"
# requires-python is >=3.8 at the start of the 24 months and >=3.10 at the end; the project's own CI runs
# 3.12 over the whole window, and every dependency has a 3.12 wheel as of every candidate's date.
PYTHON = "3.12"
# "stats" = scipy + statsmodels (the project's CI "full" install). Without them about 150 tests in
# test_distributions / test_regression / test_categorical / test_matrix are skipped, and a skipped test can
# never be fail-to-pass.
EXTRAS = ["stats"]
# One environment per calendar day (UTC) rather than per commit: seaborn fixes land in same-day batches.
# Not longer than a day, because late commits pin pytest to an exact, recent release (see requirements) and a
# resolution dated weeks before the commit would not find it.
ENV_STEP_DAYS = 1
# seaborn's pytest configuration is only `filterwarnings` (no addopts, nothing registered in conftest beyond
# fixtures), so clearing addopts is a no-op. Coverage and xdist are options of its Makefile, not of pytest's
# configuration; they are simply not passed.
# --continue-on-collection-errors: when a fix's tests import a helper the fix adds, that test file cannot be
# imported on the parent, and pytest would then stop without running the other changed test files, turning
# every test in them into a false fail-to-pass (seen on 5023f2ee88: 784 "fail-to-pass", 0 pass-to-pass).
PYTEST_ARGS = ["-o", "addopts=", "--continue-on-collection-errors"]
# The project's CI sets MPLBACKEND=Agg. Without it matplotlib picks a backend by probing for a display.
ENV = {"MPLBACKEND": "Agg"}
TEST_TIMEOUT = 900                   # the slowest whole test file takes about a minute


def requirements(ctx) -> list[str]:
    """build backend (flit_core) + numpy/pandas/matplotlib + the stats extra + pytest.

    pytest comes from the commit's own `[dependency-groups] test` table when it has one (late commits: an
    exact pin such as pytest==9.1.1). Early commits keep pytest unpinned inside a "dev" extra together with
    flake8, mypy and pandas-stubs, which no test needs, so there it is plain "pytest" as of the date.
    pytest-cov and pytest-xdist are left out everywhere: the rig passes neither --cov nor -n."""
    reqs = _base.pyproject_requirements(ctx, EXTRAS)
    text = ctx.show("pyproject.toml")
    group = tomllib.loads(text).get("dependency-groups", {}).get("test", []) if text else []
    pytest_pin = [r for r in group if isinstance(r, str) and _base._norm(r) == "pytest"]
    reqs += pytest_pin or ["pytest"]
    return sorted({r.strip() for r in reqs if _base._norm(r) != PACKAGE})
