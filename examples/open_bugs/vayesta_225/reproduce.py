"""Vayesta #225. Exit 0 if every result is right, 1 if not.

1. The report's script: kernel_moms at alpha = 0.5 and 1 must differ.
2. kernel_moms (moments 0 to 3) at several alpha, equal to dense matrices of the same A-B and A+B, to 1e-6.
3. direct_AC_integration, the only caller inside Vayesta that passes alpha. For plain dRPA it must give the plasmon formula
   energy (kernel_energy); with a kernel, 1/2 times the integral of Tr[v (eta_alpha - 1)] from dense matrices.
The low-rank kernel and the negative CDERIs are made up to have the right shape; they are not from a real functional.
"""

import logging

import numpy as np
import pyscf.gto
import pyscf.scf
from scipy.linalg import sqrtm

import vayesta
from vayesta.rpa import ssRIRPA
from vayesta.rpa.rirpa.RIRPA import ssRIRRPA

logging.disable(logging.CRITICAL)
print("vayesta from", vayesta.__path__[0].rsplit("/vayesta", 1)[0])
failed = False


def check(label, func, ref):
    global failed
    try:
        error = abs(func() - ref).max()
        ok = bool(error < 1e-6)
        print(f"{label}: {'ok' if ok else f'WRONG, largest difference {error:.2g}'}")
    except Exception as e:
        ok = False
        print(f"{label}: {type(e).__name__}: {str(e)[:45]}")
    failed |= not ok


def dense(rpa, alpha):
    """Moments 0 to 3 from dense matrices, with every interaction multiplied by alpha."""
    apb, amb = rpa.construct_RI_AB()
    m, p = np.diag(rpa.D) + alpha * amb[0].T @ amb[1], np.diag(rpa.D) + alpha * apb[0].T @ apb[1]
    mom0 = sqrtm(m @ p).real @ np.linalg.inv(p)
    return np.stack([mom0, m, m @ p @ mom0, m @ p @ m])


rhf = pyscf.scf.RHF(pyscf.gto.M(atom="H 0 0 0; F 0 0 0.92", basis="6-31g", verbose=0)).density_fit().run()
uhf = pyscf.scf.UHF(pyscf.gto.M(atom="O 0 0 0; H 0 0 0.97", basis="6-31g", spin=1, verbose=0)).density_fit().run()

rpa = ssRIRPA(rhf)
same = np.allclose(rpa.kernel_moms(0, alpha=0.5)[0], rpa.kernel_moms(0, alpha=1.0)[0])
failed |= same
print("the report's script: moments identical for alpha=0.5 and alpha=1.0:", same)

rng = np.random.default_rng(1)
left, right = 0.02 * rng.normal(size=(2, 3, rhf.mol.nao, rhf.mol.nao))
sign = np.array([1, 1, -1])[:, None, None]  # rows even or odd in their two orbitals keep A and B symmetric
left, right = (x + sign * x.transpose(0, 2, 1) for x in (left, right))
one_spin = np.concatenate([left, right]), np.concatenate([right, left])
lov = rpa.get_cderi()[0]
lov_neg = 0.05 * rng.normal(size=(2, *lov.shape[1:]))

for name, cls, mf, kwargs in (
    ("HF, dRPA class", ssRIRPA, rhf, {}),
    ("HF, general class", ssRIRRPA, rhf, {}),
    ("OH radical, UHF", ssRIRPA, uhf, {}),
    ("HF, low-rank kernel", ssRIRRPA, rhf, {"rixc": (one_spin, one_spin)}),
    ("HF, negative CDERIs", ssRIRPA, rhf, {"lov": (lov, lov_neg)}),
):
    rpa = cls(mf, **kwargs)
    general = ssRIRRPA(mf, **kwargs) if mf is rhf else rpa  # only this class has the spin-orbital A-B and A+B
    for alpha in (0.01, 0.1, 0.5, 1.0):
        check(f"{name}, alpha={alpha}", lambda: rpa.kernel_moms(3, alpha=alpha)[0], dense(general, alpha))
    if "lov" in kwargs:
        continue  # direct_AC_integration recomputes the CDERIs from the mean field
    if "rixc" in kwargs:
        x, w = np.polynomial.legendre.leggauss(5)
        eri = general.get_apb_eri_ri()[0]
        v = eri.T @ eri / 2
        ref = sum(wi / 4 * np.trace(v @ (dense(general, (xi + 1) / 2)[0] - np.eye(len(v)))) for xi, wi in zip(x, w))
    else:
        ref = rpa.kernel_energy()[0]
    check(f"{name}, direct_AC_integration", lambda: rpa.direct_AC_integration()[0].sum(), ref)

# Not counted: at exactly alpha = 0 the grid optimisation has nothing to integrate. _kernel_mom0 always did this.
rpa = ssRIRRPA(rhf)
for label, func in (("kernel_moms", rpa.kernel_moms), ("_kernel_mom0", rpa._kernel_mom0)):
    args = (0,) if label == "kernel_moms" else ()
    try:
        error = abs(func(*args, np.eye(rpa.ov_tot), alpha=0.0)[0] - np.eye(rpa.ov_tot)).max()
        print(f"known limit, HF, general class, {label}, alpha=0: largest difference {error:.2g}")
    except IndexError:
        print(f"known limit, HF, general class, {label}, alpha=0: IndexError")
raise SystemExit(failed)
