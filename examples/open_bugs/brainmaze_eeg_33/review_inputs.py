"""Inputs tried by the reviewing agent, which did not write the patch. Run by: python check_patch.py review_inputs.py

"ok"/"FAIL" compares with the behaviour the issue asks for. "note" lines are inputs the patch does not settle; they are
printed for information and do not count.
"""

import sys
import warnings
from fractions import Fraction

import brainmaze_eeg
import numpy as np
from brainmaze_eeg.preprocessing import channel_data_rate_thresholding as thresholding

warnings.simplefilter("ignore")
ok = True


def attempt(call):
    try:
        return call()
    except Exception as error:
        return type(error).__name__


def check(name, call, expected):
    global ok
    value = attempt(call)
    ok &= value == expected
    print(f"{'ok  ' if value == expected else 'FAIL'} {name}: {value}, expected {expected}")


def channel(k, n=10, dtype=float):
    x = np.full((1, n), np.nan, dtype=dtype)
    x[0, :k] = 1
    return x


def dropped(x, *threshold):
    return bool(np.isnan(thresholding(x, *threshold)).all())


def nans_in_input_after(x, threshold):
    thresholding(x, threshold)
    return int(np.isnan(x).sum())


def read_only():
    x = channel(1)
    x.flags.writeable = False
    return dropped(x, 0.5)


def strided_view():
    recording = np.ones((3, 20))
    recording[1, 2:] = np.nan  # 18 NaNs
    return nans_in_input_after(recording[:, ::2], 0.5), int(np.isnan(recording).sum())


def shares_memory():
    x = np.ones((1, 10))
    return np.shares_memory(x, thresholding(x))


check("1D, 8 of 10 valid, 0.8: dropped", lambda: dropped(channel(8)[0], 0.8), False)
check("1D, 7 of 10 valid, 0.8: NaNs in the input afterwards", lambda: nans_in_input_after(channel(7)[0], 0.8), 3)
check("read-only input, below: dropped", read_only, True)
check("float32, 8 of 10 valid, 0.8: dropped", lambda: dropped(channel(8, dtype="f4"), 0.8), False)
check("float32: type of the result", lambda: str(thresholding(channel(8, dtype="f4"), 0.8).dtype), "float32")
check("threshold 0, 1 of 10 valid: dropped", lambda: dropped(channel(1), 0), False)
check("infinity counts as valid, 1 of 10, 0.1: dropped", lambda: dropped(np.array([[np.inf] + [np.nan] * 9]), 0.1), False)
check("view of every second sample: NaNs in (view, recording) afterwards", strided_view, (9, 18))
check("Fortran-ordered, 8 and 7 of 10, 0.8: NaNs per channel",
      lambda: np.isnan(thresholding(np.asfortranarray(np.vstack([channel(8), channel(7)])), 0.8)).sum(1).tolist(), [2, 10])
check("nothing dropped: result shares memory with the input", shares_memory, False)
check("no samples: shape", lambda: thresholding(np.empty((2, 0))).shape, (2, 0))
check("no channels: shape", lambda: thresholding(np.empty((0, 10))).shape, (0, 10))
check("3D input", lambda: thresholding(np.ones((1, 2, 3))), "ValueError")

wrong = total = issue_line = 0
for n in (7500, 15000, 60000, 150000):  # 30 s at 250 and 500 Hz, 2 and 5 min at 500 Hz
    for percent in range(1, 100):
        k = n * percent // 100
        x = np.vstack([channel(k, n), channel(k - 1, n), channel(k + 1, n)])
        issue_line += bool((1 - np.isnan(x[:1]).sum(axis=1) / n)[0] < percent / 100)
        wrong += np.isnan(thresholding(x, percent / 100)).all(1).tolist() != [False, True, False]
        total += 1
check(f"recording lengths, 1 to 99 percent, at/below/above: wrong of {total}", lambda: wrong, 0)

rng = np.random.default_rng(0)
wrong = 0
for _ in range(2000):
    n, channels = int(rng.integers(1, 400)), int(rng.integers(1, 6))
    x = rng.normal(size=(channels, n))
    x[rng.random((channels, n)) < rng.random((channels, 1))] = np.nan
    threshold = float(rng.random())
    given, expected = x.copy(), x.copy()
    for row in expected:
        if Fraction(int((~np.isnan(row)).sum()), n) < Fraction(threshold):
            row[:] = np.nan
    out = thresholding(given, threshold)
    wrong += not (np.array_equal(out, expected, equal_nan=True) and np.array_equal(given, x, equal_nan=True))
check("random arrays against exact fractions, result and input: wrong of 2000", lambda: wrong, 0)

print("note the line proposed in the issue, (1 - NaN fraction) < threshold, drops 1 of 10 valid at 0.1:",
      bool((1 - np.isnan(channel(1)).sum(axis=1) / 10)[0] < 0.1))
print(f"note the same line, recording lengths, channels exactly at the threshold it drops: {issue_line} of {total}")
print("note whole-number (int) array, nothing to drop:", attempt(lambda: thresholding(np.ones((2, 10), int)).shape))
print("note threshold np.float32(0.8), 8 of 10 valid: dropped:", attempt(lambda: dropped(channel(8), np.float32(0.8))))
print("note threshold 0.1 + 0.2, 3 of 10 valid: dropped:", attempt(lambda: dropped(channel(3), 0.1 + 0.2)))
print("brainmaze_eeg from", brainmaze_eeg.__file__)
sys.exit(0 if ok else 1)
