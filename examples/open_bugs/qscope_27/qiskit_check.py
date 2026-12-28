"""Is the exact fidelity in NOTE.md's last table row right? Computed by Qiskit, without qscope. Exit 0 if so."""

import sys
from pathlib import Path

import numpy as np
from qiskit import QuantumCircuit
from qiskit.quantum_info import DensityMatrix, Kraus, Statevector, state_fidelity

p = 0.1
X, Y, Z = np.array([[0, 1], [1, 0]]), np.array([[0, -1j], [1j, 0]]), np.diag([1, -1])
noise = Kraus([np.sqrt(1 - p) * np.eye(2), *(np.sqrt(p / 3) * k for k in (X, Y, Z))])

ideal = Statevector.from_label("000")
noisy = DensityMatrix(ideal)
for gate, *qubits in [("h", 0), ("cx", 0, 1), ("ccx", 0, 1, 2)]:
    step = QuantumCircuit(3)
    getattr(step, gate)(*qubits)
    ideal, noisy = ideal.evolve(step), noisy.evolve(step)
    for qubit in qubits:
        noisy = noisy.evolve(noise, [qubit])
exact = state_fidelity(ideal, noisy)

row = next(r for r in Path(__file__).with_name("NOTE.md").read_text().splitlines() if r.startswith("| fidelity of `h, cnot"))
stated = row.strip("| ").split("|")[-1].strip()
print(f"h, cnot, toffoli with 10% depolarizing: Qiskit {exact:.3f}; NOTE.md says {stated}")
sys.exit(f"{exact:.2f}" != stated)
