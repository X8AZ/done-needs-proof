"""seaborn issue 4064: facets and colours are given another group's data, on pandas 3.0.

Run with any Python that has seaborn. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import matplotlib
import pandas as pd

matplotlib.use("Agg")

import seaborn as sns  # noqa: E402
import seaborn.objects as so  # noqa: E402

# The report: every row is either A1, B1, Y=1 or A2, B2, Y=2
df = pd.DataFrame({"X1": ["A1", "A2"] * 10, "X2": ["B1", "B2"] * 10, "Y": [1, 2] * 10})
df["X1"] = df["X1"].astype(pd.CategoricalDtype(["A2", "A1"], ordered=True))
df["X2"] = df["X2"].astype(pd.CategoricalDtype(["B2", "B1"], ordered=True))

ok = True


def check(name, got, want):
    global ok
    ok &= got == want
    print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got}, expected {want}")


def shown(ax):
    """Which Y values have a bar, given 10 bins from 1 to 2."""
    return [1 if bar.get_x() < 1.5 else 2 for bar in ax.patches if bar.get_height() > 0]


for name, kws in (("col", {}), ("col and hue", {"hue": "X1"}), ("col and row", {"row": "X1"})):
    grid = sns.displot(df, kind="hist", bins=10, x="Y", col="X2", height=3, **kws)
    got = {" ".join(k) if isinstance(k, tuple) else k: shown(ax) for k, ax in grid.axes_dict.items()}
    want = {k: [1] if k in ("B1", "A1 B1") else [2] if k in ("B2", "A2 B2") else [] for k in got}
    check(f"displot with {name}", got, want)

# The same fault in the objects interface: X1 sets the colour (A2 comes first), X2 the line style
blue, orange = sns.color_palette("deep", 2)
plot = so.Plot(df, x="Y", y="Y", color="X1", linestyle="X2").add(so.Path()).plot()
lines = plot._figure.axes[0].lines
got = {{blue: "A2", orange: "A1"}[line.get_color()[:3]]: int(line.get_xdata()[0]) for line in lines}
check("objects.Plot with color and linestyle", got, {"A2": 2, "A1": 1})

print("pandas", pd.__version__)
print("seaborn from", sns.__file__)
sys.exit(0 if ok else 1)
