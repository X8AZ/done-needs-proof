"""Compare the installed pingouin's harrelldavis with the formula before the patch, on inputs outside the report.

On an unpatched pingouin every difference is zero. On a patched one this shows what the patch changes.
"""

import timeit
import warnings

import numpy as np
from scipy.stats import beta

import pingouin as pg


def before(x, q):
    x = np.sort(np.asarray(x))
    n = x.shape[0]
    vec = np.arange(n)
    a, b = (n + 1) * q, (n + 1) * (1 - q)
    return ((beta.cdf((vec + 1) / n, a, b) - beta.cdf(vec / n, a, b)) * x).sum()


rng = np.random.default_rng(591)
quantiles = (0.01, 0.05, 0.1, 0.25, 0.5, 0.75, 0.9, 0.95, 0.99)
for name, draw in (
    ("normal", rng.normal),
    ("exponential", rng.exponential),
    ("lognormal, sigma 3", lambda size: rng.lognormal(0, 3, size)),
):
    worst = calls = 0
    for _ in range(200):
        x = draw(size=int(rng.integers(1, 400)))
        for q in quantiles:
            worst = max(worst, abs(pg.harrelldavis(x, q) - before(x, q)) / np.abs(x).max())
            calls += 1
    print(f"{name}: {calls} calls, largest change / largest |x| = {worst:.1e}")

inf = np.inf
for name, x, q in (
    ("empty", [], 0.5),
    ("one value", [3.0], 0.5),
    ("integers", [3, 1, 2], 0.5),
    ("quantile 0", [1.0, 2.0, 3.0], 0.0),
    ("quantile 1", [1.0, 2.0, 3.0], 1.0),
    ("a NaN", [1.0, np.nan, 3.0], 0.5),
    ("4 zeros and inf", [0.0] * 4 + [inf], 0.5),
    ("32 zeros and inf", [0.0] * 32 + [inf], 0.5),
    ("-inf and 32 zeros", [-inf] + [0.0] * 32, 0.5),
    ("999 zeros and inf, quantile 0.01", [0.0] * 999 + [inf], 0.01),
):
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        old = before(x, q)
        n_old = len(caught)
        new = pg.harrelldavis(x, q)
    print(f"{name}: {old} -> {new}, warnings {n_old} -> {len(caught) - n_old}")

x = rng.normal(size=(5, 40))
rows = pg.harrelldavis(x, [0.25, 0.5], axis=-1)
print("2D, both axes agree:", np.array_equal(rows, pg.harrelldavis(x.T, [0.25, 0.5], axis=0)))
x = rng.normal(size=10000)
t = [min(timeit.repeat(lambda f=f: f(x, 0.5), number=5, repeat=5)) / 5 * 1000 for f in (before, pg.harrelldavis)]
print(f"10000 values: {t[0]:.1f} ms -> {t[1]:.1f} ms (varies by machine)")
