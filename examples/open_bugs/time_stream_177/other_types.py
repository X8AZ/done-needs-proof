"""Run each aggregation on other column types; print the result's type and values, or the error. For before/after diffs."""

import sys
from datetime import datetime

import polars as pl
import time_stream as ts

types = [pl.Boolean, pl.Int8, pl.UInt64, pl.Float32, pl.Float64, pl.Decimal(10, 2), pl.Duration("us"), pl.Null]
times = [datetime(2025, 1, 1, hour) for hour in range(6)]
for dtype in types:
    values = [None] * 6 if dtype == pl.Null else [0, 1, 0, 0, None, None]
    df = pl.DataFrame({"time": times, "v": pl.Series(values).cast(dtype)})
    tf = ts.TimeFrame(df, "time", resolution="PT1H", periodicity="PT1H")
    for name in ("sum", "mean", "mean_sum"):
        for method, period in (("rolling_aggregate", "PT2H"), ("aggregate", "P1D")):
            try:
                out = getattr(tf, method)(period, name, "v").df[f"{name}_v"]
                print(dtype, name, method, out.dtype, [str(x) for x in out])
            except Exception as error:
                print(dtype, name, method, type(error).__name__)
sys.exit(0)
