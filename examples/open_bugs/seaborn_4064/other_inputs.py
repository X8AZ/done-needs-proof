"""Which plots does seaborn #4064 affect? Seaborn's own "tips" data, drawn twice with every call below.

Once as load_dataset returns it, with categorical columns. Once with those columns as plain strings and the same order
given by hand. The two must draw the same thing; "WRONG" means they do not. Exit 0 = no difference.
Downloads tips.csv from the mwaskom/seaborn-data repository.
"""

import sys
import warnings

import matplotlib
import numpy as np
import pandas as pd

matplotlib.use("Agg")
warnings.simplefilter("ignore")

import matplotlib.pyplot as plt  # noqa: E402

import seaborn as sns  # noqa: E402
import seaborn.objects as so  # noqa: E402

tips = sns.load_dataset("tips")
CATS = ["sex", "smoker", "day", "time"]
ORDER = {c: list(tips[c].cat.categories) for c in CATS}
strings = tips.astype({c: object for c in CATS})
ORDERED = {"hue": "hue_order", "style": "style_order", "size": "size_order", "col": "col_order", "row": "row_order"}

CALLS = [
    (sns.displot, dict(x="total_bill", col="time")),
    (sns.displot, dict(x="total_bill", col="time", hue="sex")),
    (sns.displot, dict(x="total_bill", col="time", row="sex")),
    (sns.displot, dict(x="total_bill", col="time", hue="sex", kind="kde")),
    (sns.displot, dict(x="total_bill", col="time", hue="sex", kind="ecdf")),
    (sns.displot, dict(x="total_bill", y="tip", col="time", hue="sex", kind="kde")),
    (sns.relplot, dict(x="total_bill", y="tip", col="time", hue="sex")),
    (sns.relplot, dict(x="size", y="tip", col="time", hue="sex", kind="line", errorbar=None)),
    (sns.lineplot, dict(x="size", y="tip", hue="sex", errorbar=None)),
    (sns.lineplot, dict(x="size", y="tip", hue="sex", style="smoker", errorbar=None)),
    (sns.catplot, dict(x="day", y="tip", hue="sex", kind="box")),
    (sns.catplot, dict(x="day", y="tip", hue="sex", kind="bar", errorbar=None)),
    (sns.catplot, dict(x="day", y="tip", hue="sex", kind="violin")),
    (sns.catplot, dict(x="day", y="tip", hue="sex", col="time", kind="point", errorbar=None)),
    (sns.catplot, dict(x="day", y="tip", hue="sex", col="time", kind="strip", jitter=False)),
    (sns.catplot, dict(x="day", hue="sex", col="time", kind="count")),
    (sns.lmplot, dict(x="total_bill", y="tip", col="time", hue="sex", ci=None)),
    (so.Line, dict(x="size", y="tip", color="sex")),
    (so.Line, dict(x="size", y="tip", color="sex", linestyle="smoker")),
    (so.Dots, dict(x="total_bill", y="tip", color="sex", marker="smoker")),
    (so.Path, dict(x="total_bill", y="tip", color="sex", linestyle="smoker")),
]


def drawn(fig):
    """Everything drawn from data, as numbers: axes title, artist positions and colours."""
    out = []
    for ax in fig.axes:
        found = []
        for line in ax.lines:
            found.append(("line", line.get_xydata(), matplotlib.colors.to_rgba(line.get_color()), line.get_linestyle()))
        for patch in ax.patches:
            found.append(("patch", patch.get_path().vertices, patch.get_facecolor()))
            box = patch.get_window_extent()
            found.append(("extent", np.array(ax.transData.inverted().transform(box))))
        for group in ax.collections:
            found.append(("offsets", np.asarray(group.get_offsets()), group.get_facecolor()))
            found.extend(("path", path.vertices) for path in group.get_paths())
        plain = [[v if isinstance(v, str) else np.round(np.asarray(v, float), 6).tolist() for v in i] for i in found]
        out.append((ax.get_title(), repr(plain)))
    return out


def figure(func, data, kws, by_hand):
    plt.close("all")
    if isinstance(func, type):
        plot = so.Plot(data, **kws).add(func(), so.Agg()) if func is so.Line else so.Plot(data, **kws).add(func())
        # so.Agg forgets the category order on every pandas version, so it is given for both drawings
        return plot.scale(**{k: so.Nominal(order=ORDER[v]) for k, v in kws.items() if v in ORDER}).plot()._figure
    if by_hand:
        kws = {**kws, **{ORDERED[k]: ORDER[v] for k, v in kws.items() if v in ORDER and k in ORDERED}}
        if kws.get("x") in ORDER:
            kws["order"] = ORDER[kws["x"]]
    result = func(data=data, **kws)
    return getattr(result, "figure", None)


wrong = 0
for func, kws in CALLS:
    same = drawn(figure(func, tips, kws, False)) == drawn(figure(func, strings, kws, True))
    wrong += not same
    args = ", ".join(f"{k}={v!r}" for k, v in kws.items())
    print(f"{'same ' if same else 'WRONG'} {'so.' if isinstance(func, type) else ''}{func.__name__}({args})")
print(f"pandas {pd.__version__}: {wrong} of {len(CALLS)} plots differ from the same data as strings")
print("seaborn from", sns.__file__)
sys.exit(1 if wrong else 0)
