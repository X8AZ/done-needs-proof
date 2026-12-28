"""The report's calls on np functions that fxpmath does not implement itself. Exit 1 if any gives the wrong kind of result.

python reproduce.py     (with fxpmath importable)
"""

import sys

import numpy as np
from fxpmath import Fxp

x = Fxp([0, 3, 0, 2], True, 16, 0)
plain = np.array([0, 3, 0, 2])
ok = True
for func in (np.where, np.shape, np.any, np.argmax, np.argsort, np.flatnonzero):
    want = func(plain)
    try:
        got = func(x)
        good = type(got) is type(want) and str(got) == str(want)
        text = f"{type(got).__name__} {got}"
    except (TypeError, OverflowError) as error:
        good, text = False, f"{type(error).__name__}: {error}"
    ok = ok and good
    print(f"{'ok  ' if good else 'FAIL'} np.{func.__name__}(x): {text}")

a = Fxp([1.25, -0.5], True, 16, 2)
print(f"note, not changed by the patch: a * 0.3 is {a * 0.3!r}, np.multiply(a, 0.3) is {np.multiply(a, 0.3)!r}")
sys.exit(0 if ok else 1)
