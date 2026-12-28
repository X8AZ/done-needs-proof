"""Second agent's extra inputs for EdelweissFE #321. Prints what happens; run once per copy with PYTHONPATH."""
import numpy as np
import edelweissfe
from edelweissfe.materials.base.basehypoelasticmaterial import BaseHypoElasticMaterial
from edelweissfe.materials.vonmises.vonmises import VonMisesMaterial
from edelweissfe.materials.linearelastic.linearelastic import LinearElasticMaterial
from edelweissfe.utils.exceptions import CutbackRequest

P = np.array([210000.0, 0.3, 550.0, 1000.0, 0.0, 0.0])


def mises(s):
    d = s[:3] - s[:3].mean()
    return np.sqrt(1.5 * (d @ d + 2 * s[3:] @ s[3:]))


def show(name, f):
    try:
        print(f"{name}: {f()}")
    except Exception as e:
        print(f"{name}: {type(e).__name__}: {e}")


def path(props, steps, cls=VonMisesMaterial, k=None):
    m = cls(np.array(props))
    k = np.zeros(max(m.getNumberOfRequiredStateVars(), 1)) if k is None else k
    s, C = np.zeros(6), np.zeros((3, 3))
    for de in steps:
        m.assignCurrentStateVars(k)
        m.computePlaneStress(s, C, np.array(de, float), 0.0, 1.0)
    return s, k, C


def de(a, b=0.0, g=0.0):
    return [a, b, 0, g, 0, 0]


def simpleShear():  # closed form: tau = fy/sqrt(3), kappa = (gamma - tau/G)/sqrt(3), perfect plasticity
    s, k, _ = path([210000.0, 0.3, 550.0, 0, 0, 0], [de(0, 0, 1e-3)] * 12)
    tau = 550 / 3**0.5
    G = 210000 / 2.6
    return f"tau {s[3]:.6f} (closed form {tau:.6f}), kappa {k[0]:.8f} (closed form {(12e-3 - tau / G) / 3**0.5:.8f})"


def cyclic():  # load, unload, reload in reverse: the unloading must be elastic
    s, k, _ = path(P, [de(1e-3)] * 8)
    k1, s1 = k[0], s.copy()
    m = VonMisesMaterial(P)
    m.assignCurrentStateVars(k)
    m.computePlaneStress(s, np.zeros((3, 3)), np.array(de(-1e-4)), 0.0, 1.0)
    elastic = 210000 / 0.91 * -1e-4
    return f"unloading changes stress 11 by {s[0] - s1[0]:.6f} (elastic {elastic:.6f}), kappa by {k[0] - k1:.3e}"


def reversed_():
    s, k, _ = path(P, [de(1e-3)] * 8 + [de(-1e-3)] * 16)
    return f"von Mises {mises(s):.6f}, yield stress {550 + 1000 * k[0]:.6f}, s33 {s[2]:.1e}"


def zeroAfterYield():
    s, k, _ = path(P, [de(1e-3)] * 8)
    s2, k2, _ = path(P, [de(1e-3)] * 8 + [de(0)])
    return f"zero increment changes stress by {abs(s2 - s).max():.1e}, kappa by {abs(k2 - k).max():.1e}"


def equalBiaxial():
    s, k, _ = path(P, [de(1e-3, 1e-3)] * 10)
    # total strain e = s(1-v)/E + kappa/2, s = 550 + 1000 kappa
    kr = (1e-2 - 550 * 0.7 / 210000) / (0.5 + 1000 * 0.7 / 210000)
    return f"stress {s[0]:.6f}, {s[1]:.6f} (closed form {550 + 1000 * kr:.6f}), kappa {k[0]:.8f} ({kr:.8f})"


def oneOrMany():  # proportional equal-biaxial path: the result must not depend on the number of steps
    r = [path(P, [de(1e-2 / n, 1e-2 / n)] * n)[0][0] for n in (1, 2, 7, 100)]
    return " ".join(f"{x:.6f}" for x in r)


def softening():
    s, k, _ = path([210000.0, 0.3, 550.0, -2000.0, 0, 0], [de(1e-3)] * 20)
    return f"von Mises {mises(s):.6f}, yield stress {550 - 2000 * k[0]:.6f}, s33 {s[2]:.1e}"


def nearlyIncompressible():
    s, k, _ = path([210000.0, 0.4999, 550.0, 1000.0, 0, 0], [de(1e-3)] * 20)
    return f"von Mises {mises(s):.6f}, yield stress {550 + 1000 * k[0]:.6f}, s33 {s[2]:.1e}"


def huge():
    s, k, _ = path(P, [de(0.2, 0.05, 0.1)])
    return f"von Mises {mises(s):.6f}, yield stress {550 + 1000 * k[0]:.6f}, s33 {s[2]:.1e}"


