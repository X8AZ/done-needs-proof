"""Random tables with seven kinds of row index, checked against a second implementation that never uses the index.

Then one of the project's own example files, sorted by a column. Exit 1 if anything is wrong, else 0.
"""

import math
import sys
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import pandas as pd
import pycanon
from pycanon import anonymity, metrics
from pycanon.anonymity import _l_diversity

QI = ["a", "b"]


def by_hand(df, sa, numeric):
    """The definitions, on plain Python lists."""
    groups = defaultdict(list)
    column = df[sa].tolist()
    for a, b, s in zip(df["a"].tolist(), df["b"].tolist(), column):
        groups[a, b].append(s)
    counts = [Counter(g) for g in groups.values()]
    values, n = sorted(set(column)), len(column)
    p = {s: column.count(s) / n for s in values}
    shares = [{s: c[s] / sum(c.values()) for s in values} for c in counts]
    beta = max((q[s] - p[s]) / p[s] for q in shares for s in values)
    enhanced = min(beta, max(-math.log(p[s]) for s in values))  # as in the code: both maxima are taken separately
    if numeric:
        t = max(sum(abs(sum(q[v] - p[v] for v in values[: i + 1])) for i in range(len(values))) for q in shares)
        t /= len(values) - 1
    else:
        t = max(sum(abs(q[s] - p[s]) for s in values) / 2 for q in shares)
    return {
        "l_diversity": min(map(len, counts)),
        "alpha_k_anonymity": (max(max(q.values()) for q in shares), min(map(len, groups.values()))),
        "basic_beta_likeness": beta,
        "enhanced_beta_likeness": enhanced,
        "delta_disclosure": max(abs(math.log(q[s] / p[s])) for q in shares for s in values if q[s]),
        "t_closeness": t,
        # as in the code: every value less common than the group's most common one counts
        "classification_metric": sum(x for c in counts for x in c.values() if x != max(c.values())) / n,
    }


def call(name, df, sa):
    try:
        if name == "classification_metric":
            return metrics.classification_metric(df, df, QI, [sa])
        if name == "_achieve_l_diversity":
            return len(_l_diversity._achieve_l_diversity(df, QI, [sa], 3))
        return getattr(anonymity, name)(df, QI, [sa])
    except Exception as e:
        return type(e).__name__


def same(x, y):
    return not isinstance(x, str) and np.allclose(x, y, equal_nan=True)


rng = np.random.default_rng(139)
KINDS = {
    "default": lambda d: d,
    "shuffled": lambda d: d.sample(frac=1, random_state=1),
    "filtered": lambda d: d[d.a > 0],
    "duplicated": lambda d: pd.concat([d[:20], d[20:].reset_index(drop=True)]),
    "strings": lambda d: d.set_index("r" + d.index.astype(str)),
    "dates": lambda d: d.set_index(pd.date_range("2026-01-01", periods=len(d), name="day")),
    "two levels": lambda d: d.set_index(["a", "b"], append=True, drop=False).rename_axis(["i", "x", "y"]),
}
bad = 0
for kind, change in KINDS.items():
    wrong, errors, total = 0, 0, 0
    for _ in range(20):
        n = 60
        base = pd.DataFrame({"a": rng.integers(0, 3, n), "b": rng.integers(0, 3, n), "num": rng.integers(0, 5, n)})
        base["text"] = "v" + base["num"].astype(str)
        df = change(base)
        for sa in ("num", "text"):
            want = by_hand(df, sa, sa == "num")
            # No second implementation for these: the answer on the default index is the reference.
            for name in ("entropy_l_diversity", "recursive_c_l_diversity"):
                want[name] = call(name, df.reset_index(drop=True), sa)
            sizes = [(len(g), g[sa].nunique()) for _, g in df.reset_index(drop=True).groupby(QI)]
            if any(k < 3 for _, k in sizes):  # with nothing to remove this private function fails, on any index
                want["_achieve_l_diversity"] = sum(size for size, k in sizes if k >= 3)
            for name, w in want.items():
                got = call(name, df, sa)
                total += 1
                errors += isinstance(got, str)
                wrong += not isinstance(got, str) and not same(got, w)
    bad += wrong + errors
    print(f"index {kind}: {total} answers, {wrong} wrong, {errors} errors")

# gen=False, with two sensitive columns: the reference is again the answer on the default index. recursive_c_l_diversity
# is left out: with gen=False it can raise OverflowError on any index, before and after the patch.
wrong = total = 0
for _ in range(20):
    df = pd.DataFrame({c: rng.integers(0, 3, 200) for c in "qsu"}).astype({"u": str}).sample(frac=1, random_state=2)
    for name in set(anonymity.__all__) - {"k_anonymity", "recursive_c_l_diversity"}:
        function = getattr(anonymity, name)
        got, want = (function(d, ["q"], ["s", "u"], gen=False) for d in (df, df.reset_index(drop=True)))
        total += 1
        wrong += not same(got, want)
bad += wrong
print(f"index shuffled, gen=False: {total} answers, {wrong} wrong")

URL = "https://raw.githubusercontent.com/IFCA-Advanced-Computing/pycanon/06717120b805ce4714260cace59b2324bf511175/"
adult = pd.read_csv(sys.argv[1] if len(sys.argv) > 1 else URL + "data/processed/adult_anonymized_3.csv")
QI = ["age", "education", "occupation", "relationship", "sex", "native-country"]
by_salary = adult.sort_values("salary-class", kind="stable")
for title, df in (("as read", adult), ("sorted by salary-class", by_salary)):
    for name in ("l_diversity", "alpha_k_anonymity", "t_closeness", "delta_disclosure", "classification_metric"):
        got, want = call(name, df, "salary-class"), call(name, df.reset_index(drop=True), "salary-class")
        bad += not same(got, want)
        print(f"adult_anonymized_3.csv {title}, {name}: {np.round(got, 4).tolist()}")

print(f"pycanon from {Path(pycanon.__file__).parent.parent}")
sys.exit(bool(bad))
