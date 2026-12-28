"""qscope issue 27: StochasticNoiseSampler on several qubits. Exit 0 when every line is ok, 1 otherwise."""

import sys
from pathlib import Path

import numpy as np
import qscope
from qscope import QuantumCircuit
from qscope.core.quantum_state import QuantumState
from qscope.noise import DepolarizingNoise
from qscope.noise.stochastic_sampler import StochasticNoiseSampler, run_with_stochastic_noise

I, X = np.eye(2, dtype=complex), np.array([[0, 1], [1, 0]], dtype=complex)


class Kraus:
    def __init__(self, *operators):
        self.operators = operators

    def get_kraus_operators(self):
        return list(self.operators)


def random_state(num_qubits, seed):
    rng = np.random.default_rng(seed)
    dim = 2**num_qubits
    return QuantumState(num_qubits, rng.normal(size=dim) + 1j * rng.normal(size=dim))


def full_matrix(operator, targets, num_qubits):
    """The expected matrix, entry by entry: qubit q is bit q of the index, operator qubit j is targets[j]."""
    dim = 2**num_qubits
    pick = lambda index: sum(((index >> q) & 1) << j for j, q in enumerate(targets))
    rest = lambda index: [(index >> q) & 1 for q in range(num_qubits) if q not in targets]
    return np.array(
        [[operator[pick(r), pick(c)] if rest(r) == rest(c) else 0 for c in range(dim)] for r in range(dim)]
    )


def report():
    state = QuantumState(3)
    StochasticNoiseSampler(Kraus(np.eye(4, dtype=complex))).apply_stochastic_noise(state, qubits=[0, 1])
    return np.allclose(state.state_vector, QuantumState(3).state_vector), "the state is unchanged"


def two_qubit_operator():
    right, total = 0, 0
    for a in range(3):
        for b in set(range(3)) - {a}:
            rng = np.random.default_rng(10 * a + b)
            unitary, _ = np.linalg.qr(rng.normal(size=(4, 4)) + 1j * rng.normal(size=(4, 4)))
            state = random_state(3, a + b)
            expected = full_matrix(unitary, [a, b], 3) @ state.state_vector
            StochasticNoiseSampler(Kraus(unitary)).apply_stochastic_noise(state, qubits=[a, b])
            total += 1
            right += np.allclose(state.state_vector, expected)
    return right == total, f"{right} of {total} ordered pairs right"


def right_qubit():
    right = 0
    for qubit in range(3):
        state = QuantumState(3)
        StochasticNoiseSampler(Kraus(X)).apply_stochastic_noise(state, qubits=[qubit])
        right += np.isclose(state.get_measurement_probability(qubit, 1), 1)
    return right == 3, f"{right} of 3 qubits right"


def independent_flips():
    np.random.seed(0)
    p, shots, counts = 0.3, 20000, np.zeros(4)
    sampler = StochasticNoiseSampler(Kraus(np.sqrt(1 - p) * I, np.sqrt(p) * X))
    for _ in range(shots):
        state = QuantumState(2)
        sampler.apply_stochastic_noise(state, qubits=[0, 1])
        counts[np.argmax(np.abs(state.state_vector))] += 1
    freq = counts / shots
    return np.allclose(freq, [0.49, 0.21, 0.21, 0.09], atol=0.02), (
        f"none, first, second, both flipped: {np.round(freq, 2).tolist()}; expected [0.49, 0.21, 0.21, 0.09]"
    )


def against_density_matrix():
    """Averaged sampled depolarizing noise on all qubits against the project's own exact apply()."""
    np.random.seed(0)
    start, noise, shots = random_state(2, 5), DepolarizingNoise(0.3), 20000
    average = np.zeros((4, 4), dtype=complex)
    for _ in range(shots):
        state = start.copy()
        StochasticNoiseSampler(noise).apply_stochastic_noise(state, qubits=[0, 1])
        average += np.outer(state.state_vector, state.state_vector.conj()) / shots
    exact = start.copy()
    noise.apply(exact, [0, 1])
    error = np.abs(average - exact.density_matrix).max()
    return error < 0.02, f"largest difference {error:.2f}; limit 0.02"


def circuit_fidelity():
    """run_with_stochastic_noise against density matrices built here with full_matrix, one qubit after the other."""
    np.random.seed(0)
    circuit, p = QuantumCircuit(3), 0.1
    circuit.h(0)
    circuit.cnot(0, 1)
    circuit.toffoli(0, 1, 2)
    paulis = X, np.array([[0, -1j], [1j, 0]]), np.diag([1, -1])
    ideal = np.eye(8)[0].astype(complex)
    rho = np.outer(ideal, ideal)
    for gate in circuit.gates:
        unitary = full_matrix(gate.matrix, gate.qubits, 3)
        ideal, rho = unitary @ ideal, unitary @ rho @ unitary.conj().T
        for qubit in gate.qubits:
            flips = [full_matrix(pauli, [qubit], 3) for pauli in paulis]
            rho = (1 - p) * rho + p / 3 * sum(f @ rho @ f.conj().T for f in flips)
    exact = (ideal.conj() @ rho @ ideal).real
    sampled = run_with_stochastic_noise(circuit, DepolarizingNoise(p), shots=4000)["fidelity"]
    return abs(sampled - exact) < 0.03, f"fidelity {sampled:.2f}; exact {exact:.2f}"


all_ok = True
for name, check in [
    ("the report's example", report),
    ("two-qubit operator, 3-qubit state", two_qubit_operator),
    ("X noise lands on the qubit asked for", right_qubit),
    ("30% bit flips on two qubits are independent", independent_flips),
    ("sampled depolarizing noise matches apply()", against_density_matrix),
    ("circuit h, cnot, toffoli with 10% depolarizing", circuit_fidelity),
]:
    try:
        ok, detail = check()
    except ValueError as error:
        ok, detail = False, f"ValueError: {error}"
    all_ok &= bool(ok)
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")

print(f"qscope from {Path(qscope.__file__).resolve().parents[1]}")
sys.exit(not all_ok)
