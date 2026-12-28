"""sktime/sktime issue 12582: the Macroeconomic dataset says it has 14 dimensions but returns 12 columns.

First the report's check, then the same comparison for every other forecasting dataset that needs no download.
Exit 0 = the tag is right, 1 = it is not.
"""

import sys

import pandas as pd
import sktime
from sktime.datasets import forecasting

ok = True
for name in (
    "Macroeconomic",
    "Airline",
    "HierarchicalSalesToydata",
    "Longley",
    "Lynx",
    "PBS",
    "ShampooSales",
    "USChange",
):
    cls = getattr(forecasting, name)
    for params in cls.get_test_params() if isinstance(cls.get_test_params(), list) else [cls.get_test_params()]:
        dataset = cls(**params)
        y = dataset.load("y")
        columns = 1 if isinstance(y, pd.Series) else y.shape[1]
        tag = dataset.get_tag("n_dimensions")
        ok &= tag == columns
        print(f"{'ok  ' if tag == columns else 'FAIL'} {name}({params or ''}): n_dimensions tag {tag}, columns {columns}")

# Why 12: the source table has 14 columns, and the loader turns two of them into the time index.
import statsmodels.api as sm  # noqa: E402

source = list(sm.datasets.macrodata.load_pandas().data.columns)
loaded = list(forecasting.Macroeconomic().load("y").columns)
print(f"note statsmodels table: {len(source)} columns; not in y: {[c for c in source if c not in loaded]}")

print("sktime from", sktime.__file__)
sys.exit(0 if ok else 1)
