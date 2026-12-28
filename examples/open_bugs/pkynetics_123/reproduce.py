"""pkynetics issue 123: the report's own check of Friedman against KAS on clean and slightly noisy curves.

True activation energy 150 kJ/mol; mean and range over conversion 0.2-0.8. The curves, noise and seed are the report's.
Exit 0 = Friedman stays within 5 % of 150 at every level, exit 1 = the bug is there.
"""

import logging
import sys

import numpy as np
from scipy.integrate import solve_ivp

import pkynetics
from pkynetics.model_free_methods import friedman_method, kas_method

logging.disable(logging.CRITICAL)
R = 8.314462618
E_TRUE, A = 150e3, 1e12  # J/mol, 1/s
BETAS = [5.0, 10.0, 20.0, 40.0]  # K/min


def first_order(a):
    return 1 - a


def avrami_2(a):
    a = np.clip(a, 1e-12, 1 - 1e-12)
    return 2 * (1 - a) * (-np.log(1 - a)) ** 0.5


def curve(beta, f, noise, rng):
    b = beta / 60.0

    def rhs(T, y):
        a = min(max(y[0], 0.0), 1.0)
        return [A / b * np.exp(-E_TRUE / (R * T)) * f(a) if a < 1 else 0.0]

    T = np.linspace(350, 750, 8001)
    sol = solve_ivp(rhs, (T[0], T[-1]), [1e-6], t_eval=T, method="LSODA", rtol=1e-10, atol=1e-12)
    a = np.clip(sol.y[0], 0, 1)
    if noise:
        a = np.clip(a + rng.normal(0, noise, a.size), 0, 1)
    return T, a


bad = 0
for name, f in (("first order", first_order), ("Avrami n=2", avrami_2)):
    for noise in (0.0, 0.002):
        rng = np.random.default_rng(0)
        data = [curve(b, f, noise, rng) for b in BETAS]
        cells = []
        for label, method in (("Friedman", friedman_method), ("KAS", kas_method)):
            e, _, conv, _ = method([d[0] for d in data], [d[1] for d in data], BETAS)
            e = e[(conv >= 0.2) & (conv <= 0.8)] / 1e3
            cells.append(f"{label} {e.mean():.1f} [{e.min():.1f} to {e.max():.1f}]")
            if label == "Friedman":
                good = bool(np.all(np.abs(e - 150) < 7.5))
        bad += not good
        print(f"{'ok  ' if good else 'FAIL'} {name}, noise {noise}: " + ", ".join(cells))
print("pkynetics from", pkynetics.__file__)
sys.exit(1 if bad else 0)
