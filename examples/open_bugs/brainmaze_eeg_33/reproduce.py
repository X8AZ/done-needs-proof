"""bnelair/brainmaze-eeg issue 33: channel_data_rate_thresholding drops a channel exactly at the threshold and
writes NaNs into the caller's array.

The report's two cases, then the same boundary at the function's default threshold, 0.1, and a channel with nothing
missing at threshold 1.0. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import brainmaze_eeg
import numpy as np
from brainmaze_eeg.preprocessing import channel_data_rate_thresholding


def channel(n_valid, n=10):
    """One channel of n samples, the first n - n_valid of them NaN."""
    x = np.ones((1, n))
    x[0, : n - n_valid] = np.nan
    return x


def dropped(x, *threshold):
    return bool(np.isnan(channel_data_rate_thresholding(x.copy(), *threshold)).all())


x = channel(8)
before = x.copy()
channel_data_rate_thresholding(x, 0.8)
low = channel(7)
low_before = low.copy()
channel_data_rate_thresholding(low, 0.8)

checks = [
    ("report: 8 of 10 valid, threshold 0.8: dropped", dropped(channel(8), 0.8), False),
    ("report: the caller's array is unchanged", np.array_equal(before, x, equal_nan=True), True),
    ("7 of 10 valid, threshold 0.8: dropped", dropped(channel(7), 0.8), True),
    ("the same, the caller's array is unchanged", np.array_equal(low_before, low, equal_nan=True), True),
    ("1 of 10 valid, default threshold (0.1): dropped", dropped(channel(1)), False),
    ("10 of 10 valid, threshold 1.0: dropped", dropped(channel(10), 1.0), False),
]

ok = True
for name, value, expected in checks:
    good = value == expected
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {value}, expected {expected}")

print("brainmaze_eeg from", brainmaze_eeg.__file__)
sys.exit(0 if ok else 1)
