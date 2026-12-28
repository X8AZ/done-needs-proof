"""More inputs for allocation #101, chosen by the reviewer. Run by check_patch.py with and without patch.diff.

Weights are judged by hand: constant returns leave equal, uncorrelated variances, so a weight is proportional to the
square root of the budget. Exit 0 if every case is right, 1 if not.
"""

import os
import sys

import numpy as np

import allocation
from allocation import StreamingRiskParity

wrong = 0


def case(name, budgets, steps, want, min_obs=1):
    """`want`: the budgets the last names present should have, or the words an error must contain."""
    global wrong
    est = StreamingRiskParity(budgets=budgets, min_obs=min_obs)
    try:
        for ids in steps:
            before = dict(est._cov.count)
            est.learn_one({k: 0.0 for k in ids})
        got = "weights " + " ".join(f"{k}={v:.4f}" for k, v in est.weights.items())
        ok = isinstance(want, dict) and est.weights.keys() == want.keys()
        if ok:
            root = {k: np.sqrt(v) for k, v in want.items()}
            ok = all(abs(est.weights[k] - root[k] / sum(root.values())) < 1e-6 for k in want)
    except Exception as err:
        got = f"{type(err).__name__}: {err}"
        ok = isinstance(want, str) and isinstance(err, ValueError) and want in str(err)
        if est._cov.count != before:
            ok, got = False, got + " (after using the observation)"
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {got}")


nan = float("nan")
case("list, middle name leaves", [1, 4, 9], ["ABC", "AC"], {"A": 1, "C": 9})
case("whole-number ids in any order", [1, 4, 9], [(10, 2, 1), (10, 2)], {2: 4, 10: 9})
case("name leaves before the others are warm", [1, 4, 9], ["ABC", "ABC", "ABC", "BC"], {"B": 4, "C": 9}, min_obs=3)
case("name joins late, budget known", {"A": 1, "B": 4, "C": 9}, ["AC", "ABC"], {"A": 1, "B": 4, "C": 9})
case("budget for a name never seen", {"A": 1, "B": 4, "Z": 9}, ["AB"], {"A": 1, "B": 4})
case("one zero budget", {"A": 1, "B": 0, "C": 1}, ["ABC"], {"A": 1, "B": 0, "C": 1})
case("NaN budget", np.array([1, nan, 9]), ["ABC"], "must be finite")
case("negative budget", np.array([5, -1, 6]), ["ABC"], "must be finite")
case("the only name with a budget leaves", {"A": 1, "B": 0, "C": 0}, ["ABC", "BC"], "must be finite")
case("array longer than the names", [1, 4, 9, 16], ["ABC"], "4 budgets for 3 assets")
case("name without a budget joins", {"A": 1, "B": 4}, ["AB", "ABC"], "no budget for ['C']")
print("allocation from", os.path.dirname(allocation.__file__))
sys.exit(1 if wrong else 0)
