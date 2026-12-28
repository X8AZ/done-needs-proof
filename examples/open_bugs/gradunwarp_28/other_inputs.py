"""gradunwarp #28: more inputs for eval_siemens_jacobian_mult. Exit 0 if all are right, 1 if any is wrong.

Smooth displacement fields with hand-written derivatives, on grids of different shape and spacing. The right answer is
numpy's determinant of I + dF at every interior grid point; 2 % is allowed for the finite differences.
Then the dummy coefficient file from the project's own tests, given as argument 1.
"""
import sys

import numpy as np

from gradunwarp.core import coeffs
from gradunwarp.core.unwarp_resample import eval_siemens_jacobian_mult, eval_spherical_harmonics
from gradunwarp.core.utils import CoordsVector as CV

rng = np.random.default_rng(28)
wrong = worst = 0
N = 200
for _ in range(N):
    shape = rng.integers(20, 40, 3)
    d = rng.uniform(.5, 2., 3) / 20
    x, y, z = np.meshgrid(*[np.arange(n) * h for n, h in zip(shape, d)])
    w = rng.uniform(-1, 1, (3, 3))
    ph = rng.uniform(0, 6, 3)
    a = rng.uniform(.05, .3, 3)
    arg = [w[i, 0] * x + w[i, 1] * y + w[i, 2] * z + ph[i] for i in range(3)]
    F = CV(*[a[i] * np.sin(arg[i]) for i in range(3)])
    G = np.stack([np.stack([a[i] * np.cos(arg[i]) * w[i, j] for j in range(3)], -1) for i in range(3)], -2)
    true = np.linalg.det(np.eye(3) + G)
    got = eval_siemens_jacobian_mult(F, CV(*d))
    c = (slice(1, -1),) * 3
    err = np.abs(got[c] / true[c] - 1).max()
    worst = max(worst, err)
    wrong += err > .02
print("random smooth fields: %d of %d wrong, largest error %.1f %%" % (wrong, N, 100 * worst))

cf = coeffs.get_coefficients("siemens", sys.argv[1])
v = np.linspace(-150, 150, 61)
X = np.meshgrid(v, v, v)


def field(*xyz):
    return np.stack(eval_spherical_harmonics(cf, "siemens", CV(*xyz))[0], -1)


got = eval_siemens_jacobian_mult(CV(*np.moveaxis(field(*X), -1, 0)), CV(5., 5., 5.))
# Derivatives from evaluating the harmonics 0.01 mm to either side of each point: no array axes involved.
h = .01
step = np.eye(3) * h
true = np.linalg.det(np.eye(3) + np.stack(
    [(field(*[X[k] + s[k] for k in range(3)]) - field(*[X[k] - s[k] for k in range(3)])) / (2 * h) for s in step], -1))
r = np.sqrt(sum(q ** 2 for q in X))
for R in (50, 100):
    err, size = np.abs(got - true)[r <= R], np.abs(true - 1)[r <= R]
    wrong += err.max() > .001
    print("project's dummy coefficients, within %d mm: correction up to %.4f, mean %.4f; error up to %.4f, mean %.4f"
          % (R, size.max(), size.mean(), err.max(), err.mean()))

sys.exit(1 if wrong else 0)
