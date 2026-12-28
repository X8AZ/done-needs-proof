"""Graphene from Vayesta's own tests (graphene_sto3g_s211), a 2D system whose density fitting has one negative vector.

Prints the RPA correlation energy from kernel_energy with default settings, and the same energy from dense matrices
built from the same integrals. For dRPA, A-B is the diagonal D, so (A-B)(A+B) has the eigenvalues of the symmetric
matrix D^(1/2) (A+B) D^(1/2), and the energy needs no numerical integration. Exit 0 if they agree to 1e-8.
"""

import logging

import numpy as np
import pyscf
import vayesta
from vayesta.rpa import ssRIRPA
from vayesta.rpa.rirpa.RIRPA import ssRIRRPA
from vayesta.tests import testsystems

logging.disable(logging.CRITICAL)
print("vayesta from", vayesta.__path__[0].rsplit("/vayesta", 1)[0])
mf = testsystems.graphene_sto3g_s211.rhf()
rpa = ssRIRRPA(mf)
lov, lov_neg = rpa.get_cderi()
apb, _ = rpa.construct_RI_AB()
coulomb = apb[0].T @ apb[1]
d = np.sqrt(rpa.D)
freqs = np.sqrt(np.linalg.eigvalsh(np.diag(rpa.D**2) + d[:, None] * coulomb * d))
dense = 0.5 * (freqs.sum() - rpa.D.sum() - 0.5 * np.trace(coulomb))
energy = float(np.squeeze(ssRIRPA(mf).kernel_energy()[0]))
print(f"PySCF {pyscf.__version__}, {len(lov)} positive and {len(lov_neg)} negative vectors")
print(f"dense matrices: {dense:.8f}")
print(f"kernel_energy:  {energy:.8f}")
raise SystemExit(bool(abs(energy - dense) > 1e-8))
