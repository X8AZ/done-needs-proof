"""Extra inputs tried by the reviewing agent. Each line ends in ok, WRONG or an exception; exit 1 if any is not ok.

Every reference is made of dense matrices or of the plasmon formula, not of another call of the code under test.
"""

import logging

import numpy as np
import pyscf.gto
import pyscf.pbc.gto
import pyscf.pbc.scf
import pyscf.scf
from scipy.linalg import sqrtm

import vayesta
from vayesta.edmet import EDMET
from vayesta.rpa import ssRIRPA
from vayesta.rpa.rirpa import ssRIdRRPA, ssRIRRPA

logging.disable(logging.CRITICAL)
print("vayesta from", vayesta.__path__[0].rsplit("/vayesta", 1)[0])
failed = total = 0


def check(label, func, ref, tol=1e-6):
    global failed, total
    total += 1
    try:
        got = np.asarray(func())
        error = abs(got - ref).max()
        ok = got.shape == np.shape(ref) and bool(error < tol)
        print(f"{label}: {'ok' if ok else f'WRONG, largest difference {error:.2g}'}")
    except Exception as e:
        ok = False
        print(f"{label}: {type(e).__name__}: {str(e)[:45]}")
    failed += not ok


def dense(rpa, alpha, nmom=4):
    apb, amb = rpa.construct_RI_AB()
    m, p = np.diag(rpa.D) + alpha * amb[0].T @ amb[1], np.diag(rpa.D) + alpha * apb[0].T @ apb[1]
    mom0 = sqrtm(m @ p).real @ np.linalg.inv(p)
    return np.stack([mom0, m, m @ p @ mom0, m @ p @ m])[:nmom]


def gauss_energy(rpa, deg=5):
    x, w = np.polynomial.legendre.leggauss(deg)
    eri = rpa.get_apb_eri_ri()[0]
    v = eri.T @ eri / 2
    return sum(wi / 4 * np.trace(v @ (dense(rpa, (xi + 1) / 2, 1)[0] - np.eye(len(v)))) for xi, wi in zip(x, w))


water = "O 0 0 0.1173; H 0 0.7572 -0.4692; H 0 -0.7572 -0.4692"
rhf = pyscf.scf.RHF(pyscf.gto.M(atom=water, basis="6-31g", verbose=0)).density_fit().run()
uhf = pyscf.scf.UHF(pyscf.gto.M(atom="N 0 0 0; H 0 0 1.04", basis="6-31g", spin=2, verbose=0)).density_fit().run()
rng = np.random.default_rng(7)
gen = ssRIRRPA(rhf)
full = dense(gen, 0.3)
rot = rng.normal(size=(5, gen.ov_tot))

check("general class, 5 random target rows", lambda: gen.kernel_moms(3, rot, alpha=0.3)[0], rot @ full, 1e-5)
check("dRPA class, 5 random target rows", lambda: ssRIdRRPA(rhf).kernel_moms(3, rot, alpha=0.3)[0], rot @ full, 1e-5)
check("coupling above 1 (alpha=1.7)", lambda: gen.kernel_moms(3, alpha=1.7)[0], dense(gen, 1.7), 1e-5)
# Without its default offset the integral converges slowly, also at alpha=1, hence the many points and the loose tolerances.
for deduct, npoints, tol in (("D", 200, 1e-4), (None, 800, 1e-2)):
    check(
        f"general class, integral_deduct={deduct}",
        lambda: gen.kernel_moms(0, alpha=0.3, integral_deduct=deduct, npoints=npoints)[0],
        full[:1],
        tol,
    )


def bounds():
    mom, (upper, lower) = gen.kernel_moms(0, alpha=0.3, analytic_lower_bound=True)
    error = np.linalg.norm(mom[0] - full[0])
    return float(error < 1e-5 and lower is not None and lower < 1e-5)


check("analytic_lower_bound is small at alpha=0.3", bounds, 1.0)

spin_free = full[:, : gen.ov, : gen.ov] + full[:, : gen.ov, gen.ov :]


def spatial(method):
    rpa = ssRIdRRPA(rhf)
    rpa.eta0_method = method
    return rpa.kernel_moms(3, alpha=0.3, return_spatial=True)[0]


def singlet():
    rpa = ssRIdRRPA(rhf)
    rpa.singlet_target = True
    half = rot[:, : gen.ov]
    return rpa.kernel_moms(0, np.hstack([half, half]), alpha=0.3)[0][0]


