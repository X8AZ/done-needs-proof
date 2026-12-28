"""Vayesta #226. Exit 0 if every result is right, 1 if not.

1. The report's script: compress_low_rank on two random factors, L != R, and four more cases that need no reference.
2. The same fault through the public class ssRIRPA, on HF in 6-31G, at compress = 0 (default, does not call the
   function), 1 and 4. "Right" means equal to dense matrices of the same A-B and A+B, to 1e-6. The negative CDERIs and
   the low-rank kernel are made up to have the right shape; they are not from a real system or functional.
"""

import logging
import warnings

import numpy as np
import pyscf.gto
import pyscf.scf
from scipy.linalg import sqrtm

import vayesta
from vayesta.rpa import ssRIRPA
from vayesta.rpa.rirpa.RIRPA import compress_low_rank, ssRIRRPA

warnings.filterwarnings("ignore", category=np.exceptions.ComplexWarning)
logging.disable(logging.CRITICAL)
print("vayesta from", vayesta.__path__[0].rsplit("/vayesta", 1)[0])
failed = False


def report(label, error, tol, extra=""):
    global failed
    ok = error < tol
    failed |= not ok
    print(f"{label}: {'ok' if ok else f'WRONG, largest difference {error:.2g}'}{extra}")


def check(label, ri_l, ri_r):
    lc, rc = compress_low_rank(ri_l, ri_r)
    error = abs(ri_l.T @ ri_r - lc.T @ rc).max()
    report(label, error, 1e-10, f" (rank kept {lc.shape[0]} of {ri_l.shape[0]}, {lc.dtype})")


def trace_of_root(rpa):
    """Tr (MP)^(1/2), over both spins; the correlation energy is half of it plus terms without compression."""
    value = rpa.kernel_trMPrt()[0]
    return np.squeeze(value)


rng = np.random.default_rng(1)
check("the report's random L, R", rng.normal(size=(5, 30)), rng.normal(size=(5, 30)))
sym = rng.normal(size=(5, 30))
check("L = R", sym, sym)
check("L = R with a repeated row", sym[[0, 1, 2, 3, 4, 4]], sym[[0, 1, 2, 3, 4, 4]])
check("L = 1, R = diag(1, -1)", np.eye(2), np.diag([1.0, -1.0]))
check("L = (1 0), R = (0 1), eigenvalue 0", np.array([[1.0, 0.0]]), np.array([[0.0, 1.0]]))

mf = pyscf.scf.RHF(pyscf.gto.M(atom="H 0 0 0; F 0 0 0.92", basis="6-31g", verbose=0)).density_fit().run()
nao = mf.mol.nao

left, right = 0.02 * rng.normal(size=(2, 3, nao, nao))
sign = np.array([1, 1, -1])[:, None, None]  # rows even or odd in their two orbitals keep A and B symmetric
left, right = (x + sign * x.transpose(0, 2, 1) for x in (left, right))
one_spin = np.concatenate([left, right]), np.concatenate([right, left])  # symmetric product, neither sign definite
lov = ssRIRPA(mf).get_cderi()[0]
lov_neg = 0.05 * rng.normal(size=(2, *lov.shape[1:]))

for name, kwargs in (
    ("plain dRPA", {}),
    ("negative CDERIs", {"lov": (lov, lov_neg)}),
    ("low-rank kernel", {"rixc": (one_spin, one_spin)}),
):
    # Dense reference: M = A-B, P = A+B, moments (MP)^(1/2) P^-1, M and MP times the zeroth, and Tr (MP)^(1/2)
    rpa = ssRIRRPA(mf, **kwargs)
    apb, amb = rpa.construct_RI_AB()
    m, p = np.diag(rpa.D) + amb[0].T @ amb[1], np.diag(rpa.D) + apb[0].T @ apb[1]
    root = sqrtm(m @ p).real
    mom0 = root @ np.linalg.inv(p)
    exact = {"moments 0 to 2": np.stack([mom0, m, m @ p @ mom0]), "trace of the root (energy)": np.trace(root)}
    for level in (0, 1, 4):
        for quantity, ref in exact.items():
            label = f"HF, {name}, compress={level}, {quantity}"
            try:
                rpa = ssRIRPA(mf, compress=level, **kwargs)
                value = rpa.kernel_moms(2)[0] if quantity.startswith("moments") else trace_of_root(rpa)
                report(label, abs(value - ref).max(), 1e-6)
            except Exception as e:
                failed = True
                print(f"{label}: {type(e).__name__}: {e}")
raise SystemExit(failed)
