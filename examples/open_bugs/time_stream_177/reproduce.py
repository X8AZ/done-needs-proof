"""The report's example, plus the same check on the mean and a seven-value case. Exit 1 if a dry window is not 0."""

import sys
from datetime import datetime, timedelta

import numpy as np
import polars as pl
import time_stream as ts

failed = False


def check(label, bad, detail):
    global failed
    failed |= bool(bad)
    print(f"{'FAIL' if bad else 'ok  '} {label}: {detail}")


# A year of 15-minute rainfall, with the last three days dry
rng = np.random.default_rng(1)
n = 96 * 365
rain = np.where(rng.random(n) < 0.1, rng.gamma(0.8, 0.5, n), 0.0).round(2)
rain[-96 * 3 :] = 0.0
start = datetime(2024, 1, 1)
times = pl.datetime_range(start, start + timedelta(minutes=15 * (n - 1)), "15m", eager=True)
tf = ts.TimeFrame(pl.DataFrame({"time": times, "rainfall": rain}), "time", resolution="PT15M")
for name in ("sum", "mean", "mean_sum"):
    values = tf.rolling_aggregate("PT24H", name, "rainfall").df[f"{name}_rainfall"]
    negative, last_day = (values < 0).sum(), values.tail(96).max()
    check(f"24-hour {name}", negative or last_day != 0, f"{negative} negative, maximum over the last dry day {last_day}")

values = [1.3, 2.1, 0.6, 0.0, 0.0, 0.0, 0.0]
df = pl.DataFrame({"time": [datetime(2025, 1, 1, hour) for hour in range(7)], "rainfall": values})
total = ts.TimeFrame(df, "time", resolution="PT1H", periodicity="PT1H").rolling_aggregate("PT3H", "sum", "rainfall").df
last = total["sum_rainfall"].to_list()[-1]
check(f"3-hour sum of {values}, last window", last != 0, last)

sys.exit(failed)
