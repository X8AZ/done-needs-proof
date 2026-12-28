"""More inputs for precise #92, chosen by the reviewer. Run by check_patch.py with and without patch.diff.

The sample size is not taken from the patch: each case tracks sum(w) and sum(w ** 2) one observation at a time, the way
the issue suggests, and compares the output with batch OAS at that size. Exit 0 if every case is right, 1 if not.
"""

import json
import os
import sys
import zlib

import numpy as np

import precise
from precise import EwaNonlinearShrinkageCovariance, OASCovariance, SchurConditionalCovariance

wrong = 0


def check(name, ok, text=""):
    global wrong
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}{': ' + text if text else ''}")


def tracked_ess(r, n, n_burn):
    sum_w2 = 0.0
    for k in range(1, n + 1):
        a = 1 / k if k <= n_burn else r  # weight of the newest observation; the older ones keep 1 - a
        sum_w2 = (1 - a) ** 2 * sum_w2 + a**2
    return 1 / sum_w2


def right(est, r):
    s = est.get_state()
    S, p, n = np.asarray(s["cov"], dtype=float), s["n_dim"], tracked_ess(r, s["n_samples"], s["n_burn"])
    tr, tr2 = np.trace(S), np.sum(S * S)
    den = (n + 1 - 2 / p) * (tr2 - tr**2 / p)
    rho = 1.0 if den <= 0 else min(max(((1 - 2 / p) * tr2 + tr**2) / den, 0.0), 1.0)
    C = est.covariance_
    return bool(np.isfinite(C).all() and np.allclose(C, (1 - rho) * S + rho * tr / p * np.eye(p), rtol=1e-9, atol=0))


rng = np.random.default_rng(92)
common = rng.standard_normal((1000, 1))
data = 0.8 * common + rng.standard_normal((1000, 30)) * np.linspace(0.5, 3, 30)

est, bad = OASCovariance(r=0.03), 0
for x in data[:120]:
    bad += not right(est.partial_fit(x), 0.03)
check("read after every one of 120 single observations, r=0.03, 30 correlated variables", not bad, f"{bad} wrong")

check("diff=True, 9 levels are 8 observations", right(OASCovariance(r=0.02, diff=True).fit(data[:9]), 0.02))
check("two variables, 12 observations", right(OASCovariance(r=0.01).fit(data[:12, :2]), 0.01))
check("the first step after the burn-in, r=0.05, 21 observations", right(OASCovariance(r=0.05).fit(data[:21]), 0.05))
check("r=1e-12, 1000 observations (250 burn-in)", right(OASCovariance(r=1e-12).fit(data), 1e-12))
check("r=0.1, variances near 1e-24, 7 observations", right(OASCovariance(r=0.1).fit(data[:7] * 1e-12), 0.1))
check("r=0.1, variances near 1e24, 7 observations", right(OASCovariance(r=0.1).fit(data[:7] * 1e12), 0.1))

est = OASCovariance(r=0.04).fit(data[:40])
est.set_params(r=0.5)  # the decay already in the state goes on being used
check("set_params(r=...) after fitting", right(est.partial_fit(data[40:50]), 0.04))
moved = OASCovariance().set_state(json.loads(json.dumps(OASCovariance(r=0.04).fit(data[:15]).get_state())))
check("checkpoint through JSON into an estimator with another r", right(moved, 0.04))

ok = np.allclose(OASCovariance().fit(data[:9, :1]).covariance_, np.var(data[:9, :1]))
check("one variable: the variance, unshrunk", bool(ok))
one, same = OASCovariance(r=0.3).fit(data[:1]), OASCovariance(r=0.3).fit(np.ones((50, 4)))
check("one observation, and 50 identical ones: zeros, no NaN", not one.covariance_.any() and not same.covariance_.any())

for cls in (EwaNonlinearShrinkageCovariance, SchurConditionalCovariance):
    print(f"checksum {zlib.crc32(cls().fit(data[:60]).covariance_.tobytes()):08x} {cls.__name__}")
print("precise from", os.path.dirname(precise.__file__))
sys.exit(1 if wrong else 0)
