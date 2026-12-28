"""The second agent's 16 inputs for UMDA's counts, none of them in reproduce.py or other_inputs.py.

Run it as: python check_patch.py review_inputs.py (in the environment given in NOTE.md).
"""

import hashlib
import sys
import warnings
from pathlib import Path

import numpy as np
from qiskit.circuit.library import RealAmplitudes
from qiskit.primitives import StatevectorEstimator, StatevectorSampler
from qiskit.quantum_info import SparsePauliOp

import qiskit_algorithms
from qiskit_algorithms import QAOA, VQD, VQE, SamplingVQE
from qiskit_algorithms.optimizers import UMDA
from qiskit_algorithms.state_fidelities import ComputeUncompute
from qiskit_algorithms.utils import algorithm_globals

warnings.simplefilter("ignore")
right = wrong = 0
digest = hashlib.sha256()


def show(name, reported, real):
    global right, wrong
    right += reported == real
    wrong += reported != real
    print(f"{'right' if reported == real else 'WRONG'} {name}: reported {reported}, real {real}")


def run(name, fun, x0, optimizer, hook=None):
    calls, reported, real = 0, [], []

    def objective(x):
        nonlocal calls
        calls += 1
        return fun(x)

    def callback(nfev, _point, _value):
        reported.append(nfev)
        real.append(calls)
        if hook:
            hook()

    algorithm_globals.random_seed = 3
    optimizer.callback = callback
    result = optimizer.minimize(objective, x0)
    digest.update(np.asarray(result.x, float).tobytes() + np.float64(result.fun).tobytes())
    show(name, reported[-3:] + [result.nfev], real[-3:] + [calls])
    if reported[:-3] != real[:-3]:
        print("  an earlier callback count was wrong too")


def sphere(x):
    return float(np.dot(x, x))


def grow():
    growing.size_gen += 5


def fails_at_30(x):
    seen.append(1)
    if len(seen) == 30:
        raise ValueError
    return sphere(x)


umda = UMDA(maxiter=4, size_gen=11, alpha=0.7)
run("1 population 11, alpha 0.7", sphere, np.zeros(3), umda)
run("2 the same optimizer again", sphere, np.zeros(3), umda)
umda.size_gen = 30
run("3 size_gen changed after construction", sphere, np.zeros(3), umda)
growing = UMDA(maxiter=4)
run("4 size_gen changed by the callback", sphere, np.zeros(2), growing, hook=grow)
run("5 x0 a float", lambda x: float((x[0] - 1) ** 2), 0.5, UMDA(maxiter=3))
run("6 one individual, one generation", sphere, np.zeros(2), UMDA(maxiter=1, size_gen=1, alpha=1.0))
run("7 the default settings", sphere, np.zeros(2), UMDA())
run("8 every value above 1e13", lambda x: 1e13 + sphere(x), np.zeros(2), UMDA(maxiter=20))
run("9 nan for some points", lambda x: float("nan") if x[0] > 3 else sphere(x), np.zeros(2), UMDA(maxiter=5))
run("10 dimension 40, population 200", lambda x: float(np.sum(np.sin(x) ** 2)), np.zeros(40), UMDA(6, 200, 0.9))
seen, failed = [], UMDA(maxiter=3)
try:
    failed.minimize(fails_at_30, np.zeros(2))
except ValueError:
    pass
run("11 after a run whose objective raised", sphere, np.zeros(2), failed)
run("12 rebuilt from settings", sphere, np.zeros(2), UMDA(**UMDA(maxiter=3, size_gen=9).settings))

# The algorithms that copy nfev into cost_function_evals; each calls its callback once per evaluation.
mixed = SparsePauliOp.from_list([("ZZ", 1.0), ("XI", 0.4), ("IZ", 0.3)])
diagonal = SparsePauliOp.from_list([("ZZ", 1.0), ("IZ", 0.3)])
algorithm_globals.random_seed = 5
steps = []


def step(*args):
    steps.append(args[-1])


def ansatz():
    return RealAmplitudes(2, reps=1)


result = VQE(StatevectorEstimator(), ansatz(), UMDA(maxiter=3), callback=step).compute_minimum_eigenvalue(mixed)
show("13 VQE cost_function_evals", result.cost_function_evals, len(steps))
for name, make in (
    ("14 SamplingVQE", lambda s: SamplingVQE(s, ansatz(), UMDA(maxiter=3), callback=step)),
    ("15 QAOA", lambda s: QAOA(s, UMDA(maxiter=3), callback=step)),
):
    steps.clear()
    result = make(StatevectorSampler(seed=1)).compute_minimum_eigenvalue(diagonal)
    show(f"{name} cost_function_evals", result.cost_function_evals, len(steps))
steps.clear()
fidelity = ComputeUncompute(StatevectorSampler(seed=1))
vqd = VQD(StatevectorEstimator(), fidelity, ansatz(), UMDA(maxiter=3), k=2, betas=[3], callback=step)
result = vqd.compute_eigenvalues(mixed)
show("16 VQD cost_function_evals", [int(n) for n in result.cost_function_evals], [steps.count(1), steps.count(2)])

print(f"right: {right}, wrong: {wrong}")
print("digest of x and fun, inputs 1 to 12:", digest.hexdigest()[:16])
print("qiskit_algorithms from", Path(qiskit_algorithms.__file__).resolve().parent.parent)
sys.exit(1 if wrong else 0)
