"""Extra inputs tried by a second agent, not in reproduce.py. Exit 0 if every one is right.

Run it like the others: python check_patch.py review_probe.py. "Right" means the product is unchanged, or equal to
dense matrices of the same A-B and A+B. The last lines compare one reading of the fix suggested in the issue.
"""

import logging
import warnings

import numpy as np
import pyscf.gto
import pyscf.lib
import pyscf.scf
from scipy.linalg import sqrtm

import vayesta
from vayesta.rpa import ssRIRPA
from vayesta.rpa.rirpa.RIRPA import compress_low_rank, ssRIRRPA
from vayesta.tests import testsystems

warnings.filterwarnings("ignore")
logging.disable(logging.CRITICAL)
print("vayesta from", vayesta.__path__[0].rsplit("/vayesta", 1)[0])
failed = False
rng = np.random.default_rng(7)


def report(label, func, tol):
    global failed
    try:
        error = func()
    except Exception as e:
        failed = True
        print(f"{label}: {type(e).__name__}")
        return
    failed |= not error < tol
    print(f"{label}: {'ok' if error < tol else f'WRONG by {error:.2g}'}")


def product_error(left, right, func=compress_low_rank, **kwargs):
    lc, rc = func(left, right, **kwargs)
    return abs(left.T @ right - lc.T @ rc).max()


def normal(*shape):
    return rng.standard_normal(shape)


x, y = normal(3, 8), normal(3, 8)
report("more rows than columns, 12 x 5", lambda: product_error(normal(12, 5), normal(12, 5)), 1e-10)
report("no rows", lambda: float(sum(c.size for c in compress_low_rank(np.zeros((0, 8)), np.zeros((0, 8))))), 1e-10)
report("one side zero", lambda: product_error(np.zeros((4, 8)), normal(4, 8)), 1e-10)
report("antisymmetric product", lambda: product_error(np.vstack([x, y]), np.vstack([y, -x])), 1e-10)
report("sides scaled by 1e8 and 1e-8", lambda: product_error(1e8 * normal(5, 20), 1e-8 * normal(5, 20)), 1e-10)
report("single precision", lambda: product_error(normal(5, 20).astype("f4"), normal(5, 20).astype("f4")), 1e-4)
diag = np.diag([1, 1e-4, 0.1]), np.diag([1.0, -1, -1])
report("tol=1e-3 drops only what is below it", lambda: product_error(*diag, tol=1e-3), 1.01e-4)


def molecule(atom, basis, spin=0):
    method = pyscf.scf.UHF if spin else pyscf.scf.RHF
    return method(pyscf.gto.M(atom=atom, basis=basis, spin=spin, verbose=0)).density_fit().run()


water = molecule("O 0 0 0; H 0 .757 .587; H 0 -.757 .587", "6-31g")
cderi = pyscf.lib.unpack_tril(water.with_df._cderi)
systems = (
    ("N2, degenerate orbitals", molecule("N 0 0 0; N 0 0 1.1", "6-31g"), {}),
    ("H2, more auxiliaries than excitations", molecule("H 0 0 0; H 0 0 .74", "sto-3g"), {}),
    ("OH radical, UHF", molecule("O 0 0 0; H 0 0 .97", "6-31g", 1), {}),
    ("water, kernel -0.1 (pq|rs)", water, {"rixc": ((cderi, -0.1 * cderi),) * 2}),
    ("graphene (one negative vector)", testsystems.graphene_sto3g_s211.rhf(), {}),
)
for name, mf, kwargs in systems:
    rpa = ssRIRPA(mf, **kwargs) if name.endswith("UHF") else ssRIRRPA(mf, **kwargs)
    apb, amb = rpa.construct_RI_AB()
    d = np.diag(np.asarray(rpa.D, dtype=float))
    m, p = d + amb[0].T @ amb[1], d + apb[0].T @ apb[1]
    root = sqrtm(m @ p).real
    mom0 = root @ np.linalg.inv(p)
    exact = np.stack([mom0, m, m @ p @ mom0])
    for level in (0, 1, 4, 6):

        def moments():
            return abs(ssRIRPA(mf, compress=level, **kwargs).kernel_moms(2)[0] - exact).max()

        def trace():
            return abs(np.squeeze(ssRIRPA(mf, compress=level, **kwargs).kernel_trMPrt()[0]) - np.trace(root))

        report(f"{name}, compress={level}, moments", moments, 1e-6)
        report(f"{name}, compress={level}, trace of the root", trace, 1e-6)


def issue_suggestion(left, right, tol=1e-12):
    u, s, vh = np.linalg.svd(left @ right.T)
    return u[:, s > tol].T @ left, vh[s > tol] @ right


error = product_error(normal(5, 30), normal(5, 30), issue_suggestion)
print(f"for comparison, SVD of L @ R.T and projection of both sides: product off by {error:.1f}")
raise SystemExit(failed)