class Elastic(LinearElasticMaterial):  # linear elastic through the base class's method, no state vars
    computePlaneStress = BaseHypoElasticMaterial.computePlaneStress


def elasticThroughBase():
    rng = np.random.default_rng(1)
    steps = [de(*rng.normal(scale=1e-3, size=3)) for _ in range(200)]
    a, b = path([210000.0, 0.3], steps, Elastic), path([210000.0, 0.3], steps, LinearElasticMaterial)
    return f"200 steps, stress differs by {abs(a[0] - b[0]).max():.1e}, tangent by {abs(a[2] - b[2]).max():.1e}"


class Damage(BaseHypoElasticMaterial):
    """Another path-dependent material: state vars are the total strain and the largest strain norm."""

    callBase = True

    def __init__(self, p):
        self._materialProperties = p
        self.D = VonMisesMaterial(np.array([p[0], p[1], 1e9, 0, 0, 0])).elasticityMatrix()

    def getNumberOfRequiredStateVars(self):
        return 7

    def assignCurrentStateVars(self, q):
        if self.callBase:
            super().assignCurrentStateVars(q)
        self.q = q

    def getResult(self, r):
        return self.q

    def computeStress(self, s, C, d, t, dt):
        self.q[:6] += d
        self.q[6] = max(self.q[6], np.linalg.norm(self.q[:6]))
        w = np.exp(-self.q[6] / 0.01)
        s[:] = w * self.D @ self.q[:6]
        C[:] = w * self.D


class DamageNoSuper(Damage):
    callBase = False


def damage(cls):
    def f():
        s, q, _ = path([30000.0, 0.2], [de(1e-4)] * 20, cls)
        return f"s33 {s[2]:.1e}, strain 11 in the state {q[0]:.6f} (given 0.002000), strain 33 {q[2]:.8f} (exact -0.00050000)"
    return f


def view():  # the elements hand over a view into a larger array and read it back
    big = np.zeros(20)
    m = VonMisesMaterial(P)
    for _ in range(8):
        m.assignCurrentStateVars(big[12:13])
        m.computePlaneStress(big[:6], np.zeros((3, 3)), np.array(de(1e-3)), 0.0, 1.0)
    return f"kappa {big[12]:.8f}, same array {m.getResult('kappa').base is big}, other entries touched {np.count_nonzero(big[13:])}"


def units(u, step):
    def f():
        p = [210000.0 * u, 0.3, 550.0 * u, 1000.0 * u, 0, 0]
        c, reasons = 0, {}
        rng = np.random.default_rng(3)
        m = VonMisesMaterial(np.array(p))
        for _ in range(20):
            s, k = np.zeros(6), np.zeros(1)
            for _ in range(30):
                s0, k0 = s.copy(), k.copy()
                m.assignCurrentStateVars(k)
                try:
                    m.computePlaneStress(s, np.zeros((3, 3)), np.array(de(*rng.normal(scale=step, size=3))), 0.0, 1.0)
                except CutbackRequest as e:
                    reasons[str(e)] = reasons.get(str(e), 0) + 1
                    s, k = s0, k0
        # the same strains with strain 33 = 0 through the 3D routine
        c, rng = 0, np.random.default_rng(3)
        for _ in range(20):
            s, k = np.zeros(6), np.zeros(1)
            for _ in range(30):
                m.assignCurrentStateVars(k)
                try:
                    m.computeStress(s, np.zeros((6, 6)), np.array(de(*rng.normal(scale=step, size=3))), 0.0, 1.0)
                except CutbackRequest:
                    c += 1
        return f"600 increments, cutback requests {reasons}; {c} in plane strain"
    return f


show("1 pure shear", simpleShear)
show("2 unloading", cyclic)
show("3 reversed loading", reversed_)
show("4 zero increment after yield", zeroAfterYield)
show("5 equal biaxial", equalBiaxial)
show("6 1, 2, 7, 100 steps", oneOrMany)
show("7 softening", softening)
show("8 nu 0.4999", nearlyIncompressible)
show("9 one 20 percent step", huge)
show("10 linear elastic through the base method", elasticThroughBase)
show("11 other material with 7 state vars", damage(Damage))
show("12 the same, not calling super()", damage(DamageNoSuper))
show("13 state var is a view", view)
for u, n in ((1e-3, "GPa"), (1.0, "MPa"), (1e3, "kPa"), (1e6, "Pa")):
    show(f"14 {n}, steps 1e-3", units(u, 1e-3))
show("15 MPa, steps 1e-1", units(1.0, 1e-1))
print("edelweissfe from", edelweissfe.__file__)
