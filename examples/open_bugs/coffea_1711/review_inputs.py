"""Inputs the first report did not mention, for coffea issue 1711. Written by the reviewing agent, not the author.

Run with coffea installed: python review_inputs.py
Expected sums are worked out from the event arrays with math.fsum. Exit code 1 if any histogram is wrong.
"""

import math
import pickle
import sys

import awkward as ak
import dask
import dask_awkward as dak
import numpy as np

from coffea.analysis_tools import PackedSelection, Weights

rng = np.random.default_rng(20261228)
n = 200
A, B, C = (rng.random(n) < p for p in (0.6, 0.5, 0.8))
W = rng.normal(1, 0.5, n)
ALL = np.ones(n, dtype=bool)
wrong = inputs = 0


def select(**cuts):
    s = PackedSelection()
    s.add_multiple(cuts)
    return s


def weigh(w, *up, **kw):
    weights = Weights(len(w))
    weights.add("w", w, *up, **kw)
    return weights


def expected(event, cuts, common, scale):
    """Per histogram, the events behind each bin, then their sums."""
    scale = 1 if scale is None else scale
    every = lambda some: np.logical_and.reduce([common, *some])
    masks = {
        "onecut": [common] + [common & c for c in cuts],
        "cutflow": [every(cuts[:i]) for i in range(len(cuts) + 1)],
        "N-1": [common] + [every(cuts[:i] + cuts[i + 1 :]) for i in range(len(cuts))] + [every(cuts)],
    }
    event = np.asarray(event, dtype=float) * scale
    return {k: ([math.fsum(event[m]) for m in ms], [math.fsum(event[m] ** 2) for m in ms]) for k, ms in masks.items()}


def hists(s, names, scale=None, weighted=None, **kw):
    one, flow, _ = s.cutflow(*names, **kw).yieldhist(weighted=weighted, scale=scale)
    nm1, _ = s.nminusone(*names, **kw).yieldhist(weighted=weighted, scale=scale)
    return {"onecut": one, "cutflow": flow, "N-1": nm1}


def check(what, got, want):
    global wrong, inputs
    inputs += 1
    bad = []
    for k, (values, variances) in want.items():
        if not np.allclose(got[k].values(), values, rtol=1e-6, atol=1e-9, equal_nan=True):
            bad.append(f"{k} values {got[k].values()} wanted {values}")
        if not np.allclose(got[k].variances(), variances, rtol=1e-6, atol=1e-9, equal_nan=True):
            bad.append(f"{k} variances {got[k].variances().round(3)} wanted {np.round(variances, 3)}")
    wrong += bool(bad)
    print("WRONG" if bad else "ok   ", what, *bad[:1])


def plain(what, event, weights, cuts=None, common=None, scale=None, modifier=None):
    cuts = cuts or {"a": A, "b": B, "c": C}
    got = hists(select(**cuts), list(cuts), scale, weights=weights, commonmask=common, weightsmodifier=modifier)
    base = np.ones(len(event), dtype=bool) if common is None else np.asarray(common)
    check(what, got, expected(event, list(cuts.values()), base, scale))


plain("three cuts", W, weigh(W))
plain("one event", np.array([3.0]), weigh(np.array([3.0])), {"a": np.array([True])})
plain("a cut no event passes", W, weigh(W), {"a": A, "none": ~ALL, "b": B})
plain("common mask that rejects every event", W, weigh(W), common=~ALL)
plain("weights that sum to zero", np.resize([1.0, -1.0], n), weigh(np.resize([1.0, -1.0], n)))
plain("negative integer scale", W, weigh(W), scale=-3)
plain("scale 0", W, weigh(W), scale=0)
up = rng.uniform(1.1, 1.4, n)
plain("automatic Down modifier (w / up)", W / up, weigh(W, W * up), modifier="wDown")
plain("shift=True, Down", W - 0.25, weigh(W, np.full(n, 0.5), np.full(n, 0.25), shift=True), modifier="wDown")
multi = Weights(n)
multi.add_multivariation("w", W, ["x", "y"], [W * up, W * 2], [W / up, W / 2])
plain("add_multivariation, second Up", W * 2, multi, modifier="w_yUp")
plain("float32 weights of 1e18", np.full(n, 1e18, "f4"), weigh(np.full(n, 1e18, "f4")))
plain("int8 weights of 100", np.full(n, 100, "i1"), weigh(np.full(n, 100, "i1")))
some = rng.random(n) < 0.3
plain("masked weights (missing means 1)", np.where(some, 1, W), weigh(np.ma.array(W, mask=some)))
nan = np.where(A, W, np.nan)
plain("NaN weights on events that fail the first cut", nan, weigh(nan), {"a": A, "b": B})
virtual = ak.Array(
    ak.contents.NumpyArray(
        ak._nplikes.virtual.VirtualNDArray(ak._nplikes.numpy.Numpy.instance(), (n,), np.dtype("f8"), lambda: W)
    )
)
plain("virtual awkward weights, awkward masks", W, weigh(virtual), {"a": ak.Array(A), "b": ak.Array(B)}, ak.Array(C))

s = select(a=A, b=B)
got = hists(s, ["a", "b"], weighted=False, weights=weigh(W))
inputs += 1
bad = not np.array_equal(got["cutflow"].values(), [n, A.sum(), (A & B).sum()])
wrong += bad
print("WRONG" if bad else "ok   ", "weighted=False on a weighted cutflow: plain counts")

cut = s.cutflow("a", "b", weights=weigh(W))
before = [float(x) for x in cut.result().wgtevcutflow]
cut.yieldhist(scale=5)
one, flow, _ = cut.yieldhist()
want = expected(W, [A, B], ALL, None)
check(
    "second yieldhist() after a scaled one",
    {"cutflow": flow, "onecut": one},
    {k: want[k] for k in ("cutflow", "onecut")},
)
assert before == [float(x) for x in cut.result().wgtevcutflow]

half = n // 2
parts = [hists(select(a=A[p], b=B[p]), ["a", "b"], weights=weigh(W[p])) for p in (slice(half), slice(half, n))]
check(
    "two chunks added together, pickled", {k: pickle.loads(pickle.dumps(parts[0][k])) + parts[1][k] for k in want}, want
)

lazy = select(a=dak.from_awkward(ak.Array(A), 3), b=dak.from_awkward(ak.Array(B), 3))
lw = Weights(None)
lw.add("w", dak.from_awkward(ak.Array(W), 3))
common = dak.from_awkward(ak.Array(C), 3)
check(
    "dask path (not changed by the patch), scale 2",
    dask.compute(hists(lazy, ["a", "b"], 2, weights=lw, commonmask=common))[0],
    expected(W, [A, B], C, 2),
)

print(f"inputs: {inputs}, wrong: {wrong}")
sys.exit(1 if wrong else 0)