check("dRPA class, return_spatial, clencur", lambda: spatial("clencur"), spin_free, 1e-5)
check("dRPA class, return_spatial, hht", lambda: spatial("hht"), spin_free, 1e-5)
check("dRPA class, singlet_target", singlet, np.hstack([rot[:, : gen.ov]] * 2) @ full[0], 1e-5)


def alternate():
    rpa = ssRIdRRPA(rhf)
    return [rpa.kernel_moms(0, alpha=a)[0][0] for a in (0.3, 1.0, 0.3)]


check("one object, alpha 0.3 then 1 then 0.3", alternate, [full[0], dense(gen, 1.0)[0], full[0]], 1e-5)

left, right = 0.02 * rng.normal(size=(2, 3, uhf.mol.nao, uhf.mol.nao))
sign = np.array([1, 1, -1])[:, None, None]
left, right = (x + sign * x.transpose(0, 2, 1) for x in (left, right))
one_spin = np.concatenate([left, right]), np.concatenate([right, left])
ker = ssRIRPA(uhf, rixc=(one_spin, one_spin))
check("NH triplet, UHF, low-rank kernel, moments", lambda: ker.kernel_moms(3, alpha=0.3)[0], dense(ker, 0.3), 1e-5)
check("NH triplet, UHF, low-rank kernel, integral", lambda: ker.direct_AC_integration()[0].sum(), gauss_energy(ker))
check("water, integral with deg=8", lambda: gen.direct_AC_integration(deg=8)[0].sum(), gen.kernel_energy()[0])

# One "fragment" that is the whole space: the second number must be the whole energy too.
eye = np.eye(gen.ov_tot)
for constrain in (False, True):
    check(
        f"local_rot and projector = identity, cluster_constrain={constrain}",
        lambda: gen.direct_AC_integration([eye], [eye], cluster_constrain=constrain)[0],
        [gauss_energy(gen)] * 2,
    )
# Two "fragments" splitting an orthogonal rotation of the space: the parts add up to the whole.
q = np.linalg.qr(rng.normal(size=(gen.ov_tot,) * 2))[0]
half = gen.ov_tot // 2
parts = [q[:half], q[half:]]
projs = [np.eye(len(x)) for x in parts]
check(
    "two fragments that fill the space",
    lambda: gen.direct_AC_integration(parts, projs)[0],
    [gauss_energy(gen)] * 2,
)

cell = pyscf.pbc.gto.M(a=np.eye(3) * 3.0, atom="H 0 0 0; H 0 0 0.74", basis="6-31g", verbose=0)
gamma = pyscf.pbc.scf.RHF(cell).density_fit().run()
pbc = ssRIRRPA(gamma)
check("periodic H2, gamma point, moments", lambda: ssRIRPA(gamma).kernel_moms(3, alpha=0.3)[0], dense(pbc, 0.3), 1e-5)
check("periodic H2, gamma point, integral", lambda: pbc.direct_AC_integration()[0].sum(), pbc.kernel_energy()[0])

# The users of direct_AC_integration inside Vayesta, after a real EDMET run.
chain = pyscf.gto.M(atom=[("H", (0, 0, i)) for i in range(6)], basis="sto-6g", verbose=0)
h6 = pyscf.scf.RHF(chain).density_fit().run()
emb = EDMET(h6, solver="FCI", solver_options={"max_boson_occ": 1}, oneshot=True, make_dd_moments=False)
with emb.iao_fragmentation() as f:
    for pair in ([0, 1], [2, 3], [4, 5]):
        f.add_atomic_fragment(pair)
emb.kernel()
ref = gauss_energy(ssRIRRPA(h6))
check("EDMET.run_exact_full_ac", lambda: emb.run_exact_full_ac()[0][0], ref)
check("EDMET.run_exact_full_ac, calc_local=True", lambda: emb.run_exact_full_ac(calc_local=True)[0][0], ref)
eps = np.concatenate(emb.eps)
nonlocal_energy = ref - sum(x.calc_exact_ac(eps, True, 5) for x in emb.fragments)
check("EDMET.improve_nl_energy", emb.improve_nl_energy, emb.e_tot + nonlocal_energy - emb.e_nonlocal)

# Not counted: this fails at alpha=1 too, which is issue #226.
try:
    ssRIRRPA(rhf, compress=4).kernel_moms(0)
    print("known limit, compress=4, alpha=1: runs")
except TypeError as e:
    print(f"known limit, compress=4, alpha=1: {type(e).__name__}")
print(f"inputs that are not ok: {failed} of {total}")
raise SystemExit(failed > 0)
