"""A wider check: every count of valid samples in channels of 10, 100 and 1000 samples.

Each count k of n is tried at the threshold k/n written as a decimal (so the channel is exactly at it), with one valid
sample fewer (just below) and one more (just above). The expected answer comes from the integers k, not from the function.
Also counts how many of the exact cases the shorter fix, 1 - NaN fraction < threshold, would still drop.
"""

import sys

import brainmaze_eeg
import numpy as np
from brainmaze_eeg.preprocessing import channel_data_rate_thresholding

wrong = {"exactly at": 0, "one sample below": 0, "one sample above": 0}
total = dict.fromkeys(wrong, 0)
changed_input = values_changed = shorter_fix_wrong = 0

for n in (10, 100, 1000):
    for k in range(1, n):
        threshold = float(f"{k / n:.3f}")
        x = np.full((3, n), np.nan)
        valid = {"exactly at": k, "one sample below": k - 1, "one sample above": k + 1}
        for row, n_valid in zip(x, valid.values()):
            row[:n_valid] = np.arange(n_valid)
        given = x.copy()
        out = channel_data_rate_thresholding(given, threshold)
        changed_input += not np.array_equal(given, x, equal_nan=True)
        for row, (name, n_valid) in enumerate(valid.items()):
            total[name] += 1
            is_dropped = bool(np.isnan(out[row]).all())
            wrong[name] += is_dropped != (n_valid < k)
            values_changed += not is_dropped and not np.array_equal(out[row], x[row], equal_nan=True)
        shorter_fix_wrong += 1 - np.isnan(x[0]).sum() / n < threshold

for name in wrong:
    print(f"{name} the threshold: {wrong[name]} of {total[name]} wrong")
print(f"calls that changed the caller's array: {changed_input} of {total['exactly at']}")
print(f"channels kept with changed values: {values_changed}")
print(f"(exact cases the shorter fix, 1 - NaN fraction < threshold, would drop: {shorter_fix_wrong})")
print("brainmaze_eeg from", brainmaze_eeg.__file__)
sys.exit(1 if any(wrong.values()) or changed_input or values_changed else 0)
