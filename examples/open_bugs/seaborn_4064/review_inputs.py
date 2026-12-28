"""Inputs the first report did not mention, for the review of seaborn #4064.

Each case splits a table with VectorPlotter.iter_data or objects.Plot and checks every subset handed to the plot
against rows chosen by comparing the columns directly. Then three plots from two other open issues with the same cause
(#3893, #3922). Exit 0 = every case right. Offline; ends with the line that check_patch.py looks for.
"""

import itertools
import sys
import warnings

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
warnings.simplefilter("ignore")

import seaborn as sns  # noqa: E402
import seaborn.objects as so  # noqa: E402
from seaborn._base import VectorPlotter  # noqa: E402

rng = np.random.default_rng(4064)
N = 60


def cat(values, order):
    return pd.Categorical(values, categories=order)


def pick(*levels):
    """Random levels, with first appearance in the order given."""
    return np.r_[np.array(levels), rng.choice(levels, N - len(levels))]


a, b, c = pick("a1", "a2", "a3"), pick("b1", "b2"), pick("c1", "c2")
A, B, C = ["a3", "a1", "a2"], ["b2", "b1"], ["c2", "c1"]
y = np.arange(N, dtype=float)
some_missing = np.where(np.arange(N) % 7 == 3, None, a)
days = pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-03"])
ROLES = ["hue", "style", "size"]

# name: (columns to split by, hue order given by hand)
CASES = {
    "one categorical variable": ([cat(a, A)], None),
    "one categorical variable, hue_order by hand": ([cat(a, A)], ["a1", "a2", "a3"]),
    "categorical and plain strings": ([cat(a, A), b], None),
    "plain strings and categorical": ([a, cat(b, B)], None),
    "string dtype twice": ([pd.array(a, dtype="str"), pd.array(b, dtype="str")], ["a3", "a2", "a1"]),
    "missing values in a categorical": ([cat(some_missing, A), cat(b, B)], None),
    "categories with no rows": ([cat(a, ["a9", *A, "a0"]), cat(b, ["b7", *B])], None),
    "hue_order leaves one category out": ([cat(a, A), cat(b, B)], ["a2", "a3"]),
    "hue_order names a level that is not there": ([cat(a, A), cat(b, B)], ["a2", "zzz", "a1"]),
    "three categorical variables": ([cat(a, A), cat(b, B), cat(c, C)], None),
    "integer categories": ([cat(pick(1, 2, 3), [3, 1, 2]), cat(b, B)], None),
    "boolean categories": ([cat(pick(False, True), [True, False]), cat(b, B)], None),
    "date categories": ([cat(days[pick(0, 1, 2)], days[[2, 0, 1]]), cat(b, B)], None),
    "intervals from pd.cut, high values first": ([pd.cut(y[::-1], 3), cat(b, B)], None),
    "categories in order of first appearance": ([cat(a, ["a1", "a2", "a3"]), cat(b, ["b1", "b2"])], None),
    "a single row": ([cat(["a1"], A), cat(["b1"], B)], None),
}
wrong = total = 0


def report(name, bad):
    global wrong, total
    total += 1
    wrong += bool(bad)
    print(f"{'WRONG' if bad else 'right'} {name}")


def rows(df, keys):
    keep = np.ones(len(df), bool)
    for k, v in keys.items():
        keep &= np.array([not pd.isna(x) and x == v for x in df[k]], bool)
    return df.loc[keep, "y"].tolist()


def iter_data_errors(df, roles, order):
    p = VectorPlotter(data=df, variables={"x": "y", "y": "y", **{r: r for r in roles}})
    p.map_hue(order=order)
    levels = [p._hue_map.levels]
    if "style" in roles:
        p.map_style()
        levels.append(p._style_map.levels)
    if "size" in roles:
        p.map_size()
        levels.append(p._size_map.levels)
    want = [(key, rows(df, dict(zip(roles, key)))) for key in itertools.product(*levels)]
    bad = 0
    for allow_empty in (False, True):
        got = [(tuple(k[r] for r in roles), d["y"].tolist()) for k, d in p.iter_data(roles, allow_empty=allow_empty)]
        bad += got != [w for w in want if w[1] or allow_empty]
    return bad


def objects_errors(df, props, order):
    seen = []

    class Record(so.Path):
        def _plot(self, split_gen, scales, orient):
            seen.extend((dict(k), d["y"].tolist()) for k, d, _ in split_gen())

    facets = {k: props[k] for k in ("row", "col") if k in props}
    plot = so.Plot(df, x="y", y="y", **{k: v for k, v in props.items() if k not in facets})
    plot = plot.facet(**facets).add(Record(), legend=False)  # a legend of dates raises an unrelated error
    if order:
        plot = plot.scale(color=so.Nominal(order=order))
    plot.plot()
    return sum(d != rows(df, {props[p]: v for p, v in k.items()}) for k, d in seen) + (not seen)


for name, (columns, order) in CASES.items():
    df = pd.DataFrame(dict(zip(ROLES, columns)))
    df["y"] = y[: len(df)]
    roles = [r for r in ROLES if r in df]
    report(f"iter_data: {name}", iter_data_errors(df, roles, order))
    if name != "hue_order names a level that is not there":  # the objects interface has no colour for it
        props = dict(zip(("color", "linestyle", "group"), roles))
        report(f"objects:   {name}", objects_errors(df, props, order))

df = pd.DataFrame({"hue": cat(a, A), "style": cat(b, B), "y": y}, index=np.zeros(N, int))
report("iter_data: every row with the same index label", iter_data_errors(df, ["hue", "style"], None))
df = pd.DataFrame({"one": cat(a, A), "two": cat(b, B), "y": y})
report("objects:   row and col only, no other split", objects_errors(df, {"row": "one", "col": "two"}, None))
report("objects:   row, col and color", objects_errors(df.assign(c=cat(c, C)), {"row": "one", "col": "two", "color": "c"}, None))

# Other open issues: hue "low" has values 0 to 9 and "high" 100 to 109; "low" must be drawn first and low
v = pd.DataFrame({"x": "A", "hue": ["high"] * 10 + ["low"] * 10, "y": np.r_[100:110, 0:10]})
for name, dtype in (("categorical, as #3922", pd.CategoricalDtype(["low", "high"])), ("string, as #3893", "str")):
    for split in (True, False):
        matplotlib.pyplot.close("all")
        ax = sns.violinplot(v.astype({"hue": dtype}), x="x", y="y", hue="hue", hue_order=["low", "high"], split=split, cut=0)
        tops = [float(p.get_paths()[0].vertices[:, 1].max()) for p in ax.collections]
        report(f"violinplot(split={split}), hue {name}", tops != [9, 109])

print(f"pandas {pd.__version__}: {wrong} of {total} cases wrong")
print("seaborn from", sns.__file__)
sys.exit(1 if wrong else 0)
