"""pyscf/pyscf issue 3755: TDA skips the lowest excited state when few states are requested.

Formamide with HF/6-31G, as in the report. Run with any Python that has PySCF. Exit 0 = the bug is gone, 1 = it is there.
"""

import sys

import numpy as np
import pyscf
from pyscf import gto

EV = 27.2114
mol = gto.M(
    atom="""C -0.158  0.388 0; O -1.198 -0.247 0; N 1.076 -0.170 0
            H -0.150  1.486 0; H  1.180 -1.170 0; H 1.900  0.400 0""",
    basis="6-31g",
    verbose=0,
)
mf = mol.RHF().run()
a = mf.TDA().get_ab()[0]
nov = a.shape[0] * a.shape[1]
ref = np.linalg.eigvalsh(a.reshape(nov, nov))
print("full A matrix, lowest three (eV):", (ref[:3] * EV).round(3))

ok = True
for n in (1, 3, 6):
    td = mf.TDA().run(nstates=n)
    good = len(td.e) == n and abs(td.e - ref[:n]).max() < 1e-5
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} nstates={n}: {(td.e[:3] * EV).round(3)} converged: {bool(all(td.converged))}")

print("pyscf from", pyscf.__file__)
sys.exit(0 if ok else 1)
