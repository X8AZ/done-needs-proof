"""Reviewer's checks: is each plain result what NumPy gives on the same values, and what does 'raw' do to comparisons?"""

import numpy as np
from fxpmath import Fxp
from other_inputs import KINDS, F, mk, run

for k in KINDS:
    same, differ, names = 0, 0, []
    for n, f in F.items():
        got = run(f, mk(k))
        if got[0] == "!" or got.startswith("Fxp "):
            continue
        ok = got == run(f, np.asarray(mk(k)()))
        same, differ = same + ok, differ + (not ok)
        names += [] if ok else [n]
    print(f"{k}: {same} plain results as NumPy gives, {differ} not:", *names)

x = Fxp([1.25, -0.5, 0, 0.5], True, 16, 2)
for method in ("repr", "raw"):
    x.config.array_op_method = method
    print(f"{method}: np.greater(x, 1) is", run(lambda a: np.greater(a, 1), x))
    print(f"{method}: np.allclose(x, its values) is", run(lambda a: np.allclose(a, [1.25, -0.5, 0, 0.5]), x))
