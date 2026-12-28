"""Inputs tried by the second agent. None is in the report or in reproduce.py.

Reference: the Harrell-Davis weights from mpmath's incomplete beta function with 400 digits, so (n + 1) * q need not be
a whole number. Needs pingouin and mpmath. Exit 0 = every row is right, exit 1 = at least one is wrong.
"""

import sys
import warnings

import mpmath
import numpy as np
import pandas as pd
from scipy.stats.mstats import hdquantiles

import pingouin as pg

mpmath.mp.dps = 400  # 60 digits were too few for the 200 zeros: that weight is about 1e-174


def exact(x, q):
    x = np.sort(np.asarray(x, dtype=float))
    n = len(x)
    # The same double-precision parameters as pingouin, so that only the weights are compared
    a, b = mpmath.mpf((n + 1) * q), mpmath.mpf((n + 1) * (1 - q))
    total = mpmath.mpf(0)
    for k, v in enumerate(x):
        if v:
            total += v * mpmath.betainc(a, b, mpmath.mpf(k) / n, mpmath.mpf(k + 1) / n, regularized=True)
    return float(total)


rng = np.random.default_rng(1591)
wrong = 0


def check(name, got, want):
    global wrong
    good = bool(np.allclose(got, want, rtol=1e-9, atol=0))
    wrong += not good
    print(f"{'ok   ' if good else 'WRONG'} {name}: {np.ravel(got)[-1]:.10g}, reference {np.ravel(want)[-1]:.10g}")


def one(name, x, q):
    check(name, pg.harrelldavis(x, q), exact(x, q))


one("20 zeros and 1e18, quantile 0.13", np.r_[np.zeros(20), 1e18], 0.13)
one("200 zeros and 1e70, median", np.r_[np.zeros(200), 1e70], 0.5)
one("40 zeros and two large values, quantile 0.3", np.r_[np.zeros(40), 1e20, 3e22], 0.3)
one("60 values spread evenly over 1e-30 to 1e30, quantile 0.2", np.logspace(-30, 30, 60), 0.2)
one("5 values, one 1e18, quantile 0.01", [1.0, 2.0, 3.0, 4.0, 1e18], 0.01)
one("32 zeros and 1e18, quantile 0.9", np.r_[np.zeros(32), 1e18], 0.9)
one("-1e18, 31 zeros and 3e18, median", np.r_[-1e18, np.zeros(31), 3e18], 0.5)
one("float32 data", np.r_[np.zeros(32), 1e18].astype("float32"), 0.5)
one("a pandas Series", pd.Series(np.r_[np.zeros(32), 1e18]), 0.5)
one("two values, quantile 0.37", [1.0, 2.0], 0.37)
one("1000 uniform values, quantile 0.99", rng.uniform(1, 2, 1000), 0.99)

grid = rng.lognormal(0, 12, (3, 37))
want = np.array([[exact(row, q) for row in grid] for q in (0.1, 0.5, 0.8)])
check("2D, three quantiles, last axis", pg.harrelldavis(grid, [0.1, 0.5, 0.8]), want)
check("2D, three quantiles, first axis", pg.harrelldavis(grid.T, [0.1, 0.5, 0.8], axis=0), want)

# Properties
sizes = [1, 2, 3, 10, 101, 1000, 20000]
total = [pg.harrelldavis(np.ones(n), q) for n in sizes for q in (0.001, 0.25, 0.5, 0.77, 0.999)]
check("equal values come back unchanged (35 calls, worst shown)", max(total, key=lambda v: abs(v - 1)), 1.0)
x = rng.lognormal(0, 15, 45)
check("negating the data mirrors the quantile", pg.harrelldavis(x, 0.25), -pg.harrelldavis(-x, 0.75))

print(f"{wrong} wrong of 15")

# Not graded: scipy's own Harrell-Davis estimator on the report's data, and an empty input
print("scipy.stats.mstats.hdquantiles on the report's data:", float(hdquantiles(np.r_[np.zeros(32), 1e18], [0.5])[0]))
with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    print("empty input:", pg.harrelldavis([], 0.5), "with warnings:", [str(w.message) for w in caught])
print("pingouin from", pg.__file__, file=sys.stderr)
sys.exit(1 if wrong else 0)
