"""What the new default costs, and the Drude-Lorentz bath, whose own copy of the default the patch also changes.

Prints the cutoff tMax that the default options give, and the processor time of one ulmesolve run with a driven
Hamiltonian. The Drude-Lorentz lines need about 3 GB of memory. Times differ from machine to machine.
Exit 0 if the cutoff is the same at every strength, 1 if not.
"""

import sys
import time
import warnings
from pathlib import Path

import numpy as np

warnings.simplefilter("ignore")
import qutip as qt  # noqa: E402

BATHS = {
    "Ohmic": lambda a: qt.OhmicEnvironment(T=0.5, alpha=a, wc=5.0, s=1.0),
    "narrow": lambda a: qt.UnderDampedEnvironment(T=0.0, lam=0.1 * a**0.5, w0=1.2, gamma=0.02),
    "Drude-Lorentz": lambda a: qt.DrudeLorentzEnvironment(T=0.1, lam=0.1 * a, gamma=1.0),
}
same = True
for name, bath in BATHS.items():
    cutoffs = [f"{bath(a).jump_correlator_function().tMax:.4g}" for a in (1.0, 1e-4)]
    same &= len(set(cutoffs)) == 1
    print(f"{name}: tMax {cutoffs[0]} at strength 1, {cutoffs[1]} at strength 1e-4")

H = [0.5 * qt.sigmaz(), [0.3 * qt.sigmax(), lambda t: np.cos(0.7 * t)]]
for name in ("Ohmic", "narrow"):
    for strength in (1.0, 1e-4):
        start = time.process_time()
        qt.ulmesolve(H, qt.basis(2, 0), np.linspace(0, 1, 11), (qt.sigmax(), BATHS[name](strength)))
        print(f"{name}: driven run at strength {strength:g} took {time.process_time() - start:.1f} s")
print("qutip from", Path(qt.__file__).resolve().parent.parent)
sys.exit(0 if same else 1)
