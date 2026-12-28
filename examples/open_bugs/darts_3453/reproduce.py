"""darts issue 3453: with a zero denominator, MASE, MSSE and MARRE give a perfect score to a forecast that is exact at
only one time step.

Run with any Python that has darts. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import logging
import sys

import numpy as np

import darts
from darts import TimeSeries
from darts.metrics import mae, marre, mase, msse, rmsse

logging.disable(logging.WARNING)
nan = np.nan
ok = True


def check(name, got, want):
    global ok
    got = np.atleast_1d(got).round(9)
    good = np.array_equal(got, np.atleast_1d(want).astype(float), equal_nan=True)
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {got.tolist()}, expected {np.atleast_1d(want).tolist()}")


# the reporter's example: a constant series, 4 steps to learn from and 4 steps to forecast
s = TimeSeries.from_values(np.full(8, 2.0))
hist, actual = s[:4], s[4:]
for values, perfect in (([2] * 4, True), ([3] * 4, False), ([2, 1002, 1002, 1002], False)):
    pred = TimeSeries.from_values(np.array(values, float)).shift(4)
    name = f"the report, forecast {values}, MAE {mae(actual, pred):g}"
    for f, score in ((mase, 1), (msse, 1), (rmsse, 1)):
        got = f(actual, pred, insample=hist, component_reduction=None)
        check(f"{name}, {f.__name__.upper()}", got, score if perfect else nan)
    check(f"{name}, MARRE", marre(actual, pred, component_reduction=None), 0 if perfect else nan)

# a perfectly seasonal series, with the matching season length
season = TimeSeries.from_values(np.tile([1.0, 5.0], 4))
pred = TimeSeries.from_values(np.array([1.0, 5.0, 1.0, 9.0])).shift(4)
for f in (mase, msse, rmsse):
    check(f"seasonal series, last step wrong by 4, {f.__name__.upper()}", f(season[4:], pred, season[:4], m=2), nan)

# a denominator that is not zero: the values must not move
rising = TimeSeries.from_values(np.arange(8.0) * 2)
pred = rising[4:].with_values(np.array([8.0, 11.0, 12.0, 17.0]).reshape(-1, 1))
check("rising series, errors 0 1 0 3, MASE", mase(rising[4:], pred, rising[:4]), 1 / 2)
check("rising series, errors 0 1 0 3, MSSE", msse(rising[4:], pred, rising[:4]), 2.5 / 4)
check("rising series, errors 0 1 0 3, MARRE", marre(rising[4:], pred), round(100 / 6, 9))

print("darts from", darts.__file__)
sys.exit(0 if ok else 1)
