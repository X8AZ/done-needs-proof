"""Recipe for hgrecco/pint (pure Python, hatchling + hatch-vcs, tests inside the package at pint/testsuite/)."""
REPO = "hgrecco/pint"
PACKAGE = "pint"
PYTHON = "3.12"                      # requires-python is >=3.11 early in the window and >=3.12 later
# Optional groups that exist at some point in the window; a group missing from a commit's pyproject is ignored.
# "pandas" (pint-pandas) is left out on purpose: it depends on pint and would pull a released pint into the
# shared environment.
EXTRAS = ["test", "test-mpl", "numpy", "uncertainties", "babel", "xarray", "dask", "scipy", "matplotlib"]
EXTRA_REQUIREMENTS = ["pytest", "pytest-subtests", "editables"]   # editables: hatchling needs it for an editable install
DROP_REQUIREMENTS = ["pint-pandas"]
ENV_STEP_DAYS = 30                   # 72 candidates over 17 months with a heavy stack: share one environment
                                     # per 30-day window instead of building one per commit
# pint's own addopts are "--import-mode=importlib" (needed: tests live inside the package); keep exactly that
# and nothing else. Benchmarks run once as ordinary tests instead of being timed.
PYTEST_ARGS = ["-o", "addopts=--import-mode=importlib", "--benchmark-disable"]

