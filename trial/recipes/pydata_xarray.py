"""Recipe for pydata/xarray (pure Python, setuptools + setuptools_scm, tests inside the package at xarray/tests/
and hypothesis tests at properties/).

No compiler, no build step and no data download: the test data files (xarray/tests/data/) are in the export,
and every test that wants the network carries xarray's own `network` marker, which the codebase's root
conftest.py skips unless --run-network-tests is given.
"""
import re

from . import _base

REPO = "pydata/xarray"
PACKAGE = "xarray"
PYTHON = "3.12"                      # requires-python is >=3.10, then >=3.11 (2025-07), then >=3.12 (2026-10)

# xarray's own tests skip themselves when an optional dependency is missing, and a skipped test can never be
# fail-to-pass. "complete" is the codebase's own group (accel + etc + io + parallel + viz): scipy, bottleneck,
# numbagg, numba, flox, opt_einsum, sparse, netCDF4, h5netcdf, zarr, fsspec, cftime, pooch, dask[complete],
# cartopy, matplotlib, nc-time-axis, seaborn (pydap too, from 2025-07 on). Reading it from each commit's own
# pyproject.toml keeps that commit's lower bounds and exclusions.
EXTRAS = ["complete"]
# The rest is what the codebase's CI environment (ci/requirements/environment.yml, later pixi.toml) adds for
# the test run, minus what is left out on purpose (see README of this recipe at the bottom of the file).
EXTRA_REQUIREMENTS = [
    "pytest", "pytest-timeout", "pytest-asyncio", "pytest-env", "hypothesis", "pytz",
    "pint", "array-api-strict", "numexpr", "pyarrow", "h5py", "lxml", "toolz", "distributed",
]
ENV_STEP_DAYS = 30                   # 272 candidates over 24 months with a heavy stack: one environment per
                                     # 30-day window instead of one per commit

# xarray's own addopts are "--strict-config --strict-markers", plus two pytest-mypy-plugins options between
# 2025-02 and 2026 that stop pytest when that plugin is absent. The default (clear addopts) is kept. The
# codebase's filterwarnings ("error:::xarray.*") live in the ini section, not in addopts, and stay in force.
# CI runs with "--timeout 180" on faster machines with 4 workers; 600 s per test here keeps a hung test (a dask
# cluster, a file lock) from eating the whole reference run without failing slow tests on a loaded machine.
PYTEST_ARGS = ["-o", "addopts=", "--timeout=600"]
TEST_TIMEOUT = 3600                  # test_backends.py and test_dataset.py are the two largest targets


def exclude_newer(ctx) -> str:
    """The start of the 30-day window, except where a commit requires a package that came out later in its window:
    from late September 2025 xarray requires numba>=0.62, whose final release is later than 2025-09-09. Those commits
    use the date of the earliest fix among them, so still no package is newer than any of the fixes."""
    when = _base.exclude_newer(ctx)
    if when == "2025-09-09T00:00:00Z" and "numba>=0.62" in (ctx.show("pyproject.toml") or "").replace(" ", ""):
        return "2025-09-28T19:08:48Z"
    return when


_TEST_PATH = re.compile(r"^(xarray/tests/|properties/)|(^|/)conftest\.py$")


def is_test(path: str) -> bool:
    """xarray/testing/ is public library code (xarray.testing.assert_*, hypothesis strategies), not the test
    suite, so the default rule (any folder named testing/) is wrong here. The suite is xarray/tests/, the
    hypothesis suite properties/, and the conftest.py files."""
    return bool(_TEST_PATH.search(path))


_TEST_MODULE = re.compile(r"(^|/)(test_[^/]*|[^/]*_test)\.py$")


def test_targets(ctx, changed: list[str]) -> list[str]:
    """The changed test files, as by default. A fix that changed only a shared base file (xarray/tests/backends/
    base.py holds test classes that pytest runs through the backend test files) has none, so then: the test files
    beside it that import one of its ...Base classes, as they are at the fix commit."""
    direct = [p for p in changed if _TEST_MODULE.search(p)]
    if direct:
        return direct
    out, rev = set(), ctx.task["fix_sha"]
    for path in changed:
        if not path.endswith("/base.py"):
            continue
        folder = path.rsplit("/", 1)[0]
        imports = re.compile(rf"^from {re.escape(path[:-3].replace('/', '.'))} import (\([^)]*\)|[^\n]*)", re.M)
        for name in ctx.git("ls-tree", "--name-only", rev, folder + "/").split():
            if _TEST_MODULE.search(name) and any(re.search(r"\w+Base\b", m) for m in imports.findall(ctx.show(name, rev) or "")):
                out.add(name)
    return sorted(out)


# Left out on purpose; the tests that need them are recorded as skipped (see skip_reasons_at_fix):
#   scitools-iris  pins numpy/dask upper bounds that would hold the whole environment back
#   rasterio, jax, cupy, polars, aiobotocore/boto3, pydap-server, dask-array
#                  each used by a handful of tests; GPU, S3 or large wheels
#   mypy, pytest-mypy-plugins   the `mypy` marker tests need --run-mypy and are skipped by default upstream too
