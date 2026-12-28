"""Wider check of bandpass_filter. Exit 1 if a measured response is not the Butterworth formula's.

python other_inputs.py     (with apollon importable)
"""

import sys
import warnings

import numpy as np
from apollon.signal import filter as flt

warnings.simplefilter("ignore")
np.seterr(all="ignore")


def formula(frqs, fps, low, high, order):
    """Magnitude of the bandpass from the textbook formula, without scipy: bilinear transform with prewarping."""
    w, wl, wh = (np.tan(np.pi * np.asarray(f) / fps) for f in (frqs, low, high))
    return 1 / np.sqrt(1 + ((w**2 - wl * wh) / (w * (wh - wl))) ** (2 * order))


bad = 0
n_all = 0
worst = 0.0
old_ok = []
for fps in (8000, 44100, 96000):
    impulse = np.zeros(4 * fps)
    impulse[0] = 1
    for low, high in ((10, 30), (20, 60), (50, 150), (100, 1000), (300, 3400), (1000, 3000)):
        for order in (1, 2, 4, 6, 8):
            res = np.abs(np.fft.rfft(flt.bandpass_filter(impulse, fps, low, high, order)))[1:-1]
            frqs = np.fft.rfftfreq(impulse.size, 1 / fps)[1:-1]
            err = np.abs(res - formula(frqs, fps, low, high, order)).max()
            n_all += 1
            good = bool(err < 1e-3)  # False for nan
            bad += not good
            worst = max(worst, err) if good else worst
print(f"response within 0.001 of the formula: {n_all - bad} of {n_all} settings; largest error among them {worst:.1g}")

rng = np.random.default_rng(1)
x = rng.normal(size=20000)


def r(v, low=300, high=3400):
    return flt.bandpass_filter(v, 44100, low, high)


print(f"note 1-D samples, 300-3400 Hz: {r(x)[[10, 100, 19999]].round(9).tolist()}")
for name, v in (("float32", x.astype("f4")), ("int16", (x * 1000).astype("i2")), ("list", x.tolist()),
                ("empty", x[:0]), ("one sample", x[:1]), ("complex", x + 1j), ("(2, n)", x.reshape(2, -1)),
                ("(n, 2)", x.reshape(-1, 2)), ("scalar", 1.0)):
    try:
        y = r(v)
        print(f"note {name}: {y.dtype} {y.shape}")
    except Exception as exc:
        print(f"note {name}: {type(exc).__name__}: {exc}")
for band in ((0, 100), (100, 22050), (1000, 100)):
    try:
        print(f"note band {band}: finite {np.isfinite(r(x, *band)).all()}")
    except Exception as exc:
        print(f"note band {band}: {type(exc).__name__}: {exc}")
sys.exit(1 if bad else 0)
