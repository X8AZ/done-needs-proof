"""The report's example. Exit 1 if (n, 1) input is not filtered along time or the 20-60 Hz band blows up.

python reproduce.py     (with apollon importable)
"""

import sys

import numpy as np
from apollon.signal import filter as flt
from scipy.signal import butter

fps = 44100
x = np.random.default_rng(0).normal(size=(fps, 1))

b, _ = butter(4, (100 / (fps / 2), 1000 / (fps / 2)), btype="bandpass")
y = flt.bandpass_filter(x, fps, 100, 1000)
only_scaled = np.allclose(y, b[0] * x, atol=1e-12)
as_1d = np.allclose(y[:, 0], flt.bandpass_filter(x[:, 0], fps, 100, 1000), atol=1e-12)
ok_axis = as_1d and not only_scaled
print(f"{'ok  ' if ok_axis else 'FAIL'} (n, 1) noise, 100-1000 Hz: only multiplied by b[0]: {only_scaled}; "
      f"same as the 1-D result: {as_1d}")

y = flt.bandpass_filter(x[:, 0], fps, 20, 60)
peak = np.abs(y).max()
ok_low = bool(peak < 1)
print(f"{'ok  ' if ok_low else 'FAIL'} 1-D noise, 20-60 Hz: largest output {peak:.2g} after 1 s")

tone = np.sin(2 * np.pi * 40 * np.arange(2 * fps) / fps)
gain = np.abs(flt.bandpass_filter(tone, fps, 20, 60)[fps:]).max()
ok_tone = bool(abs(gain - 1) < 0.01)
print(f"{'ok  ' if ok_tone else 'FAIL'} 40 Hz tone, 20-60 Hz: gain {gain:.3g}")

sys.exit(0 if ok_axis and ok_low and ok_tone else 1)
