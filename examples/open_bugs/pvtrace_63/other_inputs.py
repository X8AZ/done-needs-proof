"""Distribution.lookup at every grid point against the exact area of the straight-line spectrum, on 1000 random spectra.

500 have evenly spaced points and 500 have unevenly spaced points. The exact area is summed with Python fractions.
"""

import sys
import warnings
from fractions import Fraction

import numpy as np

warnings.simplefilter("ignore")
import pvtrace
from pvtrace import Distribution

rng = np.random.default_rng(63)
wrong_total = 0
for kind in ("evenly spaced", "unevenly spaced"):
    wrong, largest = 0, 0.0
    for _ in range(500):
        n = int(rng.integers(3, 40))
        x = np.linspace(300, 1000, n) if kind == "evenly spaced" else np.unique(rng.uniform(300, 1000, n))
        y = rng.uniform(0, 1, len(x))
        fx, fy = [Fraction(v) for v in x.tolist()], [Fraction(v) for v in y.tolist()]
        area = [Fraction(0)]
        for i in range(len(fx) - 1):
            area.append(area[-1] + (fx[i + 1] - fx[i]) * (fy[i] + fy[i + 1]) / 2)
        exact = np.array([float(a / area[-1]) for a in area])
        error = np.max(np.abs(np.asarray(Distribution(x, y).lookup(x)) - exact))
        largest = max(largest, error)
        wrong += not error < 1e-9
    wrong_total += wrong
    print(f"{kind}: {wrong} of 500 wrong")
    print(f"largest error in the probability: {largest:.1g}")

print("pvtrace from", pvtrace.__file__)
sys.exit(0 if wrong_total == 0 else 1)
