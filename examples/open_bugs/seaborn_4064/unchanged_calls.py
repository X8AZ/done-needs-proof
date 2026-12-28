"""The two groupby calls the patch leaves alone: do they give each group its own sum?

GroupBy.agg and GroupBy.apply of seaborn/_core/groupby.py, on 60 small random tables with one to three key columns, some
of them categorical, against sums made after turning the keys into plain objects. Exit 0 = no difference.
"""

import sys

import numpy as np
import pandas as pd

import seaborn as sns
from seaborn._core.groupby import GroupBy


def tables():
    for seed in range(60):
        rng = np.random.default_rng(seed)
        n = rng.integers(1, 30)
        data = {}
        for name in "abc"[: rng.integers(1, 4)]:
            levels = [f"{name}{j}" for j in range(rng.integers(1, 5))]
            values = rng.choice(levels, n)
            if rng.random() < 0.6:
                values = pd.Categorical(values, list(rng.permutation(levels)), ordered=bool(rng.random() < 0.5))
            data[name] = values
        yield pd.DataFrame(data).assign(y=np.arange(1, n + 1))


wrong = {"agg": 0, "apply": 0}
for df in tables():
    keys = [c for c in df if c != "y"]
    want = {}
    for *key, y in df.astype(object).itertuples(index=False):
        want[tuple(key)] = want.get(tuple(key), 0) + y
    results = {
        "agg": GroupBy(keys).agg(df, {"y": "sum"}),
        "apply": GroupBy(keys).apply(df, lambda part: pd.DataFrame({"y": [part["y"].sum()]})),
    }
    for name, res in results.items():
        got = {tuple(key): y for *key, y in res[[*keys, "y"]].itertuples(index=False) if y > 0}
        wrong[name] += got != want
for name, count in wrong.items():
    print(f"pandas {pd.__version__}, GroupBy.{name}: {count} of 60 tables wrong")
print("seaborn from", sns.__file__)
sys.exit(1 if any(wrong.values()) else 0)
