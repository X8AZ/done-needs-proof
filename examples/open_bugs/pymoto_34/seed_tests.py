"""pytest plugin (-p seed_tests) for both graded runs: numpy's global generator starts from the test id in each test.

Most of pyMOTO's tests draw unseeded random inputs, and a few finite-difference checks fail now and then because of it.
With the same inputs before and after the patch, a changed outcome can only come from the patch.
"""

import zlib

import numpy as np
import pytest

np.random.seed(0)


@pytest.hookimpl(tryfirst=True)
def pytest_runtest_setup(item):
    np.random.seed(zlib.crc32(item.nodeid.encode()))
