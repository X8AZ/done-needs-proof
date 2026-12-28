"""timemachines #144: does wald() count finite numpy scalars as observations?

Exit 0 if every case is right, 1 if not. Needs timemachines and numpy; check_patch.py runs it with and without patch.diff.
Rule: a stream of numpy scalars must give the p-values of the same numbers fed as Python floats (to 1e-9, relative).
"""

import os
import random
import sys
import warnings
import zlib
from decimal import Decimal

import numpy as np

import timemachines
from timemachines import laplace, wald

warnings.simplefilter("error")
rng = random.Random(1)
wrong = 0


def run(values):
    """p-value after each tick, the skipped count and the last forecast means."""
    f, state, pvalues = wald(k=2), None, []
    for y in values:
        dists, state = f(y, state)
        pvalues.append(None if state["pvalue"] is None else float(state["pvalue"]))
    return pvalues, state["skipped"], [float(d.mean) for d in dists]


def check(name, ok, text):
    global wrong
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {text}")


def compare(got, want):
    """'exactly the same', 'the same to 1e-9' or 'not the same' p-values and skips."""
    if got[:2] == want[:2]:
        return "exactly the same"
    close = got[1] == want[1] and all(
        a is b if a is None or b is None else abs(a - b) <= 1e-9 * b for a, b in zip(got[0], want[0]))
    return "the same to 1e-9" if close else "not the same"


# The report: the same value eight times. laplace, the body under wald, takes all of them.
for value in (np.float32(0.1), np.int32(1), np.int64(1)):
    pvalues, skipped, _ = run([value] * 8)
    f, state = laplace(2), None
    for _ in range(8):
        _, state = f(value, state)
    check(f"report, {type(value).__name__}", skipped == 0 and pvalues[-1] is not None,
          f"wald skipped {skipped} of 8, laplace skipped {state.get('skipped', 'an unrecorded number')} of 8, "
          f"last p-value {'None' if pvalues[-1] is None else 'a number'}")

# Noise with one large outlier at the end, in every numpy number type.
noise = [rng.gauss(0, 10) + 100 for _ in range(300)] + [250.0]
for name in ("float16", "float32", "float64", "longdouble", "int16", "int32", "int64", "uint8", "uint64"):
    values = np.array(noise).astype(name)
    pvalues, skipped, _ = run(values)
    same = compare((pvalues, skipped), run([float(v) for v in values]))
    alarm = pvalues[-1] is not None and pvalues[-1] < 1e-4
    check(f"outlier after 300 ticks, {name}", same != "not the same" and alarm,
          f"skipped {skipped} of 301, {'alarm' if alarm else 'no alarm'}, {same} as Python floats")

# What is missing must stay missing, and what is not a real number scalar is still skipped.
bad = [float("nan"), float("inf"), np.float32("nan"), np.float32("-inf"), np.float64("nan"), None, "1.0", b"1",
       np.str_("1"), 1j, [1.0], np.array([1.0, 2.0]), np.datetime64("2026-01-01"), np.timedelta64("NaT", "s"),
       np.timedelta64(5, "s"), np.complex64(1), np.bool_(True), np.array(1.0), Decimal("1")]
clean = noise[:50]
pvalues, skipped, _ = run(clean + bad)
check("missing or not a number", skipped == len(bad) and pvalues[-len(bad):] == [None] * len(bad),
      f"skipped {skipped} of {len(bad)}")

# Inputs that were right already: compared between the two runs by check_patch.py.
for name, values in {
    "Python floats": noise,
    "Python floats with gaps": [float("nan") if i % 7 == 3 else y for i, y in enumerate(noise)],
    "Python ints": [round(y * 1000) for y in noise],
    "huge jumps": noise[:100] + [1e300, -1e300, 1e12, 0.0] + noise[:50],
}.items():
    print(f"checksum {zlib.crc32(repr(run(values)).encode()):08x} {name}")

print("timemachines from", os.path.dirname(timemachines.__file__))
sys.exit(1 if wrong else 0)
