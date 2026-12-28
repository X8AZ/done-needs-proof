"""qiskit-community/qiskit-ionq issue 293: transpiling U to IonQ's native gates drops the global phase.

Run with any Python that has qiskit-ionq installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
The first case is the report's script. The others are more angles, symbolic angles and a Hadamard test.
Nothing is sent to IonQ: the backend object is only used as a transpile target.
"""

import sys

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit import Parameter
from qiskit.quantum_info import Operator, Statevector

import qiskit_ionq
from qiskit_ionq import IonQProvider
from qiskit_ionq.ionq_backend import IonQSimulatorBackend

native = IonQSimulatorBackend(IonQProvider(), gateset="native", num_qubits=1)


def u(*angles):
    circuit = QuantumCircuit(1)
    circuit.u(*angles, 0)
    return circuit


def compiled(circuit):
    return transpile(circuit, native, optimization_level=0)


def phase_error(got, want):
    """The factor between two operators, in units of pi; nan if they differ by more than a factor."""
    factor = np.trace(Operator(want).data.conj().T @ Operator(got).data) / 2
    same = np.isclose(abs(factor), 1, atol=1e-10)
    return np.angle(factor) / np.pi if same else np.nan


def numeric(*angles):
    return phase_error(compiled(u(*angles)), u(*angles))


def random_angles():
    rng = np.random.default_rng(293)
    errors = [numeric(*rng.uniform(-10, 10, 3)) for _ in range(200)]
    return max(errors, key=abs)


def symbolic():
    """Transpile first, bind the angles afterwards."""
    a, b, c = (Parameter(name) for name in "abc")
    values = {a: 0.1, b: 0.2, c: 0.3}
    circuit = u(a, b, c)
    return phase_error(compiled(circuit).assign_parameters(values), circuit.assign_parameters(values))


def hadamard_test():
    """Probability of reading 0 on the control qubit when the compiled U(0, 0, 0) is controlled; it should be 1."""
    circuit = QuantumCircuit(2)
    circuit.h(0)
    circuit.append(compiled(u(0, 0, 0)).to_gate().control(1), [0, 1])
    circuit.h(0)
    return Statevector(circuit).probabilities([0])[0]


ok = True
for name, value, want in (
    ("the report's U(0, 0, 0): phase error / pi", numeric(0, 0, 0), 0),
    ("U(0.25, 0.5, 0.75): phase error / pi", numeric(0.25, 0.5, 0.75), 0),
    ("largest of 200 random U: phase error / pi", random_angles(), 0),
    ("symbolic U, bound after transpiling: phase error / pi", symbolic(), 0),
    ("Hadamard test of U(0, 0, 0): probability of 0", hadamard_test(), 1),
):
    good = np.isclose(value, want, rtol=0, atol=1e-9)
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name} = {abs(value):.4f}, expected {want}")

print("qiskit_ionq from", qiskit_ionq.__file__)
sys.exit(0 if ok else 1)
