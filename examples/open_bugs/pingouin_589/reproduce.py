"""pingouin issue 589: rm_corr gives a correlation and p-value when x or y never varies within a subject.

Run with any Python that has pingouin and statsmodels. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys
import warnings

import numpy as np
import pandas as pd

import pingouin as pg

report = pd.DataFrame({"s": [1, 1, 2, 2, 3, 3], "x": [5, 5, 6, 6, 7, 7], "y": [1, 2, 1, 2, 1, 2]})
rng = np.random.default_rng(0)
longer = pd.DataFrame({"s": np.repeat([1, 2, 3, 4], 4), "x": rng.normal(size=16), "y": rng.normal(size=16)})
longer["flat"] = np.repeat([0.3, 0.7, 0.1, 0.9], 4)
almost = longer.assign(flat=longer["flat"] + ([0.5] + [0] * 15))  # varies in one subject only: defined
small = report.iloc[[0, 1, 2, 4]]  # no degrees of freedom left
named = longer.set_index("s", drop=False)  # the index has the subject column's name

ok = True
for name, data, x, y, defined in (
    ("the report", report, "x", "y", False),
    ("the report, x and y swapped", report, "y", "x", False),
    ("16 rows, y flat within subjects", longer, "x", "flat", False),
    ("16 rows, flat except in one subject", almost, "x", "flat", True),
    ("16 rows, both vary", longer, "x", "y", True),
    ("16 rows, both vary, index also named s", named, "x", "y", True),
    ("4 rows of the report", small, "x", "y", False),
):
    # By definition: the correlation after removing each subject's mean, 0/0 if one side is all zeros
    centred = data[[x, y]] - data.groupby(data["s"])[[x, y]].transform("mean")
    flat = (data.groupby(data["s"])[[x, y]].nunique() == 1).all().any()
    want = np.nan if flat else centred[x].corr(centred[y])
    assert defined != flat
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        got = pg.rm_corr(data=data, x=x, y=y, subject="s").loc["rm_corr"]
    good = np.isclose(got["r"], want, equal_nan=True) and np.isnan(got["pval"]) == flat
    ok &= bool(good)
    kinds = ", ".join(sorted({w.category.__name__ for w in caught})) or "none"
    print(
        f"{'ok  ' if good else 'FAIL'} {name}: r = {got['r']:.6f}, p = {got['pval']:.6f}, "
        f"dof = {int(got['dof'])}, expected r = {want:.6f}, warnings: {kinds}"
    )

print("pingouin from", pg.__file__, file=sys.stderr)
sys.exit(0 if ok else 1)
