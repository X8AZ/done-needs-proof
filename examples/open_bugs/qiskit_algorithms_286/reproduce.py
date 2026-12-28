"""The report's example: UMDA.minimize counts 60 objective calls where 68 were made.

Exit 0 if every reported count equals the number of calls really made, 1 if not.
"""

import sys
from pathlib import Path

import numpy as np

import qiskit_algorithms
from qiskit_algorithms.optimizers import UMDA
from qiskit_algorithms.utils import algorithm_globals

calls = 0
counts = []


def objective(x):
    global calls
    calls += 1
    return float(np.dot(x, x))


def callback(nfev, _point, _value):
    counts.append((int(nfev), calls))


algorithm_globals.random_seed = 12345
result = UMDA(maxiter=3, size_gen=20, callback=callback).minimize(objective, x0=np.zeros(2))

print("callback (reported, really made):", counts)
print("result.nfev:", result.nfev)
print("calls really made:", calls)
print("best value:", repr(float(result.fun)))
print("qiskit_algorithms from", Path(qiskit_algorithms.__file__).resolve().parent.parent)
sys.exit(0 if result.nfev == calls and counts and all(a == b for a, b in counts) else 1)
