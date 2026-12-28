"""nipy/nipype issue 3816: safe_encode raises TypeError for lists of NumPy values, so ProvStore.add_results fails.

Run with any Python that has nipype installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import os
import sys

os.environ.setdefault("NO_ET", "1")  # no version check over the network

import numpy as np

import nipype
from nipype.interfaces.utility import Function
from nipype.utils.provenance import ProvStore, safe_encode


def pair():
    import numpy

    return (numpy.float32(1.5), numpy.float32(2.0))


def add_results():
    results = Function(function=pair, output_names=["pair"]).run()
    store = ProvStore()
    store.add_results(results)
    return "[1.5, 2.0]" if 'prov:value="[1.5, 2.0]"' in store.g.get_provn() else "value not recorded"


f32 = np.float32
ok = True
for name, run, want in (
    ("float64 list (always worked)", lambda: safe_encode([np.float64(1.5)]).value, "[1.5]"),
    ("float32 tuple (the report)", lambda: safe_encode((f32(1.5), f32(2.0))).value, "[1.5, 2.0]"),
    ("int64 list", lambda: safe_encode([np.int64(1), np.int64(2)]).value, "[1, 2]"),
    ("list of arrays", lambda: safe_encode([np.arange(2), np.arange(2)]).value, "[[0, 1], [0, 1]]"),
    ("ProvStore.add_results, float32 tuple output", add_results, "[1.5, 2.0]"),
):
    try:
        got = run()
    except TypeError as exc:
        got = f"TypeError: {exc}"
    ok &= got == want
    print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got}")

print("nipype from", nipype.__file__, file=sys.stderr)
sys.exit(0 if ok else 1)
