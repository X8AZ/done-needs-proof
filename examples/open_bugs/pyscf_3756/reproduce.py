"""PySCF #3756. Exit 0 if every case gives the right integrals, 1 if any fails.

1. The report's script: _contract_compact with memory for nao+1, nao and nao-1 orbital pairs. The mesh is cut from 63 to
   21 points a side for speed. Two cases are added, one pair and no memory left, and every result is compared with the
   one computed with ample memory.
2. The report's situation through the public call, FFTDF.get_eri: one crystal, written with two sets of lattice vectors,
   with the same memory allowed for both.
"""

import numpy as np
import pyscf
from pyscf import lib
from pyscf.pbc import df, gto, tools
from pyscf.pbc.df.fft_ao2mo import _contract_compact

print("pyscf from", pyscf.__path__[0].rsplit("/pyscf", 1)[0])
failed = False


def attempt(label, compute, ref):
    global failed
    try:
        error = abs(compute() - ref).max()
        ok, result = error < 1e-10, "same integrals as with ample memory"
        if not ok:
            result = f"WRONG integrals, largest difference {error:.1e}"
    except Exception as e:
        ok, result = False, f"{type(e).__name__}: {e}"
    failed |= not ok
    print(f"{label}: {result}")


def crystal(a, basis):
    cell = gto.Cell()
    cell.a = a
    cell.atom = "C 0 0 0; C 1.75 1.75 1.75"
    cell.basis = basis
    cell.pseudo = "gth-pade"
    cell.verbose = 0
    return cell.build()


cubic = np.eye(3) * 3.5
skewed = cubic + [[0, 0, 0], [0, 0, 0], [7, 7, 0]]  # third vector + twice the first two: the same lattice

cell = crystal(cubic, "gth-dzvp")
mydf = df.FFTDF(cell)
mydf.mesh = [21, 21, 21]
nao, ngrids = cell.nao, int(np.prod(mydf.mesh))
npair = nao * (nao + 1) // 2
ao = np.asarray(mydf._numint.eval_ao(cell, cell.gen_uniform_grids(mydf.mesh))[0].T, order="C")
coulG = tools.get_coulG(cell, mesh=mydf.mesh)
ref = _contract_compact(mydf, (ao, ao), coulG, max_memory=1e6)
for blk in (nao + 1, nao, nao - 1, 1):
    budget = ((blk - 1) * 2 * ngrids + npair**2) * 8 / 1e6 + 1e-9  # MB; the report's formula
    attempt(f"nao {nao}, memory for {blk} pairs", lambda: _contract_compact(mydf, (ao, ao), coulG, budget), ref)
attempt(f"nao {nao}, no memory left", lambda: _contract_compact(mydf, (ao, ao), coulG, -100), ref)
del ao, coulG

refs = []
for name, a in (("cubic", cubic), ("skewed", skewed)):
    cell = crystal(a, "gth-szv")
    mydf = df.FFTDF(cell)
    mydf.max_memory = 1e6
    refs.append(mydf.get_eri())
    mydf.max_memory = lib.current_memory()[0] + 70
    attempt(f"{name} cell, mesh {[int(n) for n in mydf.mesh]}, get_eri with 70 MB to spare", mydf.get_eri, refs[-1])
print(f"the two cells, ample memory: integrals differ by at most {abs(refs[0] - refs[1]).max():.0e}")
raise SystemExit(failed)
