"""Behaviour beside the reported cases. Printed for reading; run with and without the patch (output in other_inputs.txt)."""

import time

import numpy as np
from qscope.core.quantum_state import QuantumState
from qscope.noise import DepolarizingNoise
from qscope.noise.stochastic_sampler import StochasticNoiseSampler

X = np.array([[0, 1], [1, 0]], dtype=complex)


class Kraus:
    def __init__(self, *operators):
        self.operators = operators

    def get_kraus_operators(self):
        return list(self.operators)


def flipped(operator, num_qubits, qubits):
    state = QuantumState(num_qubits)
    StochasticNoiseSampler(Kraus(operator)).apply_stochastic_noise(state, qubits)
    return f"qubits found in 1: {[q for q in range(num_qubits) if state.get_measurement_probability(q, 1) > 0.5]}"


def wide():
    state = QuantumState(12)
    start = time.perf_counter()
    StochasticNoiseSampler(DepolarizingNoise(0.1)).apply_stochastic_noise(state, [0, 1])
    return "under 1 s" if time.perf_counter() - start < 1 else "1 s or more"


def exact_noise_qubit():
    state = QuantumState(3)
    DepolarizingNoise(1.0).apply(state, [0])
    populations = np.diag(state.density_matrix).real
    return f"qubits disturbed: {[q for q in range(3) if sum(populations[i] for i in range(8) if i >> q & 1) > 0.1]}"


for name, run in [
    ("X, qubits=None, 3 qubits", lambda: flipped(X, 3, None)),
    ("X, qubits=[0, 2], 3 qubits", lambda: flipped(X, 3, [0, 2])),
    ("X, qubits=[], 3 qubits", lambda: flipped(X, 3, [])),
    ("X on operator qubit 0, qubits=[1, 0], 2 qubits", lambda: flipped(np.kron(np.eye(2), X), 2, [1, 0])),
    ("whole-system operator, qubits=[0], 2 qubits", lambda: flipped(np.kron(np.eye(2), X), 2, [0])),
    ("two-qubit operator, qubits=[0], 3 qubits", lambda: flipped(np.eye(4), 3, [0])),
    ("two-qubit operator, qubits=[0, 1, 2], 4 qubits", lambda: flipped(np.eye(4), 4, [0, 1, 2])),
    ("12-qubit state, noise on two qubits", wide),
    ("NOT changed by the patch: exact DepolarizingNoise(1.0).apply(state, [0]), 3 qubits", exact_noise_qubit),
]:
    try:
        print(f"{name}: {run()}")
    except (ValueError, IndexError, MemoryError) as error:
        print(f"{name}: {type(error).__name__}: {error}")
