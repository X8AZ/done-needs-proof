"""The report's example, for every function that uses the rows of a group. Exit 1 if any answer is wrong, else 0.

Each of the four groups (same age and zip) holds one disease six times, so the right answers are known by hand.
Two of them use the formula pycanon has now, which the project's open issues #140 and #141 dispute: see `disputed`.
The only thing unusual about the table is its row index, which is out of order after sort_values.
"""

import math
import sys
from pathlib import Path

import pandas as pd
import pycanon
from pycanon import anonymity, metrics

people = [(30, "1001", "flu"), (40, "1002", "cancer"), (50, "1003", "hiv"), (60, "1004", "asthma")]
df = pd.DataFrame(people * 6, columns=["age", "zip", "disease"]).sort_values(by=["age", "zip"])
qi, sa = ["age", "zip"], ["disease"]

# In a group its disease has share 1, in the whole table 1/4; the other three have shares 0 and 1/4.
right = {
    "l_diversity": 1,
    "entropy_l_diversity": 1,
    "recursive_c_l_diversity": (math.nan, 1),
    "alpha_k_anonymity": (1.0, 6),
    "basic_beta_likeness": (1 - 1 / 4) / (1 / 4),
    "enhanced_beta_likeness": math.log(4),
    "delta_disclosure": math.log(4),
    "t_closeness": 0.5 * (3 / 4 + 3 * 1 / 4),
}

# These issues say the answer here should be infinite. That is a separate question from which rows are read.
disputed = {"delta_disclosure": "#140", "enhanced_beta_likeness": "#141"}


def plain(x):
    return tuple(map(plain, x)) if isinstance(x, tuple) else round(float(x), 4)


bad = False
answers = {name: (getattr(anonymity, name)(df, qi, sa), want) for name, want in right.items()}
answers["classification_metric"] = (metrics.classification_metric(df, df, qi, sa), 0)
for name, (got, want) in answers.items():
    ok = str(plain(got)) == str(plain(want))
    bad |= not ok
    what = f"right answer with the present formula (see {disputed[name]})" if name in disputed else "right answer"
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {plain(got)}, {what} {plain(want)}")

print(f"pycanon from {Path(pycanon.__file__).parent.parent}")
sys.exit(bad)
