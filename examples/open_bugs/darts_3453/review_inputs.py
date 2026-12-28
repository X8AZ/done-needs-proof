"""A second agent's extra inputs: each expected value was worked out by hand from "mean error divided by scale".

Run by `check_patch.py review_inputs.py`. Exit 0 = every line agrees, exit 1 = some do not.
"""

import logging
import sys
import warnings

import numpy as np
import pandas as pd

import darts
from darts import TimeSeries
from darts.metrics import marre, mase, msse, rmsse
from darts.models import NaiveSeasonal
from darts.utils.likelihood_models.base import quantile_names

logging.disable(logging.CRITICAL)
warnings.simplefilter("ignore", RuntimeWarning)
nan = np.nan
n_lines = n_wrong = 0


def check(name, f, want):
    global n_lines, n_wrong
    try:
        got = np.atleast_1d(np.asarray(f(), float)).round(9)
    except ValueError as err:
        got = f"ValueError: {str(err)[:70]}"
    if isinstance(want, str) or isinstance(got, str):
        good = isinstance(want, str) and isinstance(got, str) and want in got
    else:
        good = np.array_equal(got, np.round(np.atleast_1d(want).astype(float), 9), equal_nan=True)
        got = got.tolist()
    n_lines += 1
    n_wrong += not good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {got}, expected {want}")


def ts(x, dtype=float):
    return TimeSeries.from_values(np.array(x, dtype))


flat = ts([2.0] * 8)
hist, actual = flat[:4], flat[4:]
part = ts([2, 5, 5, 5]).shift(4)
rising = ts(np.arange(8.0) * 2)
near = rising[4:].with_values(np.array([[8.0], [11], [12], [17]]))  # errors 0 1 0 3, scale 2

# 1. a list of series, one with a zero scale, on two workers, then averaged over the series
for f, value in ((mase, 0.5), (msse, 0.625)):
    lists = ([actual, rising[4:]], [part, near], [hist, rising[:4]])
    check(f"1 list, two workers, {f.__name__}", lambda: f(*lists, n_jobs=2), [nan, value])
    check(f"1 list, averaged, {f.__name__}", lambda: f(*lists, series_reduction=np.nanmean), value)

# 2. a forecast stored as quantile components: only x at 0.9 and y at 0.1 are wrong
qs = [0.1, 0.5, 0.9]
flat2 = TimeSeries.from_values(np.full((8, 2), 2.0), columns=["x", "y"])
v = np.full((4, 6), 2.0)
v[1:, 2], v[2, 3] = 7, 0
names = [n for c in ("x", "y") for n in quantile_names(qs, c)]
qpred = TimeSeries.from_times_and_values(flat2[4:].time_index, v, columns=names)
kw = {"q": (np.array(qs), qpred.components), "component_reduction": None}
for f in (mase, msse):
    check(f"2 quantile components, {f.__name__}", lambda: f(flat2[4:], qpred, flat2[:4], **kw), [1, 1, nan, nan, 1, 1])
check("2 quantile components, marre", lambda: marre(flat2[4:], qpred, **kw), [0, 0, nan, nan, 0, 0])

# 3. a forecast longer than the actual series
longer = ts([5, 2, 5, 5, 9, 9]).shift(4)
check("3 partial overlap, mase", lambda: mase(actual, longer, hist), nan)
check("3 partial overlap, marre", lambda: marre(actual, longer), nan)

# 4. monthly dates, season of 3, an insample series that runs past the start of the forecast
monthly = TimeSeries.from_times_and_values(pd.date_range("2024", periods=12, freq="MS"), np.tile([1.0, 5, 9], 4))
wrong_last = monthly[9:].with_values(np.array([[1.0], [5], [10]]))
for f in (mase, msse):
    check(f"4 monthly, m=3, {f.__name__}", lambda: f(monthly[9:], wrong_last, monthly, m=3), nan)

# 5. float32
f32 = ts([0.1] * 8, np.float32)
f32_pred = f32[4:].with_values(np.array([[0.1], [0.1], [0.1], [0.3]], np.float32))
check("5 float32, mase", lambda: mase(f32[4:], f32_pred, f32[:4]), nan)
check("5 float32, marre", lambda: marre(f32[4:], f32_pred), nan)

# 6. an infinite forecast at one step; missing values where the rest is exact
inf = actual.with_values(np.array([[2.0], [np.inf], [2], [2]]))
gap = actual.with_values(np.array([[2.0], [nan], [2], [2]]))
check("6 infinite step, mase", lambda: mase(actual, inf, hist), nan)
check("6 infinite step, marre", lambda: marre(actual, inf), nan)
check("6 missing step, rest exact, mase", lambda: mase(actual, gap, hist), 1)
check("6 missing step, rest exact, marre", lambda: marre(actual, gap), 0)

# 7. a horizon of one step, where the MARRE range is always zero
check("7 one step, exact, marre", lambda: marre(actual[:1], actual[:1]), 0)
check("7 one step, wrong, marre", lambda: marre(actual[:1], actual[:1] + 1), nan)

# 8. zero_division="raise" still raises
for f in (mase, msse):
    check(f"8 raise, {f.__name__}", lambda: f(actual, part, hist, zero_division="raise"), "periodical signals")
check("8 raise, marre", lambda: marre(actual, part, zero_division="raise"), "denominator is zero")


# 9. gridsearch: NaiveSeasonal(K=1) is exact on the validation series, K=2 at only half of the steps
def best(series, metric, ks, **kwargs):
    _, params, score = NaiveSeasonal.gridsearch({"K": ks}, series, metric=metric, **kwargs)
    return params["K"], score


train, val = ts([3, 3, 3, 3, 3, 5, 3]), ts([3] * 4).shift(7)
check("9 gridsearch, marre, chosen K and score", lambda: best(train, marre, [2, 1], val_series=val), [1, 0])
check("9 gridsearch, marre, no exact K", lambda: best(train, marre, [2, 3], val_series=val), "resulted in a NaN")

# 10. backtest: the first window is exact, the second is wrong at its last step
steps = ts([3] * 17 + [8])
kw = {"start": 12, "forecast_horizon": 3, "stride": 3}
for f in (mase, msse, rmsse):
    check(
        f"10 backtest, per window, {f.__name__}",
        lambda: NaiveSeasonal(1).backtest(steps, metric=f, reduction=None, **kw),
        [1, nan],
    )
    check(f"10 backtest, default mean, {f.__name__}", lambda: NaiveSeasonal(1).backtest(steps, metric=f, **kw), 1)

print(f"{n_wrong} of {n_lines} wrong")
print("darts from", darts.__file__)
sys.exit(1 if n_wrong else 0)
