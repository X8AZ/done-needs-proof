"""allocation #101: does each name keep its own risk budget when the universe changes?

Exit 0 if every case is right, 1 if not. Needs allocation; check_patch.py runs it with and without patch.diff.
Beyond the report, the weights are judged by what a risk budget means, not by the solver's own code: name i's share of
the portfolio's risk, w_i * (C w)_i / (w' C w), must equal its share of the budgets of the names present.
"""

import os
import sys
import zlib

import numpy as np

import allocation
from allocation import StreamingRiskParity

wrong = 0


def check(name, ok, text):
    global wrong
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {text}")


# The report's own example.
b = np.array([0.1, 0.2, 0.3, 0.4])  # A, B, C, D
e = StreamingRiskParity(budgets=b, min_obs=1)
for ids, want in (("ABCD", (0.16270045, 0.23009319, 0.28180545, 0.32540091)),
                  ("BCD", (0.27480391, 0.33656468, 0.38863141))):
    e.learn_one({k: 0.0 for k in ids})
    got = [e.weights[k] for k in ids]
    check(f"report, names {ids}", np.allclose(got, want, atol=1e-7),
          "weights " + " ".join(f"{g:.4f}" for g in got) + ", expected " + " ".join(f"{w:.4f}" for w in want))
try:
    e.learn_one({k: 0.0 for k in "BCDEF"})
    check("report, E and F join with no budget", False, "no error")
except Exception as err:
    check("report, E and F join with no budget", isinstance(err, ValueError), f"{type(err).__name__}: {err}")


def names_present(rng, step):
    """Eight names; after step 30 a random three to eight of them are present."""
    return list("ABCDEFGH") if step < 30 else sorted(rng.choice(list("ABCDEFGH"), rng.integers(3, 9), replace=False))


# Correlated random returns, names leaving and returning at random.
for kind in ("array", "dict"):
    off, steps, errors = 0.0, 0, 0
    for seed in range(20):
        rng = np.random.default_rng(seed)
        load = rng.normal(0.01, 0.005, 8)
        budgets = dict(zip("ABCDEFGH", rng.uniform(0.02, 1, 8)))
        e = StreamingRiskParity(budgets=budgets if kind == "dict" else np.array(list(budgets.values())), min_obs=20)
        for step in range(80):
            r = dict(zip("ABCDEFGH", load * rng.standard_normal() + 0.01 * rng.standard_normal(8)))
            ids = names_present(rng, step)
            try:
                e.learn_one({k: r[k] for k in ids})
            except Exception:
                errors += 1
                continue
            if step < 30:
                continue
            C, w = e._cov.matrix(ids), np.array([e.weights[k] for k in ids])
            share = w * (C @ w) / (w @ C @ w)
            want = np.array([budgets[k] for k in ids])
            off = max(off, np.abs(share - want / want.sum()).max())
            steps += 1
    check(f"20 random streams, budgets as {kind}", errors == 0 and off < 1e-6,
          f"{steps} portfolios, {errors} errors, largest error in a name's share of risk {100 * off:.2f} points")

# Must not change: no budgets with a changing universe, and array budgets with a fixed one.
for label, budgets, fixed in (("no budgets, names come and go", None, False),
                              ("array budgets, fixed names", np.arange(1.0, 9.0), True)):
    rng, out = np.random.default_rng(5), []
    e = StreamingRiskParity(budgets=budgets)
    for step in range(120):
        r = dict(zip("ABCDEFGH", 0.01 * rng.standard_normal(8)))
        e.learn_one({k: r[k] for k in ("ABCDEFGH" if fixed else names_present(rng, step))})
        out += e.weights.values()
    print(f"checksum {zlib.crc32(np.array(out).tobytes()):08x} {label}")

print("allocation from", os.path.dirname(allocation.__file__))
sys.exit(1 if wrong else 0)
