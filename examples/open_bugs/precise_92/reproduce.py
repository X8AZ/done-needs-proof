"""precise #92: does OASCovariance shrink by the sample size its weights really have?

Exit 0 if every case is right, 1 if not. Needs precise and numpy; check_patch.py runs it with and without patch.diff.
The weights are measured, not assumed: fed the rows of an identity matrix, EwaCovariance's running mean is the vector
of weights it gave them. The effective sample size (ESS) is 1 / sum(weights ** 2).
"""

import os
import pickle
import sys
import zlib

import numpy as np

import precise
from precise import EmpiricalCovariance, EwaCovariance, LedoitWolfCovariance, OASCovariance

wrong = 0


def check(name, ok, text):
    global wrong
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {text}")


def oas(S, n):
    """Batch OAS, as written in the report."""
    p = len(S)
    tr, tr2 = np.trace(S), np.trace(S @ S)
    den = (n + 1 - 2 / p) * (tr2 - tr**2 / p)
    rho = 1.0 if den <= 0 else float(np.clip(((1 - 2 / p) * tr2 + tr**2) / den, 0, 1))
    return (1 - rho) * S + rho * tr / p * np.eye(p), rho


def log_score(C, truth):
    """Expected Gaussian log score of C when the data are N(0, truth)."""
    return -0.5 * (len(C) * np.log(2 * np.pi) + np.linalg.slogdet(C)[1] + np.trace(np.linalg.solve(C, truth)))


def used_rho(est):
    """The shrinkage est applied, read off its output."""
    S = np.asarray(est.get_state()["cov"])
    i = np.unravel_index(np.argmax(np.abs(np.triu(S, 1))), S.shape)
    return 1 - est.covariance_[i] / S[i]


# The report's own example.
X = np.random.default_rng(20260925).standard_normal((5, 20))
for r in (0.01, 0.05):
    est = OASCovariance(r=r).fit(X)
    want, rho = oas(np.asarray(est.get_state()["cov"]), 5)
    C = est.covariance_
    check(f"report, r={r}, 5 observations", np.allclose(C, want),
          f"shrinkage {used_rho(est):.4f}, OAS for 5 gives {rho:.4f}; condition number {np.linalg.cond(C):.2f}, "
          f"log score {log_score(C, np.eye(20)):.2f}")

# Every stage of a stream, against the measured weights.
rng = np.random.default_rng(1)
scale = np.arange(1, 21)
for r in (1e-3, 0.01, 0.05, 0.3, 0.5, 0.9, 1.0):
    bad = 0
    steps = [2, 3, 5, 6, 10, 20, 21, 30, 50, 100, 101, 150, 251, 500]
    data = rng.standard_normal((max(steps), 20)) * scale
    for n in steps:
        ess = 1 / np.sum(EwaCovariance(r=r).fit(np.eye(n)).location_ ** 2)
        est = OASCovariance(r=r).fit(data[:n])
        bad += not np.allclose(est.covariance_, oas(np.asarray(est.get_state()["cov"]), ess)[0])
    check(f"r={r}, {len(steps)} stream lengths from 2 to 500", not bad, f"{bad} differ from OAS at the measured ESS")

# A checkpoint taken before the end of the burn-in, one after it, and a pickle must carry on as the unbroken stream does.
data = rng.standard_normal((60, 6))
whole = OASCovariance().fit(data).covariance_
same = True
for cut in (7, 40):
    first = OASCovariance().fit(data[:cut])
    second = OASCovariance().set_state(first.get_state())
    for est in (second, pickle.loads(pickle.dumps(first))):
        same &= np.allclose(est.partial_fit(data[cut:]).covariance_, whole)
check("checkpoints and pickles", bool(same), "carry on as the unbroken stream")

# Not a pass/fail case: how good the estimate is, averaged over 300 made-up Gaussian streams, p=20.
print("mean expected log score over 300 streams (higher is better)")
factor = np.random.default_rng(2).standard_normal((20, 2))
truths = {"identity": np.eye(20), "two factors": factor @ factor.T + np.eye(20)}
for name, truth in truths.items():
    chol = np.linalg.cholesky(truth)
    for r, n in ((0.01, 5), (0.01, 20), (0.01, 60), (0.01, 800), (0.05, 5), (0.05, 15), (0.05, 200)):
        gen = np.random.default_rng(3)
        total = np.mean([log_score(OASCovariance(r=r).fit(gen.standard_normal((n, 20)) @ chol.T).covariance_, truth)
                         for _ in range(300)])
        print(f"  {name}, r={r}, {n} observations: {total:.2f}")

# Neighbours that share the state code: compared between the two runs by check_patch.py.
for cls in (EwaCovariance, LedoitWolfCovariance, EmpiricalCovariance):
    est = cls().fit(data)
    print(f"checksum {zlib.crc32(est.covariance_.tobytes()):08x} {cls.__name__}")

print("precise from", os.path.dirname(precise.__file__))
sys.exit(1 if wrong else 0)
