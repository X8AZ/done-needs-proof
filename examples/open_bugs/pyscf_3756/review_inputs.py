"""A second agent's inputs, none of them in reproduce.py. One line each; exit 0 if all agree with ample memory.

Run by: check_patch.py review_inputs.py. "max_memory 0" is less than the process already uses, so nothing is left.
"""

import sys
import tracemalloc

import numpy as np
import pyscf
from pyscf import mcscf
from pyscf.pbc import df, gto, scf, tools
from pyscf.pbc.df.fft_ao2mo import _contract_compact

print("pyscf from", pyscf.__path__[0])
bad = 0


def report(label, f, ref, tol=1e-10):
    global bad
    try:
        e = np.max(abs(np.asarray(f()) - ref), initial=0)
        s = "ok" if e < tol else f"WRONG by {e:.1e}"
    except Exception as x:
        s = f"{type(x).__name__}: {x}"
    bad += s != "ok"
    print(f"{label}: {s}", flush=True)


def cellof(atom, a, basis="gth-szv", mesh=(15, 15, 15), **kw):
    c = gto.Cell(atom=atom, a=a, basis=basis, pseudo="gth-pade", verbose=0, mesh=list(mesh), **kw)
    return c.build()


def low(c):
    d = df.FFTDF(c)
    d.max_memory = 0  # below what the process already uses
    return d


rng = np.random.default_rng(1)
C2 = "C 0 0 0; C .9 .9 .9"
fcc = np.array([[0, 1.8, 1.8], [1.8, 0, 1.8], [1.8, 1.8, 0]])
c = cellof(C2, fcc)
ample, nao = df.FFTDF(c), c.nao
ample.max_memory = 1e6

# 1 all block sizes there are
ao = np.asarray(ample._numint.eval_ao(c, c.gen_uniform_grids(c.mesh))[0].T, order="C")
ng, npair = ao.shape[1], nao * (nao + 1) // 2
G = tools.get_coulG(c, mesh=c.mesh)
ref = _contract_compact(ample, (ao, ao), G, 1e6)
def sweep():
    return max(abs(_contract_compact(ample, (ao, ao), G, (npair**2 + 2 * ng * (n - .5)) * 8e-6) - ref).max()
               for n in range(1, npair + 2))
report(f"1 every block size from 1 to {npair + 1} pairs, nao {nao}", sweep, 0)
# 2 rectangular: more orbitals on one side than the other
for a, b in ((ao[:2], ao), (ao, ao[:2])):
    report(f"2 bra {len(a)} orbitals, ket {len(b)}, no memory", lambda: _contract_compact(ample, (a, b), G, -5),
           _contract_compact(ample, (a, b), G, 1e6))
# 3 MO integrals, fewer and more MOs than AOs, packed and unpacked
for nmo in (1, 3, 12):
    mo = rng.random((nao, nmo))
    for compact in (True, False):
        report(f"3 ao2mo with {nmo} MOs, compact={compact}, max_memory 0", lambda: low(c).ao2mo(mo, compact=compact),
               ample.ao2mo(mo, compact=compact))
# 4 unpacked AO integrals, and against an independent path: plane-wave AFTDF
report("4 get_eri(compact=False), max_memory 0", lambda: low(c).get_eri(compact=False), ample.get_eri(compact=False))
aft = df.AFTDF(c)
report("4b low-memory FFTDF against AFTDF (another code path), 1e-6", lambda: low(c).get_eri(), aft.get_eri(), 1e-6)
# 5 one orbital
h = cellof("He 0 0 0", np.eye(3) * 4)
report(f"5 one orbital (nao {h.nao}), max_memory 0", lambda: low(h).get_eri(), df.FFTDF(h).get_eri())
# 6 two-dimensional cell, d functions, uneven mesh
s = cellof("C 0 0 5; C 1.4 0 5", np.diag([2.5, 4.3, 24.]), "gth-dzvp", (11, 14, 45), dimension=2)
report(f"6 2D cell, d functions, mesh 11x14x45 (nao {s.nao}), max_memory 0", lambda: low(s).get_eri(), df.FFTDF(s).get_eri())
# 7 cartesian d functions
s = cellof(C2, fcc, "gth-dzvp", cart=True)
report(f"7 cartesian d functions (nao {s.nao}), max_memory 0", lambda: low(s).get_eri(), df.FFTDF(s).get_eri())
# 8 whole calculations: Hartree-Fock, then CASCI on its orbitals. Six active orbitals, because the first choice, four,
# split a degenerate pair, so its energy depended on how rounding mixed the pair (1e-7) and not on the integrals.
def energies(mem):
    mf = scf.RHF(c)
    mf.with_df.max_memory = mem
    mf.conv_tol = 1e-12
    e = mf.kernel()
    return e, mcscf.CASCI(mf, 6, 6).kernel()[0]
report("8 RHF and CASCI(6,6) energies, FFTDF max_memory 0", lambda: energies(0), energies(1e6), 1e-8)
# 9 the reporter's own two cells, with the mesh cut to a fifth a side (the full one needs more than 10 GB)
A = np.array([[4.1289346961, 0, 0], [0.9411052336, 4.8253238954, 0], [0.6448903180, 0.9454006147, 3.4671504479]])
M = np.array([[1, 0, 3], [0, 1, -1], [0, 0, 1]])
NeC = "Ne 4.6952465353 5.1696929160 1.5933399786; C 3.3619126709 1.4737879959 0.3575562393"
for name, a, mesh in (("first", A, (29, 35, 25)), ("equivalent", M @ A, (85, 37, 25))):
    s = cellof(NeC, a, "gth-dzvp", mesh)
    report(f"9 the reporter's {name} cell (nao {s.nao}), max_memory 0", lambda: low(s).get_eri(), df.FFTDF(s).get_eri())
# not graded: four different MO sets go to _contract_plain, which the patch leaves alone
mos = [rng.random((nao, 3)) for _ in range(4)]
b = bad
report("not graded: four different MO sets, max_memory 0 (_contract_plain, not patched)", lambda: low(c).ao2mo(mos), ample.ao2mo(mos))
bad = b
# not graded: peak memory
npk = lambda m: (tracemalloc.start(), _contract_compact(ample, (ao, ao), G, m), tracemalloc.get_traced_memory()[1], tracemalloc.stop())[2] / 8 / ng
try:
    print(f"not graded: peak memory in rows of {ng} doubles: ample {npk(1e6):.1f}, exactly nao pairs {npk((npair**2 + 2*ng*(nao-.5))*8e-6):.1f}, ", end="")
    print(f"none {npk(-5):.1f}")
except Exception as x:
    print(type(x).__name__, x)
sys.exit(bool(bad))
