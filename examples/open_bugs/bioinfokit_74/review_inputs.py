"""The reviewer's inputs, none of them in other_inputs.py (before and after the patch: review_inputs_*.txt).

Ends with 1000 random frames compared with scipy.stats.ttest_rel(..., nan_policy="omit").
"""

import re
import warnings

import numpy as np
import pandas as pd
from scipy.stats import ttest_rel

from bioinfokit.analys import stat

warnings.simplefilter("ignore")
nan, inf = np.nan, np.inf


def table(test):
    return dict(re.findall(r"^(\S.*?) {2,}([^-\s]\S*|-\d\S*|-inf)$", test.summary, flags=re.M))


base = pd.DataFrame({"a": [5.0, 6, 7, 9, nan, 3], "b": [4.0, 4, nan, 6, 1, 3.5]})
rng = np.random.default_rng(1)
big = pd.DataFrame({"a": rng.normal(0.01, 1, 200000), "b": 0.0}).mask(rng.random((200000, 2)) < 0.3)
cases = {
    "constant difference, gap": (pd.DataFrame({"a": [2.0, 3, 4, nan], "b": [1.0, 2, 3, 9]}), {}),
    "zero difference, gap": (pd.DataFrame({"a": [2.0, 3, 4, nan], "b": [2.0, 3, 4, 9]}), {}),
    "inf in one column, gap": (base.replace(9, inf), {}),
    "inf in both columns of one row": (pd.DataFrame({"a": [1.0, 2, 4, inf], "b": [0.0, 1.5, 2, inf]}), {}),
    "columns in the other order": (base[["b", "a"]], {}),
    "res in the other order, as a tuple": (base, {"res": ("b", "a")}),
    "integer column names": (base.set_axis([0, 1], axis=1), {"res": [0, 1]}),
    "Float64 with NA": (base.astype("Float64"), {}),
    "sparse columns, gaps": (base.astype(pd.SparseDtype(float)), {}),
    "sparse columns, complete": (base.dropna().astype(pd.SparseDtype(float)), {}),
    "object columns, NaN gaps": (base.astype(object), {}),
    "date index": (base.set_axis(pd.date_range("2024", periods=6)), {}),
    "two rows, one complete": (base.iloc[[0, 2]], {}),
    "five rows, two complete": (pd.DataFrame({"a": [1.0, 2, nan, 3, nan], "b": [0.0, 3, 1, nan, nan]}), {}),
    "one column all missing": (base.assign(b=nan), {}),
    "alpha 0.01": (base, {"alpha": 0.01}),
    "alpha 0": (base, {"alpha": 0}),
    "alpha 1": (base, {"alpha": 1}),
    "a third column": (base.assign(z=1), {}),
    "200000 rows, half incomplete": (big, {}),
}
for name, (data, options) in cases.items():
    test, copy = stat(), data.copy()
    try:
        test.ttest(df=data, test_type=3, **{"res": ["a", "b"], **options})
        out = "; ".join(f"{k} {v}" for k, v in table(test).items())
        out += "; .result " + " ".join(f"{x:.12g}" for x in test.result)
    except Exception as err:
        out = f"{type(err).__name__}: {err}"
    print(f"{name}: {out}" + ("" if data.equals(copy) else "; THE CALLER'S FRAME CHANGED"))

compared = differ = 0
while compared < 1000:
    shape = (rng.integers(4, 40), 2)
    data = pd.DataFrame(rng.normal(size=shape), columns=["a", "b"]).mask(rng.random(shape) < rng.uniform(0, 0.5))
    if len(data.dropna()) < 2:
        continue
    alpha, test = rng.uniform(0.001, 0.5), stat()
    test.ttest(df=data, res=["a", "b"], test_type=3, alpha=alpha)
    row = {k.split()[0]: float(v) for k, v in table(test).items()}
    ref = ttest_rel(data["a"], data["b"], nan_policy="omit")
    want = (len(data.dropna()), ref.df, ref.statistic, ref.pvalue, *ref.confidence_interval(1 - alpha))
    got = (row["Sample"], row["Df"], test.result[1], test.result[3], row["Lower"], row["Upper"])
    compared += 1
    differ += not np.allclose(got, want, rtol=1e-4)
print(f"random frames that differ from scipy: {differ} of {compared}")
