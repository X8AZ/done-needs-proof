"""danieljfarrell/pvtrace issue 63: Distribution ignores the x spacing, so sampling is wrong on uneven grids.

The report's case, a flat spectrum worked out by hand, and the same flat spectrum through a Luminophore, which is how a
simulation meets the bug. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys
import warnings

import numpy as np

warnings.simplefilter("ignore")
import pvtrace
from pvtrace import Distribution, Luminophore, Ray

rng = np.random.default_rng(0)
p = rng.uniform(0, 1, 200000)

# The report: exp(-x) on [0, 5], 200 narrow steps up to x = 1 and 19 wide ones after it. Expected: the exact integrals.
x = np.concatenate([np.linspace(0, 1, 200, endpoint=False), np.linspace(1, 5, 20)])
report = Distribution(x, np.exp(-x))
total = 1 - np.exp(-5)
mean, upto1 = (1 - 6 * np.exp(-5)) / total, (1 - np.exp(-1)) / total

even_x = np.linspace(0, 5, 2000)
even = Distribution(even_x, np.exp(-even_x))

# Flat between 500 and 700 nm, with points at 500, 510, 520 and 700. Expected by hand: half the light is below 600 nm.
nm = np.array([500.0, 510.0, 520.0, 700.0])
flat = Distribution(nm, np.ones(4))

dye = Luminophore(np.column_stack((nm, np.ones(4))), emission=np.column_stack((nm, np.ones(4))), quantum_yield=1.0)
np.random.seed(0)
ray = Ray(position=(0.0, 0.0, 0.0), direction=(0.0, 0.0, 1.0), wavelength=505.0)
emitted = np.array([dye.emit(ray, method="full").wavelength for _ in range(20000)])

checks = [
    ("report: lookup(1.0)", report.lookup(1.0), upto1, 0.002),
    ("report: mean of 200000 samples", report.sample(p).mean(), mean, 0.01),
    ("same function, even grid: lookup(1.0)", even.lookup(1.0), upto1, 0.002),
    ("same function, even grid: mean", even.sample(p).mean(), mean, 0.01),
    ("flat 500-700 nm: lookup(600)", flat.lookup(600.0), 0.5, 1e-9),
    ("flat 500-700 nm: sample(0.5)", flat.sample(0.5), 600.0, 1e-9),
    ("flat 500-700 nm: mean of 20000 rays from Luminophore.emit", emitted.mean(), 600.0, 2.0),
]

ok = True
for name, value, expected, tol in checks:
    good = abs(value - expected) <= tol
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {value:.3f}, expected {expected:.3f} within {tol:g}")

print("pvtrace from", pvtrace.__file__)
sys.exit(0 if ok else 1)
