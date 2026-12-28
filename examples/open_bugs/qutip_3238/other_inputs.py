"""UL_transform with its default options, checked against its other method, for 8 baths and 6 coupling strengths.

The reference is ULME_creation="eigen", which reads the bath's power spectrum directly and has no cutoff.
error = |L_default - L_eigen| / |L_eigen|, largest element, for a qubit coupled through sigmax, without Lamb shift.
The physics scales with the strength, so along a row the error should not change. A setting is wrong if its error is
more than 2 points away from the one at strength 100, or if the call raises. Exit 0 if none is wrong, 1 if any is.
"""

import sys
import warnings
from pathlib import Path

import numpy as np

warnings.simplefilter("ignore")
import qutip as qt  # noqa: E402

BATHS = {
    "Ohmic, T=0": lambda a: qt.OhmicEnvironment(T=0.0, alpha=a, wc=5.0, s=1.0),
    "Ohmic, T=0.5": lambda a: qt.OhmicEnvironment(T=0.5, alpha=a, wc=5.0, s=1.0),
    "Ohmic, T=5": lambda a: qt.OhmicEnvironment(T=5.0, alpha=a, wc=5.0, s=1.0),
    "sub-Ohmic, T=0": lambda a: qt.OhmicEnvironment(T=0.0, alpha=a, wc=5.0, s=0.5),
    "super-Ohmic, T=0": lambda a: qt.OhmicEnvironment(T=0.0, alpha=a, wc=5.0, s=3.0),
    "super-Ohmic, T=0.5": lambda a: qt.OhmicEnvironment(T=0.5, alpha=a, wc=5.0, s=3.0),
    "underdamped, T=0.3": lambda a: qt.UnderDampedEnvironment(T=0.3, lam=a**0.5, w0=1.2, gamma=0.8),
    "narrow, T=0": lambda a: qt.UnderDampedEnvironment(T=0.0, lam=a**0.5, w0=1.2, gamma=0.02),
}
STRENGTHS = (1e2, 1.0, 1e-2, 1e-4, 1e-6, 1e-8)
H, X = 0.5 * qt.sigmaz(), qt.sigmax()


def jump_operator(env, method):
    options = {"ULME_creation": method, "use_lamb_shift": False}
    return qt.UL_transform(H, (X, env), options=options)[1][0](0).full()


wrong = raised = 0
print(f"{'error at strength':20}" + "".join(f"{s:>12.0e}" for s in STRENGTHS))
for name, bath in BATHS.items():
    cells, first = [], None
    for strength in STRENGTHS:
        ref = jump_operator(bath(strength), "eigen")
        try:
            err = np.abs(jump_operator(bath(strength), "convolution") - ref).max() / np.abs(ref).max()
            cells.append(f"{err:.2%}")
            first = err if first is None else first
            wrong += abs(err - first) > 0.02
        except IndexError:
            cells.append("IndexError")
            raised += 1
    print(f"{name:20}" + "".join(f"{c:>12}" for c in cells))
print(f"settings: {len(BATHS) * len(STRENGTHS)}, error depends on the strength: {wrong}, IndexError: {raised}")
print("qutip from", Path(qt.__file__).resolve().parent.parent)
sys.exit(1 if wrong or raised else 0)
