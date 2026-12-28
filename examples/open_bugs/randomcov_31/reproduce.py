"""randomcov #31: does the Matern kernel_corr give a finite matrix for every finite positive length scale?

Exit 0 if every case is right, 1 if not. Needs randomcov; check_patch.py runs it with and without patch.diff.
"""

import os
import sys
import warnings
import zlib

import numpy as np

import randomcov
from randomcov import random_correlation_matrix
from randomcov.corrgens.kernelcorr import kernel_corr

wrong = 0


def run(f, *args, **kwargs):
    """The matrix and the kinds of numpy warning it gave."""
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        C = f(*args, **kwargs)
    return C, sorted({str(w.message).split(" encountered")[0] for w in caught})


def check(name, C, seen):
    global wrong
    ok = np.array_equal(C, np.eye(len(C)))
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {np.isnan(C).sum()} NaN, "
          f"{'identity' if ok else 'not the identity'}, warnings: {', '.join(seen) or 'none'}")


# The report's example, through the public entry point; rbf is its control.
for nu in ("matern", "rbf"):
    check(f"report, {nu}, length_scale 1e-309", *run(
        random_correlation_matrix, n=5, corr_method="kernel",
        corr_kwargs={"d": 2, "length_scale": 1e-309, "nu": nu}, rng=7))

# Around the limit, down to the smallest positive float. All points are far apart next to these scales.
for scale in (1e-100, 1e-307, 1e-308, 1e-310, 5e-324):
    check(f"matern, length_scale {scale}", *run(kernel_corr, 5, length_scale=scale, nu="matern", rng=7))
check("matern, length_scale 1e-309, n=200, d=3", *run(kernel_corr, 200, d=3, length_scale=1e-309, nu="matern", rng=1))

# Matrices that were right already: compared bit for bit between the two runs by check_patch.py.
# 1e-4 to 1e-2 covers the range where the kernel runs down to 0.0 and where the cap at 1000 starts to act.
for name, scales in {
    "matern, drawn length scale": [None],
    "matern, length scales 1e-4 to 1e-2": np.geomspace(1e-4, 1e-2, 41),
    "matern, length scales 1e-2 to 1e300": np.geomspace(1e-2, 1e300, 41),
}.items():
    crc = 0
    for scale in scales:
        for seed in range(5):
            C, _ = run(kernel_corr, 60, length_scale=scale, nu="matern", rng=seed)
            assert np.isfinite(C).all()
            crc = zlib.crc32(C.tobytes(), crc)
    print(f"checksum {crc:08x} {name}")
print(f"checksum {zlib.crc32(kernel_corr(60, rng=0).tobytes()):08x} rbf")

print("randomcov from", os.path.dirname(randomcov.__file__))
sys.exit(1 if wrong else 0)
