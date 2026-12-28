"""BsmDisp.theta against a fourth-order finite difference of BsmDisp.price, over a grid of inputs.

Run in an environment with pyfeng installed; put a patched copy first on PYTHONPATH to test the patch.
Output, before and after the patch, is in other_inputs.txt.
"""

import itertools
import warnings

import numpy as np
import pyfeng as pf

warnings.simplefilter("ignore")

err = {False: [], True: []}
for b, a, r, q, fwd, c, t, k, v in itertools.product(
    [0.1, 0.25, 0.5, 1, 1.3], [0, 50, 100, 200], [0, 0.05, -0.02], [0, 0.1, 0.01],
    [False, True], [1, -1], [0.1, 1, 5], [60, 90, 100, 140], [0.1, 0.4],
):
    m = pf.BsmDisp(sigma=v, beta=b, pivot=a, intr=r, divr=q, is_fwd=fwd)
    p, h = (lambda u: m.price(k, 100, u, c)), 1e-4 * t
    num = (8 * (p(t - h) - p(t + h)) - (p(t - 2 * h) - p(t + 2 * h))) / (12 * h)
    assert np.isfinite(num)
    err[fwd].append(abs(m.theta(k, 100, t, c) - num))

for fwd, e in err.items():
    e = np.array(e)
    good = int(np.sum(e < 1e-6))  # a nan counts as wrong
    print(f"is_fwd={fwd}: {e.size} cases, theta right to 1e-6 in {good}, not in {e.size - good}")
    print(f"  largest error {np.nanmax(e):.1e}, nan in {int(np.isnan(e).sum())}")
