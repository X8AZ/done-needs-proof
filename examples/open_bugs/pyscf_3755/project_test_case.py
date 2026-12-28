"""The project's own periodic test DiamondPBE0.test_tdhf (pyscf/pbc/tdscf/test/test_uks.py), without the test harness.

It asks for 5 states and expects 4.79043 eV as the first. Prints that next to the full matrix.
"""

import numpy as np
from pyscf.data.nist import HARTREE2EV
from pyscf.dft import radi
from pyscf.pbc import gto, scf, tdscf  # noqa: F401

radi.ATOM_SPECIFIC_TREUTLER_GRIDS = False
cell = gto.Cell()
cell.verbose = 0
cell.atom = "C 0 0 0; C 0.8925 0.8925 0.8925"
cell.a = "1.785 1.785 0; 0 1.785 1.785; 1.785 0 1.785"
cell.pseudo = "gth-hf-rev"
cell.basis = {"C": [[0, (0.8, 1.0)], [1, (1.0, 1.0)]]}
cell.precision = 1e-10
cell.build()
mf = scf.UKS(cell).set(xc="pbe0").rs_density_fit(auxbasis="weigend").run()
mf.grids.level = 4


def flat(m):
    """(aa, ab, bb) blocks with indices i, a, j, b to one matrix"""
    aa, ab, bb = m
    n, k = aa.shape[0] * aa.shape[1], bb.shape[0] * bb.shape[1]
    ab = ab.reshape(n, k)
    return np.block([[aa.reshape(n, n), ab], [ab.T, bb.reshape(k, k)]])


a, b = (flat(m) for m in mf.TDDFT().get_ab())
w = np.linalg.eigvals(np.block([[a, b], [-b, -a]])).real
exact = np.sort(w[w > 1e-3])[:4] * HARTREE2EV
print("full matrix, lowest four (eV):", exact.round(4))
for n in (1, 2, 3, 4, 5, 6, 8):
    td = mf.TDDFT().run(nstates=n)
    first = td.e[0] * HARTREE2EV
    print(f"nstates={n}: first state {first:.4f}, {'lowest' if abs(first - exact[0]) < 1e-3 else 'MISSED'}, converged: {bool(all(td.converged))}")
