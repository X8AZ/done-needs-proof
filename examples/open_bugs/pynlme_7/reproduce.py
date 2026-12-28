"""pynlme #7: does nlmefit with FO/FOCE refuse an OptimFun it does not have, and does TolFun do anything?

Data and model from the report. Exit 0 if every check is ok, 1 if any fails.
"""

import sys
from pathlib import Path

import numpy as np
import pynlme
from pynlme import nlmefit

t0 = np.linspace(0.5, 4, 8)
group = np.repeat(np.arange(1, 9), len(t0))
t = np.tile(t0, 8)
y = (1 + np.repeat(np.linspace(-0.35, 0.35, 8), len(t0))) * np.exp(-0.4 * t)
y += 0.06 * np.sin(t * group)


def model(p, x):
    return p[0] * np.exp(-p[1] * x[:, 0])


args = (t[:, None], y, group, None, model, np.log([1.0, 0.4]))
bad = 0


def check(ok, text):
    global bad
    bad += not ok
    print("ok  " if ok else "FAIL", text)


for approx in ("FO", "FOCE"):
    kw = dict(ParamTransform=[1, 1], REParamsSelect=[1], ApproximationType=approx, RefineBeta0="off")
    default = nlmefit(*args, **kw, OptimFun="fminsearch")
    for name in ("fminunc", "not-a-solver"):
        try:
            other = nlmefit(*args, **kw, OptimFun=name)
        except NotImplementedError:
            check(True, f"{approx} OptimFun={name}: refused")
        else:
            same = all(np.array_equal(default[i], other[i]) for i in (0, 1, 3))
            check(False, f"{approx} OptimFun={name}: accepted, results identical to fminsearch: {same}")
    loose = nlmefit(*args, **kw, Options={"TolFun": 1e-2})
    loss = default[2].logl - loose[2].logl
    check(loss > 0, f"{approx} TolFun=0.01: log-likelihood {loss:.6f} below the default fit")

print(f"pynlme from {Path(pynlme.__file__).parent.parent}")
sys.exit(1 if bad else 0)
