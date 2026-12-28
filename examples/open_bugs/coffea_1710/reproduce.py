"""coffea issue 1710: with ignore_missing=True, bins without a correction get the last formula instead of 1.

Run in the root of a coffea checkout, with coffea installed: python reproduce.py
Exit code 1 and "WRONG" lines before the fix, exit code 0 after it. The first case is the issue's example (as
summarised in candidates.jsonl); the rest were added here. The b-tag cases read a file from the project's own tests.
"""

import sys

import awkward as ak
import numpy as np

from coffea.btag_tools import BTagScaleFactor
from coffea.lookup_tools.dense_mapped_lookup import dense_mapped_lookup

wrong = 0


def check(what, got, want):
    global wrong
    ok = np.shape(got) == np.shape(want) and np.allclose(got, want, rtol=1e-12)
    wrong += not ok
    print(f"{'ok   ' if ok else 'WRONG'} {what}: got {np.round(got, 4)}, wanted {np.round(want, 4)}")


def lookup(mapping, formulas):
    edges = np.arange(len(mapping) + 1.0)
    return dense_mapped_lookup((edges,), np.array(mapping), np.array(formulas), 0)


issue = lookup([0, -1], ["2.0", "9.5"])
x = np.array([0.5, 1.5])
check("issue's example", issue(x, ignore_missing=True), [2, 1])
check("last formula depends on x", lookup([0, -1], ["2.0", "9.5 + x"])(x, ignore_missing=True), [2, 1])
check("every bin missing", lookup([-1, -1], ["2.0"])(x, ignore_missing=True), [1, 1])
jagged = issue(ak.Array([[0.5, 1.5], [], [1.5]]), ignore_missing=True)
check("jagged awkward array", ak.flatten(jagged), [2, 1, 1])
check("nothing missing", lookup([0, 1], ["2.0", "9.5"])(x, ignore_missing=True), [2, 9.5])
try:
    print("WRONG without ignore_missing: got", issue(x))
    wrong += 1
except ValueError as error:
    print("ok    without ignore_missing: ValueError:", error)

# In this file the "correlated" and "uncorrelated" shifts exist for light jets (0) only: c (4) and b (5) must get 1.
sf = BTagScaleFactor("tests/samples/testBTagSF.btag.csv", "medium")
flavor, eta, pt = np.array([0, 4, 5]), np.full(3, 0.5), np.full(3, 50.0)
p = 50.0
light = (1.0589 + 0.000382569 * p - 2.4252e-07 * p**2 + 2.20966e-10 * p**3) * (
    1 + (0.0671806 + 4.6732e-05 * p - 6.01135e-08 * p**2)
)
got = sf.eval("up_correlated", flavor, eta, pt, ignore_missing=True)
check("b-tag file, up_correlated for light, c and b jets", got, [light, 1, 1])
for shift in ("down_correlated", "up_uncorrelated", "down_uncorrelated"):
    got = sf.eval(shift, flavor, eta, pt, ignore_missing=True)
    check(f"b-tag file, {shift} for c and b jets", got[1:], [1, 1])

print("for comparison, central for light, c and b jets:", np.round(sf.eval("central", flavor, eta, pt), 4))

print("wrong:", wrong)
sys.exit(1 if wrong else 0)
