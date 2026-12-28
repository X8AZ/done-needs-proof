"""coffea issue 1711: weighted yieldhist() records (sum w)^2 as the variance, where sum(w^2) is right.

Run with coffea installed: python reproduce.py
Exit code 1 and "WRONG" lines before the fix, exit code 0 after it. The 100 unit weights are the issue's example (as
summarised in candidates.jsonl); the random events were added here. "wanted" is worked out below from the event
arrays, not taken from coffea. The last three lines compare with coffea's own event-by-event fill instead.
"""

import sys

import hist
import numpy as np

from coffea.analysis_tools import PackedSelection, Weights

wrong = 0


def check(what, got, want):
    global wrong
    ok = np.shape(got) == np.shape(want) and np.allclose(got, want, rtol=1e-12)
    wrong += not ok
    print(f"{'ok   ' if ok else 'WRONG'} {what}: got {np.round(got, 3)}, wanted {np.round(want, 3)}")


n = 100
weights = Weights(n)
weights.add("unit", np.ones(n))
selection = PackedSelection()
selection.add("cut1", np.ones(n, dtype=bool))
honecut, hcutflow, _ = selection.cutflow("cut1", weights=weights).yieldhist()
hnminusone, _ = selection.nminusone("cut1", weights=weights).yieldhist()
check("issue, onecut variances", honecut.variances(), [100, 100])
check("issue, cutflow variances", hcutflow.variances(), [100, 100])
check("issue, N-1 variances", hnminusone.variances(), [100, 100, 100])

# 1000 random events, a tenth of them with a negative weight, one systematic shift, two cuts
rng = np.random.default_rng(1711)
n = 1000
w = rng.normal(1, 0.3, n) * rng.choice([1, -1], n, p=[0.9, 0.1])
up = rng.uniform(1, 1.2, n)
a, b, common = (rng.random(n) < p for p in (0.7, 0.4, 0.8))
weights = Weights(n)
weights.add("w", w, w * up)
selection = PackedSelection()
selection.add_multiple({"a": a, "b": b})
everything = np.ones(n, dtype=bool)

for commonmask in (None, common):
    for modifier in (None, "wUp"):
        for scale in (None, 0.5):
            name = f"commonmask={commonmask is not None}, modifier={modifier}, scale={scale}"
            c = everything if commonmask is None else common
            event = w * (up if modifier else 1) * (scale or 1)
            args = dict(commonmask=commonmask, weights=weights, weightsmodifier=modifier)
            cutflow = selection.cutflow("a", "b", **args)
            nminusone = selection.nminusone("a", "b", **args)
            honecut, hcutflow, _ = cutflow.yieldhist(scale=scale)
            hnminusone, _ = nminusone.yieldhist(scale=scale)
            for what, h, masks in (
                ("onecut", honecut, (c, a & c, b & c)),
                ("cutflow", hcutflow, (c, a & c, a & b & c)),
                ("N-1", hnminusone, (c, b & c, a & c, a & b & c)),
            ):
                check(f"{what} values, {name}", h.values(), [event[m].sum() for m in masks])
                check(f"{what} variances, {name}", h.variances(), [(event[m] ** 2).sum() for m in masks])

# the same calls with a categorical axis (here one category for all events) take the event-by-event path
one = dict(axis=hist.axis.Integer(0, 1, name="one"), values=np.zeros(n, dtype=int), labels=["all"])
conecut, ccutflow, *_ = cutflow.yieldhist(scale=scale, categorical=one)
cnminusone, *_ = nminusone.yieldhist(scale=scale, categorical=one)
check("onecut variances against coffea's own", honecut.variances(), conecut[:, ::sum].variances())
check("cutflow variances against coffea's own", hcutflow.variances(), ccutflow[:, ::sum].variances())
check("N-1 variances against coffea's own", hnminusone.variances(), cnminusone[:, ::sum].variances())

print("wrong:", wrong)
sys.exit(1 if wrong else 0)
