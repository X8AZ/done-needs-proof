"""Print the paired t-test's outcome for more shapes of data (before and after the patch: other_inputs_*.txt)."""

import re
import warnings

import numpy as np
import pandas as pd

from bioinfokit.analys import stat

warnings.simplefilter("ignore")
rng = np.random.default_rng(0)
nan = np.nan
full = pd.DataFrame({"a": rng.normal(5, 1, 20), "b": rng.normal(4, 1, 20)})
gaps = full.mask(rng.random(full.shape) < 0.2)
whole = pd.DataFrame({"a": [5, 6, 7, 9], "b": [4, 4, 6, 6]})
cases = {
    "complete, float": full,
    "complete, integer": whole,
    "complete, two rows": full.head(2),
    "complete, constant difference": pd.DataFrame({"a": [2.0, 3, 4], "b": [1.0, 2, 3]}),
    "complete, Int64": whole.astype("Int64"),
    "complete, column diff_betw_res already there": full.assign(diff_betw_res=0),
    "gaps, float": gaps,
    "gaps, float32": gaps.astype("float32"),
    "gaps, repeated index labels": gaps.set_axis([0] * 20),
    "gaps, Int64": whole.astype("Int64").mask(np.array([[0, 0], [0, 1], [0, 0], [0, 0]], bool)),
    "gaps, None in object columns": whole.astype(object).assign(b=[4, None, 6, 6]).astype(object),
    "one complete pair": pd.DataFrame({"a": [1.0, 2, 3], "b": [0.5, nan, nan]}),
    "no complete pair": pd.DataFrame({"a": [1.0, nan, 3], "b": [nan, 1.0, nan]}),
}
for name, data in cases.items():
    test = stat()
    try:
        test.ttest(df=data, res=["a", "b"], test_type=3)
        out = "; ".join(" ".join(r) for r in re.findall(r"^(.+?) {2,}([^-\s]\S*|-\d\S*)$", test.summary, flags=re.M))
    except Exception as err:
        out = f"{type(err).__name__}: {err}"
    print(f"{name}: {out}")
