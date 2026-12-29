"""The reviewer's inputs, none of them in other_inputs.py. Exit 1 if one of them gives a wrong result.

python review_inputs.py     (with apollon importable)
"""

import sys
import warnings

import numpy as np
import scipy.signal as scs
from apollon.signal import filter as flt

warnings.simplefilter("ignore")
np.seterr(all="ignore")
bpf = flt.bandpass_filter
rng = np.random.default_rng(7)
x = rng.normal(size=48000)
n_ok = n_all = 0


def check(name, test):
    global n_ok, n_all
    n_all += 1
    try:
        ok = bool(test())
    except Exception as exc:
        ok, name = False, f"{name} ({type(exc).__name__})"
    n_ok += ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}")


def reference(inp, fps, low, high):
    """The filter designed from zeros and poles, which avoids the polynomials."""
    zpk = scs.butter(4, (low, high), "bandpass", fs=fps, output="zpk")
    return scs.sosfilt(scs.zpk2sos(*zpk), inp, axis=0)


def tone(frq, seconds=2, fps=44100):
    return np.sin(2 * np.pi * frq * np.arange(seconds * fps) / fps)


def silent_channel():
    inp = np.c_[rng.normal(size=(48000, 5)), np.zeros(48000)]
    return (bpf(inp, 48000, 20, 60)[:, 5] == 0).all()


def three_dims():
    inp = rng.normal(size=(4000, 3, 2))
    return np.allclose(bpf(inp, 44100, 300, 3400)[:, 2, 1], bpf(inp[:, 2, 1], 44100, 300, 3400))


def strided():
    inp = np.asfortranarray(x.reshape(-1, 2))[::2]
    return np.allclose(bpf(inp, 44100, 300, 3400)[:, 1], bpf(inp[:, 1].copy(), 44100, 300, 3400))


def input_kept():
    inp = x.copy()
    bpf(inp, 44100, 300, 3400)
    return (inp == x).all()


def nan_is_causal():
    inp = x.copy()
    inp[100] = np.nan
    res = bpf(inp, 44100, 300, 3400)
    return np.isfinite(res[:100]).all() and np.isnan(res[100:]).all()


def impulse_decays():
    inp = np.zeros(88200)
    inp[0] = 1
    return np.abs(bpf(inp, 44100, 20, 60)[-1000:]).max() < 1e-12


def old_good_band():
    old = scs.lfilter(*scs.butter(4, (1000 / 22050, 3000 / 22050), "bandpass"), x)
    return np.abs(bpf(x, 44100, 1000, 3000) - old).max() < 1e-8


check("cut-offs 27.5 and 55.5 Hz at 48 kHz", lambda: np.allclose(bpf(x, 48000, 27.5, 55.5), reference(x, 48000, 27.5, 55.5)))
check("5-15 Hz at 192 kHz stays below 1", lambda: np.abs(bpf(np.tile(x, 8), 192000, 5, 15)).max() < 1)
check("6 channels, the silent one stays silent", silent_channel)
check("3-D input, each column as if alone", three_dims)
check("Fortran-ordered, strided input", strided)
check("the input array is not changed", input_kept)
check("a NaN does not reach earlier samples", nan_is_causal)
check("constant input is removed, 20-60 Hz", lambda: np.abs(bpf(np.full(176400, 1000.0), 44100, 20, 60)[-100:]).max() < 1e-6)
check("the impulse response decays, 20-60 Hz", impulse_decays)
check("1000-3000 Hz, where the old filter was fine: same result", old_good_band)
check("a 1 kHz tone is removed, 20-60 Hz", lambda: np.abs(bpf(tone(1000), 44100, 20, 60)[44100:]).max() < 1e-4)
check("a 2 Hz tone is removed, 20-60 Hz", lambda: np.abs(bpf(tone(2, 4), 44100, 20, 60)[132300:]).max() < 1e-2)
print(f"right: {n_ok} of {n_all}")
sys.exit(0 if n_ok == n_all else 1)
