"""Inputs a second agent tried on the patch. Expected values are built here, not taken from the patched code.

Run through check_patch.py: exit 1 before the patch, 0 after it (the command is in claims.json).
"""

import sys
from pathlib import Path

import numpy as np
import qscope
from qscope import QuantumCircuit
from qscope.core.quantum_state import QuantumState
from qscope.noise import AmplitudeDamping, DepolarizingNoise
from qscope.noise.stochastic_sampler import StochasticNoiseSampler, run_with_stochastic_noise

I, X, Y, Z = np.eye(2), np.array([[0, 1], [1, 0]]), np.array([[0, -1j], [1j, 0]]), np.diag([1, -1])


class Kraus:
    def __init__(self, *operators):
        self.operators = [np.asarray(k, dtype=complex) for k in operators]

    def get_kraus_operators(self):
        return self.operators


def damping(gamma):
    return [np.diag([1, np.sqrt(1 - gamma)]), np.array([[0, np.sqrt(gamma)], [0, 0]])]


def depolarizing(p):
    return [np.sqrt(1 - p) * I, *(np.sqrt(p / 3) * k for k in (X, Y, Z))]


def random_state(n, seed):
    rng = np.random.default_rng(seed)
    return QuantumState(n, rng.normal(size=2**n) + 1j * rng.normal(size=2**n))


def random_unitary(k, seed):
    rng = np.random.default_rng(seed)
    return np.linalg.qr(rng.normal(size=(2**k, 2**k)) + 1j * rng.normal(size=(2**k, 2**k)))[0]


def full_matrix(operator, targets, n):
    """Qubit q is bit q of the index; operator qubit j is targets[j]."""
    pick = lambda i: sum((i >> q & 1) << j for j, q in enumerate(targets))
    mask = sum(1 << q for q in range(n) if q not in targets)
    size = range(2**n)
    return np.array([[operator[pick(r), pick(c)] if r & mask == c & mask else 0 for c in size] for r in size])


def exact_channel(rho, kraus, targets, n):
    full = [full_matrix(k, targets, n) for k in kraus]
    return sum(k @ rho @ k.conj().T for k in full)


def largest_error(kraus, qubits, groups, n, shots=8000):
    """Average of sampled states against the exact channel applied to each group of targets in turn."""
    np.random.seed(1)
    start = random_state(n, 7)
    psi = start.state_vector / np.linalg.norm(start.state_vector)
    exact = np.outer(psi, psi.conj())
    for targets in groups:
        exact = exact_channel(exact, kraus, targets, n)
    average = np.zeros_like(exact)
    for _ in range(shots):
        state = QuantumState(n, psi)
        StochasticNoiseSampler(Kraus(*kraus)).apply_stochastic_noise(state, qubits)
        average += np.outer(state.state_vector, state.state_vector.conj()) / shots
    return np.abs(average - exact).max()


def close(kraus, qubits, groups, n):
    error = largest_error(kraus, qubits, groups, n)
    return error < 0.03, "within 0.03 of the exact channel" if error < 0.03 else f"off by {error:.2f}"


def unitary_on(n, targets, seed):
    unitary, state = random_unitary(len(targets), seed), random_state(n, seed)
    expected = full_matrix(unitary, targets, n) @ state.state_vector
    StochasticNoiseSampler(Kraus(unitary)).apply_stochastic_noise(state, targets)
    ok = np.allclose(state.state_vector, expected)
    return ok, "right" if ok else "wrong state"


def circuit_fidelity(gates, n, p):
    np.random.seed(2)
    circuit = QuantumCircuit(n)
    for name, *qubits in gates:
        getattr(circuit, name)(*qubits)
    ideal = np.eye(2**n)[0]
    rho = np.outer(ideal, ideal)
    for gate in circuit.gates:
        unitary = full_matrix(gate.matrix, gate.qubits, n)
        ideal, rho = unitary @ ideal, unitary @ rho @ unitary.conj().T
        for qubit in gate.qubits:
            rho = exact_channel(rho, depolarizing(p), [qubit], n)
    exact = (ideal.conj() @ rho @ ideal).real
    sampled = run_with_stochastic_noise(circuit, Kraus(*depolarizing(p)), shots=3000)["fidelity"]
    return abs(sampled - exact) < 0.04, f"fidelity {sampled:.2f}; exact {exact:.2f}"


