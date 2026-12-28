"""Reviewer's extra inputs for pingouin #589: 31 calls, then 300 random data sets compared with the definition.

Run with pingouin and statsmodels, before and after the patch, and diff. It prints results; it does not judge them.
"""

import warnings

import numpy as np
import pandas as pd
import pingouin as pg

warnings.simplefilter("ignore")
df = pg.read_dataset("rm_corr")
rng = np.random.default_rng(1)
s = np.repeat(["a", "b", "c", "d"], 4)
n = 16
b = pd.DataFrame({"s": s, "x": rng.normal(size=n), "y": rng.normal(size=n)})
b["f"] = np.repeat([0.3, 0.7, 0.1, 0.9], 4)


def show(name, fn):
    try:
        r = fn()
        r = r.iloc[0].to_dict() if isinstance(r, pd.DataFrame) else r
        r = {k: (round(float(v), 6) if np.isscalar(v) else v) for k, v in r.items()} if isinstance(r, dict) else r
    except Exception as e:
        r = f"{type(e).__name__}: {str(e)[:90]}"
    print(f"{name}: {r}")


R = lambda d, x="x", y="y", s="s": pg.rm_corr(data=d, x=x, y=y, subject=s)
show("dataset", lambda: R(df, "pH", "PacO2", "Subject"))
show("index named like subject column, varying", lambda: R(b.set_index("s", drop=False)))
show("index named like subject column, flat", lambda: R(b.set_index("s", drop=False), "f"))
show("index named like x", lambda: R(b.set_index("x", drop=False)))
show("dataframe method flat", lambda: b.rm_corr(x="x", y="f", subject="s"))
show("duplicate index labels, flat", lambda: R(b.set_axis([0] * n), "f"))
show(
    "Int64/Float64 nullable, varying",
    lambda: R(b.assign(x=(b.x * 10).round().astype("Int64"), y=b.y.astype("Float64"))),
)
show("Float64 nullable flat with NA", lambda: R(b.assign(f=b.f.astype("Float64").mask(b.index == 3)), "f"))
show("float32 flat", lambda: R(b.assign(f=b.f.astype("float32")), "x", "f"))
show("-0.0 and 0.0 flat", lambda: R(b.assign(f=np.tile([0.0, -0.0], 8)), "f"))
show("inf flat in one subject, else flat", lambda: R(b.assign(f=b.f.where(b.s != "a", np.inf)), "f"))
show("inf in x, varying", lambda: R(b.assign(x=b.x.where(b.index != 2, np.inf))))
show("uint8 flat", lambda: R(b.assign(f=(b.f * 10).round().astype("uint8")), "f"))
show("flat only y uint8", lambda: R(b.assign(f=(b.f * 10).round().astype("uint8")), "x", "f"))
ub = b.iloc[[0, 1, 2, 3, 4, 5, 8, 12]]
show("unbalanced, two subjects single row, varying", lambda: R(ub))
show("unbalanced, flat", lambda: R(ub, "f"))
show("dof 1, flat (3 subj, 5 rows)", lambda: R(b.iloc[[0, 1, 4, 5, 8]], "f"))
show("dof 1, varying", lambda: R(b.iloc[[0, 1, 4, 5, 8]]))
show("dof 0, flat (3 subj, 4 rows)", lambda: R(b.iloc[[0, 1, 4, 8]], "f"))
show("dof 0, varying", lambda: R(b.iloc[[0, 1, 4, 8]]))
show("x varies only in A, y only in B", lambda: R(b.assign(x=b.x.where(b.s == "a", 0), y=b.y.where(b.s == "b", 0))))
show("scale 1e-200 varying", lambda: R(b.assign(x=b.x * 1e-200)))
show("scale 1e-8 varying", lambda: R(b.assign(x=b.x * 1e-8, y=b.y * 1e-8)))
show("x is each subject's mean", lambda: R(b.assign(f=b.groupby("s").x.transform("mean")), "f"))
show("NaN subject rows, flat", lambda: R(b.assign(s=b.s.where(b.index != 0)), "f"))
show("subjects lost by dropna to 2, flat", lambda: R(b.assign(y=b.y.where(b.s.isin(["a", "b"]))), "f"))
show("all y missing", lambda: R(b.assign(y=np.nan)))
show(
    "datetime subject, flat",
    lambda: R(b.assign(s=pd.to_datetime(b.s.map({"a": "2020", "b": "2021", "c": "2022", "d": "2023"}))), "f"),
)
show("columns named r and index", lambda: R(b.rename(columns={"x": "r", "s": "index"}), "r", "y", "index"))
pg.options["round"] = 2
show("round option, flat", lambda: R(b, "f"))
show("round option, varying", lambda: R(b))
pg.options["round"] = None
r = R(b, "f")
v = R(b)
print(
    "dtypes flat",
    dict(r.dtypes.astype(str)),
    "cols same",
    list(r.columns) == list(v.columns),
    "index",
    list(r.index),
    "dof type varying",
    v.dtypes["dof"],
)
c = b.copy()
R(c, "f")
print("input unmodified", c.equals(b))

wrong = flat = 0
for i in range(300):
    g = np.random.default_rng(i)
    k, m = g.integers(3, 6), g.integers(2, 5)
    d = pd.DataFrame({"s": np.repeat(np.arange(k), m), "x": g.integers(0, 2, k * m), "y": g.integers(0, 2, k * m)})
    d["x"] = d["x"].where(d["s"] >= g.integers(0, k + 1), d["s"])  # flat in some, or all, subjects
    c = d[["x", "y"]] - d.groupby("s")[["x", "y"]].transform("mean")
    is_flat = (d.groupby("s")[["x", "y"]].nunique() == 1).all().any()
    flat += is_flat
    try:
        got = R(d).loc["rm_corr"]
        want = np.nan if is_flat else c["x"].corr(c["y"])
        wrong += not (np.isclose(got["r"], want, equal_nan=True, atol=1e-7) and got["dof"] == len(d) - k - 1)
    except Exception as e:
        wrong += 1
        print("random set", i, "flat" if is_flat else "varies", type(e).__name__, str(e)[:80])
print(f"300 random sets, {flat} flat: {wrong} wrong or raised")
