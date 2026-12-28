"""EdelweissFE issue 321: von Mises in plane stress never yields.

The report's loop: 20 strain increments, perfect plasticity with fy = 550. The report expects the von Mises stress to stay
at 550 and kappa to grow. This also expects each increment to agree with a radial return written here without EdelweissFE.
Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import numpy as np

import edelweissfe
from edelweissfe.materials.vonmises.vonmises import VonMisesMaterial

E, NU, FY = 210000.0, 0.3, 550.0
G, K = E / (2 * (1 + NU)), E / (3 * (1 - 2 * NU))


def mises(s):
    d = s[:3] - s[:3].mean()
    return np.sqrt(1.5 * (d @ d + 2 * s[3:] @ s[3:]))


def ownIncrement(old, kappaOld, de):
    """Perfect plasticity, strain 33 found by bisection such that stress 33 is zero."""

    def stressFor(e33):
        e = np.array([de[0], de[1], e33])
        trial = old.copy()
        trial[:3] += 2 * G * (e - e.sum() / 3) + K * e.sum()
        trial[3] += G * de[3]
        q = mises(trial)
        if q <= FY:
            return trial, kappaOld
        p = trial[:3].mean()
        s = trial * FY / q
        s[:3] = (trial[:3] - p) * FY / q + p
        return s, kappaOld + (q - FY) / (3 * G)

    lo, hi = -0.1, 0.1
    for _ in range(200):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if stressFor(mid)[0][2] < 0 else (lo, mid)
    return stressFor((lo + hi) / 2)


material = VonMisesMaterial(np.array([E, NU, FY, 0.0, 0.0, 1.0]))
kappa = np.zeros(1)
material.assignCurrentStateVars(kappa)
stress, tangent = np.zeros(6), np.zeros((3, 3))
own, ownKappa = np.zeros(6), 0.0
wrong = 0
for increment in range(1, 21):
    de = np.array([1e-3, -0.3e-3, 0, 0, 0, 0.0])
    own, ownKappa = ownIncrement(own, ownKappa, de)
    material.computePlaneStress(stress, tangent, de.copy(), 0.0, 1.0)
    good = np.abs(stress - own).max() < 1e-6 and abs(kappa[0] - ownKappa) < 1e-9
    wrong += not good
    if increment in (1, 2, 3, 4, 20):
        print(
            f"{'ok  ' if good else 'FAIL'} increment {increment}: von Mises {mises(stress):.3f}, expected {mises(own):.3f}; "
            f"kappa {kappa[0]:.6f}, expected {ownKappa:.6f}"
        )
print(f"{wrong} of 20 increments wrong")
print("edelweissfe from", edelweissfe.__file__)
sys.exit(1 if wrong else 0)
