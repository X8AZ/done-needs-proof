"""UMDA over 216 settings: are the reported counts the calls really made, and is the search itself unchanged?

Prints a digest of every result.x and result.fun: it must be the same before and after the patch.
"""

import hashlib
import itertools
import sys
from pathlib import Path

import numpy as np

import qiskit_algorithms
from qiskit_algorithms.optimizers import UMDA
from qiskit_algorithms.utils import algorithm_globals

wrong_nfev = wrong_callback = total = stopped_early = 0
digest = hashlib.sha256()
grid = itertools.product((1, 2, 7, 20), (0.3, 0.5, 1.0), (1, 2, 5, 30), (1, 4), ("sphere", "constant", "noisy"))
for size_gen, alpha, maxiter, dim, kind in grid:
    if int(size_gen * alpha) == 0:
        continue  # nobody is selected: UMDA cannot run, with or without the patch
    total += 1
    calls, steps = 0, []
    noise = np.random.default_rng(1)

    def objective(x):
        global calls
        calls += 1
        return {"sphere": float(x @ x), "constant": 1.0, "noisy": float(x @ x + noise.normal())}[kind]

    def callback(nfev, _point, _value):
        steps.append(nfev == calls)

    algorithm_globals.random_seed = 7
    result = UMDA(maxiter, size_gen, alpha, callback).minimize(objective, np.zeros(dim))
    wrong_nfev += result.nfev != calls
    wrong_callback += not all(steps)
    stopped_early += len(steps) < maxiter
    digest.update(np.asarray(result.x).tobytes() + np.float64(result.fun).tobytes())

print(f"settings: {total}, stopped before maxiter: {stopped_early}")
print(f"result.nfev wrong: {wrong_nfev}")
print(f"a callback count wrong: {wrong_callback}")
print("digest of all x and fun:", digest.hexdigest()[:16])
print("qiskit_algorithms from", Path(qiskit_algorithms.__file__).resolve().parent.parent)
sys.exit(1 if wrong_nfev or wrong_callback else 0)
