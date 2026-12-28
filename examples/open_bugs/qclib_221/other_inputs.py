"""Further checks with no control qubits: other uses of the gate, and the other two multi-controlled gates in qclib."""

import numpy as np
from qiskit.quantum_info import Operator, random_unitary

from qclib.gates.ldmcsu import LdMcSpecialUnitary, Ldmcsu
from qclib.gates.mcg import Mcg

matrices = [random_unitary(2, seed=seed).data for seed in range(100)]
matrices = [m / np.sqrt(np.linalg.det(m)) for m in matrices]
matrices += [np.eye(2, dtype=complex), -np.eye(2, dtype=complex), np.diag([1j, -1j]), np.array([[0, 1j], [1j, 0]])]


def count(name, build, expected=lambda u: u):
    right = identity = raised = 0
    for u in matrices:
        try:
            result = Operator(build(u)).data
        except Exception:
            raised += 1
            continue
        right += np.allclose(result, expected(u))
        identity += np.allclose(result, np.eye(len(result)))
    print(f"{name}: {right} of {len(matrices)} right, {raised} raised, {identity} gave the identity")


def one_control(u):
    return np.kron(np.eye(2), np.diag([1, 0])) + np.kron(u, np.diag([0, 1]))


count("LdMcSpecialUnitary", lambda u: LdMcSpecialUnitary(u, 0).definition)
count("LdMcSpecialUnitary, ctrl_state=''", lambda u: LdMcSpecialUnitary(u, 0, "").definition)
count("LdMcSpecialUnitary, inverse()", lambda u: LdMcSpecialUnitary(u, 0).inverse().definition, lambda u: u.conj().T)
count("LdMcSpecialUnitary, control(1)", lambda u: LdMcSpecialUnitary(u, 0).control(1), one_control)
count("Mcg", lambda u: Mcg(u, 0).definition)
count("Ldmcsu", lambda u: Ldmcsu(u, 0).definition)
