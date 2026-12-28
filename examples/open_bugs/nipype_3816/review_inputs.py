"""Inputs tried by the reviewer of the nipype #3816 patch, one line each. Run with nipype installed, before and after."""
import os
import sys
import warnings

os.environ.setdefault("NO_ET", "1")
warnings.simplefilter("ignore")

import numpy as np

import nipype
from nipype.interfaces.base import Bunch
from nipype.utils.provenance import ProvStore, prov_encode, safe_encode

f32, i64 = np.float32, np.int64
structured = np.array([(1, 2.5)], dtype=[("a", "i4"), ("b", "f4")])
masked = np.ma.array([1.0, 2.0], mask=[False, True])


def graph_value(value):
    return list(prov_encode(ProvStore().g, value).value)[0]


CASES = {
    "half, long double": lambda: safe_encode([np.float16(0.5), np.longdouble(2)]),
    "uint64 above int64 range": lambda: safe_encode([np.uint64(2**64 - 1)]),
    "timedelta64 seconds": lambda: safe_encode([np.timedelta64(5, "s")]),
    "timedelta64 nanoseconds": lambda: safe_encode([np.timedelta64(5, "ns")]),
    "datetime64 nanoseconds": lambda: safe_encode([np.datetime64(5, "ns")]),
    "datetime64 array, nanoseconds": lambda: safe_encode([np.array([5], "M8[ns]")]),
    "float32 infinity": lambda: safe_encode([f32("inf")]),
    "np.str_ list": lambda: safe_encode([np.str_("a")]),
    "zero-dimensional array": lambda: safe_encode([np.array(3)]),
    "empty array": lambda: safe_encode([np.array([])]),
    "two-dimensional arrays": lambda: safe_encode([np.eye(2, dtype="f4")]),
    "complex array": lambda: safe_encode([np.array([1j])]),
    "structured array": lambda: safe_encode([structured]),
    "masked array": lambda: safe_encode([masked]),
    "dict of a float32 list": lambda: safe_encode({"a": [f32(1.5)]}),
    "dict with an int64 key": lambda: safe_encode({i64(1): 2}),
    "list of a dict of a float32 list": lambda: safe_encode([{"a": [f32(1.5)]}]),
    "Python int with int64": lambda: safe_encode([1, i64(2)]),
    "plain int, float, bool, str": lambda: safe_encode([1, 2.5, True, "a"]),
    "set in a list": lambda: safe_encode([{1}]),
    "Bunch, float64 onsets": lambda: safe_encode(Bunch(onsets=[[np.float64(1)]])),
    "Bunch, float32 onsets": lambda: safe_encode(Bunch(onsets=[[f32(1)]])),
    "Bunch in a list, float32 onsets": lambda: safe_encode([Bunch(onsets=[[f32(1)]])]),
    "prov_encode, one float32": lambda: graph_value([f32(1.5)]),
    "prov_encode, two float32": lambda: graph_value([f32(1.5), f32(2)]),
    "prov_encode, two arrays": lambda: graph_value([np.arange(2), np.arange(2)]),
}

for name, run in CASES.items():
    try:
        out = run()
        got = f"{out.value!r:.90}" if hasattr(out, "value") else repr(out)[:90]
    except Exception as exc:
        got = f"{type(exc).__name__}: {exc}"
    print(f"{name}: {got}")
print("nipype from", nipype.__file__, file=sys.stderr)
