"""Curves the report does not have: other noise levels and samplings, and reactions in two steps.

Part 1: one-step curves, worst |E - 150| in kJ/mol over all 50 levels and 5 noise seeds (nan if any level is nan).
Part 2: two steps with different activation energies. The reference is a fit to the exact rates.
Add `multiple` or `width` to sweep one of the two settings of the patched code in part 1 (needs the patch).
"""

import importlib
import logging
import sys

import numpy as np
from scipy.integrate import solve_ivp
from scipy.stats import linregress

import pkynetics

fm = importlib.import_module("pkynetics.model_free_methods.friedman_method")
logging.disable(logging.CRITICAL)
np.seterr(all="ignore")
R = 8.314462618
BETAS = [5.0, 10.0, 20.0, 40.0]
LEVELS = np.linspace(0.1, 0.9, 50)


def curve(ea, a, f, beta, temp):
    def rhs(t, y):
        return [a * 60 / beta * np.exp(-ea / (R * t)) * f(min(max(y[0], 1e-12), 1 - 1e-12))]

    span = (temp[0], temp[-1])
    sol = solve_ivp(rhs, span, [1e-6], t_eval=temp, method="LSODA", rtol=1e-10, atol=1e-12)
    return np.clip(sol.y[0], 0, 1)


def noisy(conv, noise, rng):
    return np.clip(conv + rng.normal(0, noise, conv.size), 0, 1) if noise else conv


SETTINGS = {
    "multiple": ("_NOISE_MULTIPLE", [10, 20, 30, 40, 50, 60, 80, 100]),
    "width": ("_MAX_HALF_WIDTH", [0.03, 0.04, 0.05, 0.06, 0.07, 0.08, 0.09]),
}
setting, values = SETTINGS[sys.argv[1]] if len(sys.argv) > 1 else (None, [None])
if setting:
    print(setting, values)
MODELS = {"first order": lambda a: 1 - a, "Avrami n=2": lambda a: 2 * (1 - a) * np.sqrt(-np.log(1 - a))}
for name, f in MODELS.items():
    for step in (0.05, 0.5, 2.0):
        temp = np.linspace(350, 750, round(400 / step) + 1)
        clean = [curve(150e3, 1e12, f, b, temp) for b in BETAS]
        for noise in (0, 0.0005, 0.002, 0.005, 0.01):
            cells = []
            for value in values:
                if setting:
                    setattr(fm, setting, value)
                worst = []
                for seed in range(5 if noise else 1):
                    rng = np.random.default_rng(seed)
                    conv = [noisy(c, noise, rng) for c in clean]
                    e = fm.friedman_method([temp] * 4, conv, BETAS)[0] / 1e3
                    worst.append(np.abs(e - 150).max())
                cells.append(f"{np.max(worst):.1f}")
            print(f"one step, {name}, every {step} K, noise {noise}: worst error " + " ".join(cells))

if not setting:
    temp = np.linspace(350, 900, 55001)
    for name, ea2, a2 in (("overlapping", 200e3, 1e15), ("with a plateau", 220e3, 1e14)):
        x, y, curves = [], [], []
        for b in BETAS:
            c1 = curve(120e3, 1e10, MODELS["first order"], b, temp)
            c2 = curve(ea2, a2, MODELS["first order"], b, temp)
            rate = 0.5e10 * np.exp(-120e3 / (R * temp)) * (1 - c1) + 0.5 * a2 * np.exp(-ea2 / (R * temp)) * (1 - c2)
            total = (c1 + c2) / 2
            at = [np.argmin(np.abs(total - level)) for level in LEVELS]
            x.append(1 / (R * temp[at]))
            y.append(np.log(rate[at]))
            curves.append(total)
        x, y = np.array(x), np.array(y)
        exact = np.array([-linregress(x[:, i], y[:, i])[0] for i in range(50)]) / 1e3
        for every in (5, 50):
            for noise in (0, 0.002):
                rng = np.random.default_rng(0)
                conv = [noisy(c[::every], noise, rng) for c in curves]
                e = fm.friedman_method([temp[::every]] * 4, conv, BETAS)[0] / 1e3
                error = np.abs(e - exact)
                print(
                    f"two steps, {name}, every {every / 100} K, noise {noise}: median error {np.median(error):.1f}, "
                    f"worst {error.max():.1f}"
                )
print("pkynetics from", pkynetics.__file__)
