"""Which tail is right? Fit many samples whose true model is known and count p-values under 0.05.

A correct 5% test rejects a true model about 5% of the time and a badly wrong one nearly always.
Both tails are computed here from the same J statistic, so this does not depend on whether Lmo is patched.
The last lines show AIC for a very bad fit and do need the patched Lmo. Takes a few minutes; output in calibration.txt.
"""

import warnings

import numpy as np
from scipy.stats import chi2, kstest, norm

import lmo  # noqa: F401  (adds l_fit to scipy's distributions)

rng = np.random.default_rng(1)


def stats(draw, n):
    return np.array([
        norm.l_fit(draw(), n_extra=2, full_output=True, random_state=i + 1).statistic for i in range(n)
    ])


for name, draw, n in (
    ("true model (normal data, normal fit)", lambda: rng.normal(3, 2, 300), 400),
    ("wrong model (exponential data, normal fit)", lambda: rng.exponential(size=300), 20),
):
    j = stats(draw, n)
    upper, lower = chi2.sf(j, 2), chi2.cdf(j, 2)
    print(f"{name}, {n} fits of 300 values")
    print(f"  p < 0.05 with the upper tail (patch): {(upper < 0.05).sum()} of {n}")
    print(f"  p < 0.05 with the lower tail (now):   {(lower < 0.05).sum()} of {n}")
    if n > 100:
        print(f"  upper-tail p-values against uniform, Kolmogorov-Smirnov p = {kstest(upper, 'uniform').pvalue:.2f}")

with warnings.catch_warnings(record=True) as caught:
    warnings.simplefilter("always")
    r = norm.l_fit(rng.exponential(size=5000), n_extra=2, full_output=True, random_state=1)
    print(f"5000 exponential values, normal fit: J = {r.statistic:.0f}, p-value {r.j_test.pvalue}, AIC {r.AIC}")
    print("  warnings:", sorted({f"{w.category.__name__}: {w.message}" for w in caught}))
