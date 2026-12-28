"""bioinfokit issue 74: the paired t-test counts incomplete pairs, so df and the confidence interval are wrong.

Run with any Python that has bioinfokit. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import re
import sys

import numpy as np
import pandas as pd
from scipy.stats import ttest_rel

import bioinfokit.analys as analys

pre = np.arange(10.0, 22.0)
diff = np.array([1.0, 1.0, 1.0, 0.0, 0.0, 0.0] + [np.nan] * 6)
report = pd.DataFrame({"pre": pre, "post": pre - diff})
both = report.assign(post=pre - np.tile([2.0, -1.0, 0.5], 4))
both.loc[[0, 3], "pre"] = np.nan
both.loc[[3, 7], "post"] = np.nan

ok = True
for name, data, alpha in (
    ("the report", report, 0.05),
    ("the report, 90% interval", report, 0.1),
    ("gaps in both columns", both, 0.05),
    ("the report, complete pairs only", report.dropna(), 0.05),
):
    test = analys.stat()
    test.ttest(df=data.copy(), res=["pre", "post"], test_type=3, alpha=alpha)
    # the printed table is the only place that gives n, df and the interval
    rows = dict(re.findall(r"^(.+?) {2,}(\S+)$", test.summary, flags=re.M))
    low, high = (float(v) for k, v in rows.items() if k.startswith(("Lower", "Upper")))
    got = (int(rows["Sample size"]), int(rows["Df"]), float(rows["p value (two-tail)"]), low, high)
    ref = ttest_rel(data["pre"], data["post"], nan_policy="omit")
    want = (len(data.dropna()), ref.df, ref.pvalue, *ref.confidence_interval(1 - alpha))
    good = np.allclose(got, want, rtol=1e-4)
    ok &= good
    show = "n = {}, df = {}, p = {:.4f}, interval {:.4f} to {:.4f}".format
    print(f"{'ok  ' if good else 'FAIL'} {name}: {show(*got)}" + ("" if good else f"; scipy: {show(*want)}"))

print("bioinfokit from", analys.__file__, file=sys.stderr)
sys.exit(0 if ok else 1)
