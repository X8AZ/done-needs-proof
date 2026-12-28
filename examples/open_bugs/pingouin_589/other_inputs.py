"""Other inputs tried on rm_corr, one line each. Run with pingouin and statsmodels, before and after the patch, and diff."""

import warnings
import numpy as np, pandas as pd, pingouin as pg

rng = np.random.default_rng(0)
s = np.repeat([1, 2, 3, 4], 4)
n = 16
b = pd.DataFrame(
    {
        "s": s,
        "x": rng.normal(size=n),
        "y": rng.normal(size=n),
        "cs": s * 1.1,
        "c": 3.0,
        "cs2": np.repeat([0.3, 0.7, 0.1, 0.9], 4),
    }
)
b["z"] = b.x * 2 + s
u = b.copy()
u["almost"] = u.cs
u.loc[0, "almost"] += 0.5
u["jit"] = u.cs * (1 + 1e-15 * rng.integers(0, 2, n))
u["cat"] = pd.Categorical(["abcd"[i - 1] for i in s], categories=list("abcdZ"))
u["str"] = ["abcd"[i - 1] for i in s]
u["bool"] = rng.integers(0, 2, n).astype(bool)
u["bconst"] = s > 2
nan = u.copy()
nan.loc[nan.x > 0, "y"] = np.nan
mis = u.copy()
mis["m"] = mis.cs
mis.loc[0, "m"] = 99
mis.loc[0, "y"] = np.nan
one = u.groupby("s", as_index=False).first()
two = one.copy()
two = pd.concat([one, u.iloc[[1]]])
ren = u.rename(columns={"x": 0, "cs": 1, "y": "a b'", "s": ("t", 1)})
ren.columns = pd.Index(list(ren.columns), tupleize_cols=False)
C = {
    "ordinary": (u, "x", "y", "s"),
    "perfect": (u, "x", "z", "s"),
    "x const": (u, "cs", "y", "s"),
    "y const": (u, "x", "cs", "s"),
    "y const 2": (u, "x", "cs2", "s"),
    "both const": (u, "cs", "cs2", "s"),
    "x constant overall": (u, "c", "y", "s"),
    "y constant overall": (u, "x", "c", "s"),
    "one subject varies": (u, "almost", "y", "s"),
    "rounding jitter x": (u, "jit", "y", "s"),
    "rounding jitter y": (u, "x", "jit", "s"),
    "categorical subj ordinary": (u, "x", "y", "cat"),
    "categorical subj const": (u, "cs", "y", "cat"),
    "string subj const": (u, "cs", "y", "str"),
    "bool x": (u, "bool", "y", "s"),
    "bool const x": (u, "bconst", "y", "s"),
    "const only after dropna": (mis, "m", "y", "s"),
    "with nan": (nan, "x", "y", "s"),
    "one row per subj": (one, "x", "y", "s"),
    "two rows in one subj": (two, "x", "y", "s"),
    "int/tuple names": (ren, 0, "a b'", ("t", 1)),
    "int/tuple const": (ren, 1, "a b'", ("t", 1)),
    "x is y": (u, "x", "x", "s"),
    "x is subject": (u, "s", "y", "s"),
    "uint x": (u.assign(x=(u.x * 10 + 50).astype("uint8")), "x", "y", "s"),
}
for k, (d, x, y, q) in C.items():
    with warnings.catch_warnings(record=True) as w:
        warnings.simplefilter("always")
        try:
            r = pg.rm_corr(data=d, x=x, y=y, subject=q).iloc[0].to_dict()
            r = {a: (float(v) if np.isscalar(v) else v) for a, v in r.items()}
        except Exception as e:
            r = f"{type(e).__name__}: {e}"[:110]
    print(f"{k}: {r} warns={sorted({i.category.__name__ for i in w})}")
