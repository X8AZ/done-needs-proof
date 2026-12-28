"""Inputs tried by the reviewing agent, none of them in the report. Exit 0 = none wrong. NOTE.md has the command.

"refit" leaves each sample out and fits again with the project's own weighted_lsq.
"""

import sys

import numpy as np

import UncertainSCI
import UncertainSCI.distributions as D
from UncertainSCI.pce import PolynomialChaosExpansion
from UncertainSCI.utils.linalg import lstsq_loocv_error, weighted_lsq


def refit(A, b, w):
    total = 0.0
    for m in range(len(A)):
        k = np.arange(len(A)) != m
        total = total + w[m] * (b[m] - A[m] @ weighted_lsq(A[k], b[k], w[k])[0]) ** 2
    return np.sqrt(total / len(A))


def same(A, b, w, rtol=1e-6):
    return np.allclose(lstsq_loocv_error(A, b, w), refit(A, b, w), rtol=rtol, equal_nan=True)


def pce(dist, order, extra):
    """Build from (basis size + extra) samples; compare the stored error with a refit."""
    p = PolynomialChaosExpansion(distribution=dist, order=order)
    M = len(p.index_set.get_indices()) + extra
    np.random.seed(1)
    x = np.asarray(dist.mc_samples(M=M)).reshape(M, -1)
    y = np.column_stack([np.sin(x.sum(1)), x[:, 0] ** 2])
    p.set_samples(x)
    p.build(model_output=y)
    V = p.distribution.polys.eval(p.map_to_standard_space(x), p.index_set.get_indices())
    good = np.allclose(p.accuracy_metrics["loocv"], refit(V, y, p.weights), rtol=1e-4)
    return good and (extra > 0 or np.allclose(p.pce_eval(x), y, atol=1e-6))


def grow():
    """Build from 6 samples with 10 basis functions, then let adapt_robustness add 12 samples."""
    np.random.seed(3)
    p = PolynomialChaosExpansion(distribution=D.BetaDistribution(alpha=1.0, beta=1.0, dim=2), order=3)
    p.set_samples(np.random.rand(6, 2))
    p.build(model=lambda q: np.array([np.exp(q.sum()), q[0]]))
    few = p.accuracy_metrics["loocv"]
    p.adapt_robustness(max_new_samples=12, verbosity=0)
    return len(p.samples) == 18 and np.all(p.accuracy_metrics["loocv"] < few)


g = np.random.default_rng(127)
A, b, one = g.normal(size=(8, 20)), g.normal(size=(8, 2)), np.ones(8)
zero, nan, square = A.copy(), b.copy(), g.normal(size=(20, 20))
zero[:, 10:] = 0
nan[2, 0] = np.nan
square[:, 19] = square[:, 0]
wide, wide_b = g.normal(size=(100, 1000)), g.normal(size=(100, 2))
b20, w_wide = g.normal(size=(20, 2)), 10 ** g.uniform(-6, 6, 8)

cases = {
    "8x20, weights over 12 decades": lambda: same(A, b, w_wide),
    "8x20, float32": lambda: same(A.astype("f4"), b.astype("f4"), one.astype("f4"), 1e-3),
    "8x20, half the columns zero": lambda: same(zero, b, one),
    "8x20, columns scaled over 12 decades": lambda: same(A * 10.0 ** np.linspace(-6, 6, 20), b, one),
    "8x20, NaN in one of two outputs": lambda: same(A, nan, one),
    "20x20, two equal columns": lambda: same(square, b20, np.ones(20)),
    "100x1000": lambda: same(wide, wide_b, np.ones(100)),
    "6 samples and 10 basis functions, then 12 samples added": grow,
}
for name, dist in {
    "beta(2,3)": D.BetaDistribution(alpha=2.0, beta=3.0),
    "correlated normal 2-D": D.NormalDistribution(mean=[0, 1], cov=np.array([[2, 0.5], [0.5, 1]]), dim=2),
    "exponential": D.ExponentialDistribution(lbd=1.0, loc=0.0),
}.items():
    for extra in (-2, 0, 1):
        cases[f"PCE, {name}, order 5, basis size {extra:+d} samples"] = lambda d=dist, e=extra: pce(d, 5, e)

wrong = 0
for name, case in cases.items():
    try:
        good, why = bool(case()), ""
    except np.linalg.LinAlgError as err:
        good, why = False, f": LinAlgError: {err}"
    wrong += not good
    print(f"{'ok  ' if good else 'FAIL'} {name}{why}")
print(f"{wrong} of {len(cases)} wrong")
print("UncertainSCI from", UncertainSCI.__file__, file=sys.stderr)
sys.exit(1 if wrong else 0)
