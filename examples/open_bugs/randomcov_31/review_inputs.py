"""randomcov #31: more inputs, chosen by the reviewer. Run it with: check_patch.py review_inputs.py

Exit 0 if every case is right, 1 if not.
"""

import os
import sys
import warnings
import zlib

import numpy as np

import randomcov
from randomcov import random_covariance_matrix
from randomcov.corrgens.kernelcorr import kernel_corr

warnings.simplefilter("ignore")
wrong = 0


def check(name, C, want):
    global wrong
    ok = np.array_equal(C, want)
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {np.isnan(C).sum()} NaN")


def identity(name, n, **kwargs):
    check(name, kernel_corr(n, **{"length_scale": 1e-309, "nu": "matern", "rng": 2, **kwargs}), np.eye(n))


identity("n=1", 1)
identity("n=2, d=1", 2, d=1)
identity("d=50", 30, d=50)
# At these scales only some of the 400 points are far enough apart to overflow.
identity("some pairs overflow, length_scale 3e-309", 400, d=1, length_scale=3e-309)
identity("some pairs overflow, length_scale 5.6e-309", 400, d=1, length_scale=5.6e-309)
identity("nu='matern32', the name in docs/index.html", 5, nu="matern32")
identity("length_scale as a 0-d array", 5, length_scale=np.array(1e-309))
identity("length_scale as the smallest float32", 5, length_scale=np.float32(1e-45))
check("points that coincide (d=0) stay fully correlated",
      kernel_corr(4, d=0, length_scale=1e-309, nu="matern", rng=2), np.ones((4, 4)))
C = random_covariance_matrix(n=6, corr_method="kernel", corr_kwargs={"length_scale": 1e-309, "nu": "matern"}, rng=2)
check("random_covariance_matrix is diagonal", C, np.diag(np.diag(C)))

# Compared bit for bit between the two runs by check_patch.py.
rng = np.random.default_rng(99)
crc = 0
for i in range(3000):
    n, d = int(rng.integers(2, 40)), int(rng.integers(1, 6))
    scale = 10 ** (rng.uniform(-307.5, 8) if i % 2 else rng.uniform(-5, 0))
    C = kernel_corr(n, d, scale, "matern", i)
    assert np.isfinite(C).all()
    crc = zlib.crc32(C.tobytes(), crc)
print(f"checksum {crc:08x} 3000 random n, d and length scales from 1e-307.5 to 1e8")

# Outside what the report asks for: issue 8 covers these.
crc = 0
for scale in (np.inf, np.nan, -0.5, -1e-309):
    crc = zlib.crc32(kernel_corr(5, length_scale=scale, nu="matern", rng=2).tobytes(), crc)
print(f"checksum {crc:08x} length scales inf, nan, -0.5 and -1e-309 (issue 8)")

print("randomcov from", os.path.dirname(randomcov.__file__))
sys.exit(1 if wrong else 0)
