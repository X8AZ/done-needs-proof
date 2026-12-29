"""Rolling sum, mean and mean_sum on other data, against math.fsum of each window. Exit 1 if a window of zeros is not 0.

Each row of output is one data set, over the three functions and the trailing and leading alignments.
"""

import math
import sys
from datetime import datetime, timedelta

import numpy as np
import polars as pl
import time_stream as ts

N, W = 5000, 96
times = pl.datetime_range(datetime(2024, 1, 1), datetime(2024, 1, 1) + timedelta(minutes=15 * (N - 1)), "15m", eager=True)
rng = np.random.default_rng(2)
wet = rng.random(N) < 0.02
gaps = rng.random(N) < 0.3
rain = np.where(wet, rng.gamma(0.8, 0.5, N).round(2), 0.0)
signed = np.where(wet, rng.normal(size=N), 0.0)
data = {
    "rain": pl.Series(rain),
    "rain, 32-bit": pl.Series(rain, dtype=pl.Float32),
    "rain, 30% null": pl.Series([None if gap else x for gap, x in zip(gaps, rain)]),
    "positive and negative": pl.Series(signed),
    "rain, two NaN": pl.Series([math.nan if i in (1000, 3000) else x for i, x in enumerate(rain)]),
    "1e-6 to 1e6": pl.Series(np.where(wet, 10.0 ** rng.uniform(-6, 6, N), 0.0)),
    "whole numbers": pl.Series(np.where(wet, 3, 0)),
    "1e-20 to 1e20": pl.Series(np.where(wet, 10.0 ** rng.uniform(-20, 20, N), 0.0)),
}

failed = False
for label, column in data.items():
    tf = ts.TimeFrame(pl.DataFrame({"time": times, "v": column}), "time", resolution="PT15M")
    zeros = wrong = negative = lost = 0
    error = 0.0
    for alignment in ("trailing", "leading"):
        windows = []
        for i in range(N):
            part = column[max(0, i - W + 1) : i + 1] if alignment == "trailing" else column[i : i + W]
            windows.append(part.drop_nulls().to_list())
        for name in ("sum", "mean", "mean_sum"):
            result = tf.rolling_aggregate("PT24H", name, "v", alignment=alignment).df[f"{name}_v"].to_list()
            for window, got in zip(windows, result, strict=True):
                if not window or any(map(math.isnan, window)):
                    # No values must give null, a NaN must give NaN
                    lost += got is not None if not window else not (got is not None and math.isnan(got))
                    continue
                exact = math.fsum(window) * {"sum": 1, "mean": 1 / len(window), "mean_sum": W / len(window)}[name]
                if not any(window):
                    zeros += 1
                    wrong += got != 0
                else:
                    negative += min(window) >= 0 and got < 0
                    error = max(error, abs(got - exact))
    failed |= wrong > 0 or lost > 0
    print(
        f"{label}: {wrong} of {zeros} windows of zeros not 0; other windows: {negative} negative without a negative "
        f"value, largest error {error:.1e}; null or NaN lost: {lost}"
    )

sys.exit(failed)
