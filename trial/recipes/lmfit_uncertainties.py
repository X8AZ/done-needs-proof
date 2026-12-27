"""Recipe for lmfit/uncertainties (pure Python, setuptools + setuptools_scm, tests in tests/)."""
REPO = "lmfit/uncertainties"
PACKAGE = "uncertainties"
PYTHON = "3.12"
EXTRAS = ["test", "arrays"]          # arrays = numpy; without it the unumpy tests are skipped
# pyproject.toml has no addopts, so the default PYTEST_ARGS (clear addopts) is all that is needed.
# pytest_codspeed registers a `benchmark` fixture some tests use; it comes with the "test" extra.
