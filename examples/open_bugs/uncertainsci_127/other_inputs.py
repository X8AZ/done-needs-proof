"""Extra inputs behind NOTE.md. Run with UncertainSCI installed, once without and once with patch.diff.

Timings go to stderr.
"""

import sys
import time

import numpy as np

import UncertainSCI.distributions as D
import UncertainSCI.pce as P
from UncertainSCI.utils.linalg import lstsq_loocv_error as f


def brute(A, b, w):
    s = 0.0
    for m in range(len(A)):
        k = np.arange(len(A)) != m
        s = s + w[m] * (b[m] - A[m] @ np.linalg.lstsq(A[k], b[k], rcond=None)[0]) ** 2
    return np.sqrt(s / len(A))


g = np.random.default_rng(0)


def show(n, A, b, w):
    try:
        r = f(A, b, w)
        print(n, "ok" if np.allclose(r, brute(A, b, w), rtol=1e-8) else ("DIFF", r, brute(A, b, w)))
    except Exception as e:
        print(n, type(e).__name__, e)


for M, N in ((1, 4), (2, 4), (3, 35), (19, 20), (20, 20), (21, 20), (22, 20), (40, 20)):
    for sh in ((M,), (M, 1), (M, 3)):
        show(f"{M}x{N} b{sh}", g.normal(size=(M, N)), g.normal(size=sh), g.random(M) + 0.1)
A = g.normal(size=(5, 9))
A[4] = A[0]
show("repeated sample 5x9", A, g.normal(size=(5, 2)), np.ones(5))
A = g.normal(size=(12, 9))
A[:, 8] = A[:, 0]
show("overdetermined rank deficient 12x9", A, g.normal(size=(12, 2)), np.ones(12))
A = g.normal(size=(310, 300))
b = g.normal(size=(310, 5))
w = np.ones(310)
t = time.time()
f(A, b, w)
print("310x300 seconds %.2f" % (time.time() - t), file=sys.stderr)
t = time.time()
for m in range(20):
    np.linalg.lstsq(A[1:], b[1:], rcond=None)
print("lstsq x310 est %.2f" % ((time.time() - t) * 15.5), file=sys.stderr)

# A PCE of order 4 in 3 parameters (35 basis functions) built from 10 samples, then used.
np.random.seed(0)
d = D.BetaDistribution(alpha=1.0, beta=1.0, domain=np.array([[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]]))


def model(p):
    return np.array([np.sum(p), np.prod(p)])


for name in (
    "mean",
    "stdev",
    "total_sensitivity",
    "global_sensitivity",
    "quantile",
    "adapt_robustness",
    "adapt_expressivity",
    "rebuild",
):
    p = P.PolynomialChaosExpansion(distribution=d, order=4)
    x = np.random.rand(10, 3)
    p.set_samples(x)
    y = np.array([model(q) for q in x])
    try:
        p.build(model_output=y)
        p.model = model
        r = {"quantile": lambda: p.quantile([0.5]), "rebuild": lambda: 0}.get(name, getattr(p, name, None))()
        print(name, "ok", str(np.shape(r[0] if isinstance(r, tuple) else r)))
    except Exception as e:
        print(name, type(e).__name__, e)
