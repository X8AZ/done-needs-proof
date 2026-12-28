"""Other inputs than the report's: random strain paths with and without hardening, the tangent, and other units.

Each path is 15 plane stress increments. The reference is a separate route through EdelweissFE's own 3D computeStress:
strain 33 is found by bisection, each try from a fresh copy of the old stress and kappa. The tangent is compared with
central differences of the stress. Counts are printed; nothing is asserted.
"""

import sys

import numpy as np

import edelweissfe
from edelweissfe.materials.vonmises.vonmises import VonMisesMaterial
from edelweissfe.utils.exceptions import CutbackRequest


def reference(props, old, kappaOld, de):
    m = VonMisesMaterial(props)

    def tryStrain(e33):
        s, k, e = old.copy(), np.array([kappaOld]), de.copy()
        e[2] = e33
        m.assignCurrentStateVars(k)
        m.computeStress(s, np.zeros((6, 6)), e, 0.0, 1.0)
        return s, k[0]

    lo, hi = -0.05, 0.05
    for _ in range(100):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if tryStrain(mid)[0][2] < 0 else (lo, mid)
    return tryStrain((lo + hi) / 2)


def planeStress(props, old, kappaOld, de):
    m = VonMisesMaterial(props)
    s, k, C = old.copy(), np.array([kappaOld]), np.zeros((3, 3))
    m.assignCurrentStateVars(k)
    m.computePlaneStress(s, C, de.copy(), 0.0, 1.0)
    return s, k[0], C


def run(name, unit, step, HLin, dfy, paths=40):
    rng = np.random.default_rng(321)
    props = np.array([210000.0 * unit, 0.3, 550.0 * unit, HLin * unit, dfy * unit, 200.0])
    wrongStress = wrongTangent = cutbacks = total = plastic = most = 0
    for _ in range(paths):
        s, k = np.zeros(6), 0.0
        for _ in range(15):
            de = np.zeros(6)
            de[[0, 1, 3]] = rng.normal(scale=step, size=3)
            sRef, kRef = reference(props, s, k, de)
            total += 1
            plastic += kRef > k
            try:
                sNew, kNew, C = planeStress(props, s, k, de)
                wrongStress += np.abs(sNew - sRef).max() > 1e-5 * unit or abs(kNew - kRef) > 1e-9
                D, h = np.zeros((3, 3)), 1e-8
                for col, j in enumerate((0, 1, 3)):
                    up, down = de.copy(), de.copy()
                    up[j] += h
                    down[j] -= h
                    D[:, col] = (
                        (reference(props, s, k, up)[0] - reference(props, s, k, down)[0])[[0, 1, 3]] / (2 * h)
                    )
                wrongTangent += np.abs(C - D).max() > 1e-3 * 210000 * unit
            except CutbackRequest:
                cutbacks += 1
            s, k = sRef, kRef
    print(
        f"{name}: {total} increments ({plastic} plastic): {wrongStress} wrong stress or kappa, "
        f"{wrongTangent} wrong tangent, {cutbacks} cutback requests"
    )


run("MPa, perfect plasticity", 1.0, 1e-3, 0.0, 0.0)
run("MPa, linear hardening", 1.0, 1e-3, 1000.0, 0.0)
run("MPa, nonlinear hardening", 1.0, 1e-3, 1000.0, 200.0)
run("MPa, large steps", 1.0, 1e-2, 1000.0, 200.0)
run("MPa, small elastic steps", 1.0, 1e-5, 1000.0, 200.0)

# Other units, elastic only: in plastic steps the material's own Newton (absolute tolerance 1e-12) fails in 3D as well.
for name, unit in (("MPa", 1.0), ("kPa", 1e3), ("Pa", 1e6)):
    for step in (1e-5, 1e-4):
        m = VonMisesMaterial(np.array([210000.0 * unit, 0.3, 1e9 * unit, 0.0, 0.0, 1.0]))
        rng = np.random.default_rng(321)
        cutbacks = 0
        for _ in range(100):
            s, k = np.zeros(6), np.zeros(1)
            m.assignCurrentStateVars(k)
            for _ in range(20):
                de = np.zeros(6)
                de[[0, 1, 3]] = rng.uniform(0, step, size=3)
                try:
                    m.computePlaneStress(s, np.zeros((3, 3)), de, 0.0, 1.0)
                except CutbackRequest:
                    cutbacks += 1
        print(f"{name}, elastic steps up to {step}: 2000 increments: {cutbacks} cutback requests")
print("edelweissfe from", edelweissfe.__file__)
sys.exit(0)
