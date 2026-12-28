"""qclib issue 221: LdMcSpecialUnitary with no control qubits. Exit 0 when every line is ok, 1 otherwise."""

import sys
from pathlib import Path

import numpy as np
import qclib
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Operator, random_unitary

from qclib.gates.ldmcsu import LdMcSpecialUnitary


def random_su2(seed):
    matrix = random_unitary(2, seed=seed).data
    return matrix / np.sqrt(np.linalg.det(matrix))


def definition(matrix, num_controls=0):
    return LdMcSpecialUnitary(matrix, num_controls).definition


def on_second_qubit(matrix):
    circuit = QuantumCircuit(2)
    LdMcSpecialUnitary.ldmcsu(circuit, matrix, [], circuit.qubits[1])
    return transpile(circuit, basis_gates=["rz", "sx", "cx"])


def controlled(matrix, num_controls):
    """The expected matrix: `matrix` on the last qubit when all controls are 1 (qiskit's qubit order)."""
    full = np.eye(2 ** (num_controls + 1), dtype=complex)
    rows = [2**num_controls - 1, 2 ** (num_controls + 1) - 1]
    full[np.ix_(rows, rows)] = matrix
    return full


report = np.array([[0, 1], [-1, 0]], dtype=complex)
many = [random_su2(seed) for seed in range(100)]
cases = [
    ("the report's matrix, 0 controls", [report], definition, lambda u: u),
    ("100 random SU(2) matrices, 0 controls", many, definition, lambda u: u),
    ("the same through ldmcsu() and transpile", many, on_second_qubit, lambda u: np.kron(u, np.eye(2))),
    ("the same with 1 control", many, lambda u: definition(u, 1), lambda u: controlled(u, 1)),
    ("the same with 3 controls", many, lambda u: definition(u, 3), lambda u: controlled(u, 3)),
]

all_ok = True
for name, matrices, build, expected in cases:
    right, errors = 0, set()
    for matrix in matrices:
        try:
            right += np.allclose(Operator(build(matrix)).data, expected(matrix))
        except Exception as error:  # qiskit wraps the TypeError in its own error when transpiling
            errors.add(f"{type(error).__name__}: {error}")
    ok = right == len(matrices)
    all_ok &= ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {right} of {len(matrices)} right" + "".join(f"; {e}" for e in sorted(errors)))

print(f"qclib from {Path(qclib.__file__).resolve().parents[1]}")
sys.exit(not all_ok)
