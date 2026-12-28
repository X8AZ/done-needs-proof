"""Behaviour next to the fix for coffea issue 1711. Prints what happens; judges nothing. Run before and after the patch."""

import time

import awkward as ak
import numpy as np

from coffea.analysis_tools import PackedSelection, Weights


def show(what, call):
    try:
        h = call()[1]
        print(f"{what}: values {h.values().tolist()}, variances {h.variances().tolist()}")
    except Exception as error:
        print(f"{what}: {type(error).__name__}: {error}")


selection = PackedSelection()
selection.add("a", np.arange(100) < 50)
show("weighted=True, no weights given", lambda: selection.cutflow("a").yieldhist(weighted=True))

weights = Weights(100)
weights.add("two", np.full(100, 2.0))
cutflow = selection.cutflow("a", weights=weights)
weights.add("three", np.full(100, 3.0))
show("a weight added after cutflow()", cutflow.yieldhist)

empty = PackedSelection()
empty.add("a", np.ones(0, dtype=bool))
show("no events", empty.cutflow("a", weights=Weights(0)).yieldhist)

weights = Weights(3)
weights.add("w", ak.Array([1.0, 2.0, 3.0]))
selection = PackedSelection()
selection.add("a", ak.Array([True, False, True]))
common = ak.Array([True, True, False])
show("awkward arrays, common mask", selection.cutflow("a", weights=weights, commonmask=common).yieldhist)

n = 1_000_000
rng = np.random.default_rng(0)
selection = PackedSelection()
names = [f"c{i}" for i in range(10)]
for name in names:
    selection.add(name, rng.random(n) < 0.9)
weights = Weights(n)
weights.add("w", rng.random(n))
start = time.perf_counter()
cutflow = selection.cutflow(*names, weights=weights)
middle = time.perf_counter()
cutflow.yieldhist()
end = time.perf_counter()
print(f"1,000,000 events, 10 cuts: cutflow() {middle - start:.2f} s, yieldhist() {end - middle:.2f} s")
