"""pingouin issue 591: harrelldavis loses the weight of the largest values when the beta CDF rounds to one.

Run with any Python that has pingouin. Exit 0 = the bug is gone, exit 1 = the bug is there.
The expected values use exact fractions: for whole numbers a and b, the beta CDF is a sum of binomial probabilities.
"""

import sys
from fractions import Fraction
from math import comb

import numpy as np

import pingouin as pg


def exact(x, q):
    """Harrell-Davis estimate without rounding. Needs (n + 1) * q to be a whole number."""
    n = len(x)
    a = (n + 1) * Fraction(q)
    assert a.denominator == 1
    cdf = [
        sum(comb(n, j) * Fraction(k, n) ** j * Fraction(n - k, n) ** (n - j) for j in range(int(a), n + 1))
        for k in range(n + 1)
    ]
    return float(sum((hi - lo) * Fraction(float(v)) for lo, hi, v in zip(cdf, cdf[1:], sorted(x))))


report = np.r_[np.zeros(32), 1e18]
ok = True
for name, x, q in (
    ("the report", report, 0.5),
    ("the report, x negated", -report, 0.5),
    ("32 ones and 1e15", np.r_[np.ones(32), 1e15], 0.5),
    ("32 ones and 1e12", np.r_[np.ones(32), 1e12], 0.5),
    ("14 ones and 1e12, quantile 0.25", np.r_[np.ones(14), 1e12], 0.25),
    ("the numbers 1 to 99", np.arange(1.0, 100), 0.25),
    ("99 normal values", np.random.default_rng(0).normal(size=99), 0.5),
):
    want = exact(x, q)
    got = float(pg.harrelldavis(x, quantile=q))
    good = bool(np.isclose(got, want, rtol=1e-9, atol=0))
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {got:.8f}, exact {want:.8f}")

print("pingouin from", pg.__file__, file=sys.stderr)
sys.exit(0 if ok else 1)
