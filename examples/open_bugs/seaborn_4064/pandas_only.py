"""The fault behind seaborn #4064 with pandas alone: does get_group return the rows of the group it is asked for?

60 small random tables, one to three key columns, some of them categorical. The right rows are found by comparing the
columns directly. No seaborn is imported. Exit 0 always; the counts are the result.
"""

import itertools

import numpy as np
import pandas as pd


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
        yield pd.DataFrame(data)


for observed in (False, True):
    wrong = total = 0
    for df in tables():
        grouped = df.groupby(list(df), sort=False, as_index=False, observed=observed)
        levels = [df[c].cat.categories if hasattr(df[c], "cat") else df[c].unique() for c in df]
        for key in itertools.product(*levels):
            want = df.index[np.logical_and.reduce([(df[c] == k).to_numpy() for c, k in zip(df, key)])]
            try:
                got = grouped.get_group(key).index
            except KeyError:
                got = df.index[:0]
            total += 1
            wrong += list(got) != list(want)
    print(f"pandas {pd.__version__}, observed={observed}: {wrong} of {total} groups wrong")