def measured_counts():
    """X on qubit 0 then certain decay after it: qubit 0 must be read as 0, never 1."""
    circuit = QuantumCircuit(3, 3)
    circuit.x(0)
    circuit.measure_all()
    counts = run_with_stochastic_noise(circuit, Kraus(*damping(1.0)), shots=50)["counts"]
    return counts == {"000": 50}, f"counts {counts}"


CORRELATED = [np.sqrt(0.7) * np.eye(4), np.sqrt(0.2) * np.kron(X, Z), np.sqrt(0.1) * np.kron(I, Y)]

all_ok = True
for name, check in [
    ("three-qubit unitary on [3, 0, 2] of 4", lambda: unitary_on(4, [3, 0, 2], 11)),
    ("two-qubit unitary on [4, 1] of 5", lambda: unitary_on(5, [4, 1], 12)),
    ("two-qubit unitary on [1, 0] of 2", lambda: unitary_on(2, [1, 0], 13)),
    ("amplitude damping 0.4 on [0, 2] of 3", lambda: close(damping(0.4), [0, 2], [[0], [2]], 3)),
    ("amplitude damping 0.4 on [1] of 2", lambda: close(damping(0.4), [1], [[1]], 2)),
    ("correlated two-qubit Pauli channel on [2, 0] of 3", lambda: close(CORRELATED, [2, 0], [[2, 0]], 3)),
    ("depolarizing 0.5, qubits=None, 3 qubits", lambda: close(depolarizing(0.5), None, [[0], [1], [2]], 3)),
    ("depolarizing 0.5, qubits=(2, 1) as a tuple", lambda: close(depolarizing(0.5), (2, 1), [[2], [1]], 3)),
    ("circuit h, cnot(2, 0), swap(0, 1), 20% noise", lambda: circuit_fidelity([("h", 2), ("cnot", 2, 0), ("swap", 0, 1)], 3, 0.2)),
    ("circuit h on qubit 0 of 3, 20% noise", lambda: circuit_fidelity([("h", 0), ("h", 0)], 3, 0.2)),
    ("counts after certain decay of qubit 0 of 3", measured_counts),
]:
    try:
        ok, detail = check()
    except (ValueError, IndexError) as error:
        ok, detail = False, type(error).__name__
    all_ok &= bool(ok)
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")

print("-- for reading, not judged")
for name, qubits in [("[3]", [3]), ("[-1]", [-1]), ("[0, 0]", [0, 0])]:
    state = QuantumState(3)
    try:
        StochasticNoiseSampler(Kraus(X)).apply_stochastic_noise(state, qubits)
        found = f"state index {int(np.argmax(np.abs(state.state_vector)))}"
    except (ValueError, IndexError) as error:
        found = type(error).__name__
    print(f"     X on qubits={name} of 3: {found}")

circuit = QuantumCircuit(3, noise_model=DepolarizingNoise(0.1))
circuit.h(0)
circuit.cnot(0, 1)
circuit.toffoli(0, 1, 2)
print(f"     circuit.run (density matrix) for h, cnot, toffoli, 10% noise: fidelity {circuit.run(1)['fidelity']:.2f}")
state = qscope.noise.QuantumState(3, use_density_matrix=True)
state.apply_gate(X.astype(complex), [0])
print(f"     density-matrix state after X on qubit 0 of 3: index {int(np.argmax(np.diag(state.density_matrix).real))}")
circuit = QuantumCircuit(1)
circuit.x(0)
print(f"     sampled AmplitudeDamping(0.9) after X: fidelity {run_with_stochastic_noise(circuit, AmplitudeDamping(0.9), 20)['fidelity']:.2f}")

print(f"qscope from {Path(qscope.__file__).resolve().parents[1]}")
sys.exit(not all_ok)
