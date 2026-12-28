"""The reviewer's own inputs for LdMcSpecialUnitary with no control qubits. Exit 0 when every line is ok, 1 otherwise."""

import copy
import io
import pickle
import sys
from pathlib import Path

import numpy as np
import qclib
from qiskit import QuantumCircuit, QuantumRegister, qasm2, qpy, transpile
from qiskit.quantum_info import Operator, random_unitary

from qclib.gates.ldmcsu import LdMcSpecialUnitary, Ldmcsu
from qclib.gates.mcg import Mcg


def random_su2(seed):
    matrix = random_unitary(2, seed=seed).data
    return matrix / np.sqrt(np.linalg.det(matrix))


u, v = random_su2(7), random_su2(8)
rotation = np.array([[np.cos(1e-9), -np.sin(1e-9)], [np.sin(1e-9), np.cos(1e-9)]])


def gate(matrix=u, *ctrl_state):
    return LdMcSpecialUnitary(matrix, 0, *ctrl_state)


def built(matrix, *ctrl_state):
    return gate(matrix, *ctrl_state).definition


def circuit(*gates):
    qc = QuantumCircuit(1)
    for g in gates:
        qc.append(g, [0])
    return qc


def empty_register():
    controls, target = QuantumRegister(0), QuantumRegister(1)
    qc = QuantumCircuit(controls, target)
    LdMcSpecialUnitary.ldmcsu(qc, u, controls, target)
    return qc


def qpy_round_trip():
    file = io.BytesIO()
    qpy.dump(circuit(gate()), file)
    file.seek(0)
    return qpy.load(file)[0]


def qasm2_round_trip():
    text = qasm2.dumps(circuit(gate()))
    return qasm2.loads(text, custom_instructions=qasm2.LEGACY_CUSTOM_INSTRUCTIONS)


def source_changed_later():
    matrix = u.copy()
    g = gate(matrix)
    matrix[:] = 0
    return g.definition


def two_controls_added():
    full = np.eye(8, dtype=complex)
    full[np.ix_([3, 7], [3, 7])] = u
    return full


# name, what to build, then the expected matrix or the error that a wrong matrix should give
cases = [
    ("matrix given as a list", lambda: built(u.tolist()), u),
    ("integer matrix", lambda: built(np.array([[0, 1], [-1, 0]])), [[0, 1], [-1, 0]]),
    ("minus the identity (sign kept)", lambda: built(-np.eye(2)), -np.eye(2)),
    ("rotation by 1e-9", lambda: built(rotation), rotation),
    ("ctrl_state '0'", lambda: built(u, "0"), u),
    ("empty register as controls", empty_register, u),
    ("two gates in one circuit", lambda: circuit(gate(u), gate(v)), v @ u),
    ("power(3)", lambda: circuit(gate().power(3)), u @ u @ u),
    ("repeat(2)", lambda: circuit(gate().repeat(2)), u @ u),
    ("control(2)", lambda: gate().control(2), two_controls_added()),
    ("deepcopy", lambda: copy.deepcopy(gate()).definition, u),
    ("pickle", lambda: pickle.loads(pickle.dumps(gate())).definition, u),
    ("caller's array changed later", source_changed_later, u),
    ("qpy round trip", qpy_round_trip, u),
    ("OpenQASM 2 round trip (up to global phase)", qasm2_round_trip, u),
    ("transpile, level 3", lambda: transpile(circuit(gate()), basis_gates=["rz", "sx"], optimization_level=3), u),
    ("not unitary, determinant 1: diag(2, 0.5)", lambda: built(np.diag([2, 0.5])), ValueError),
    ("not unitary, determinant 1: shear", lambda: built(np.array([[1.0, 1.0], [0.0, 1.0]])), ValueError),
    ("determinant -1: X", lambda: built(np.array([[0, 1], [1, 0]])), ValueError),
]

all_ok = True
for name, build, expected in cases:
    try:
        result = Operator(build())
    except Exception as error:
        ok = isinstance(expected, type) and isinstance(error, expected)
        detail = f"{type(error).__name__}: {error}"
    else:
        if isinstance(expected, type):
            ok = False
        elif "global phase" in name:
            ok = result.equiv(Operator(np.array(expected)))
        else:
            ok = np.allclose(result.data, expected, rtol=0, atol=1e-10)
        detail = "the expected matrix" if ok else "another result"
    all_ok &= bool(ok)
    print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")

# For comparison, not counted in the exit code: saving gates that do have controls to qpy.
for gate_class in (LdMcSpecialUnitary, Mcg, Ldmcsu):
    for num_controls in (1, 3):
        qc = QuantumCircuit(num_controls + 1)
        qc.append(gate_class(u, num_controls), qc.qubits)
        try:
            qpy.dump(qc, io.BytesIO())
            detail = "saved"
        except Exception as error:
            detail = f"{type(error).__name__}: {error}"
        print(f"note {gate_class.__name__} with {num_controls} controls to qpy: {detail}")

print(f"qclib from {Path(qclib.__file__).resolve().parents[1]}")
sys.exit(not all_ok)
