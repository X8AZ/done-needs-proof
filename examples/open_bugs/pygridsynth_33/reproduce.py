"""quantum-programming/pygridsynth issue 33: NormalForm.from_circuit changes the unitary when an X comes before the first T.

The two examples from the report, then every H/S/T/X sequence of length 1 to 5 (1364 circuits).
Run with any Python that has pygridsynth installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import itertools
import math
import sys

import mpmath
import numpy as np

import pygridsynth
from pygridsynth.multi_qubit_unitary_approximation import approximate_multi_qubit_unitary
from pygridsynth.normal_form import NormalForm
from pygridsynth.quantum_circuit import QuantumCircuit
from pygridsynth.quantum_gate import HGate, SGate, SXGate, TGate

GATES = {"H": HGate, "S": SGate, "T": TGate, "X": SXGate}  # SXGate holds the Pauli X matrix


def matrix(circuit):
    return np.array(circuit.to_complex_matrix(1).tolist(), dtype=complex)


def overlap(u, v):
    return abs(np.trace(u.conj().T @ v)) / 2


def normal_form(word):
    circuit = QuantumCircuit(args=[GATES[g](0) for g in word])
    return circuit, NormalForm.from_circuit(circuit).to_circuit(wires=[0])


def report(good, text):
    print("ok  " if good else "FAIL", text)
    return good


ok = True

circuit, normal = normal_form("XT")
value = overlap(matrix(circuit), matrix(normal))
ok &= report(value > 1 - 1e-9, f"X T has normal form {normal.to_simple_str()}, overlap {value:.4f}, expected 1.0000")

h = np.array([[1, 1], [1, -1]]) / math.sqrt(2)
s = np.diag([1, 1j])
for angle in (0.0, 0.001):
    target = h @ s @ np.diag([np.exp(-0.5j * angle), np.exp(0.5j * angle)])
    result, _ = approximate_multi_qubit_unitary(mpmath.matrix(target.tolist()), 1, "1e-3")
    value = overlap(target, matrix(result))
    ok &= report(value > 1 - 1e-6, f"target H S Rz({angle}): {len(result)} gates, overlap {value:.4f}, expected 1.0000")

for length in range(1, 6):
    words = list(itertools.product("HSTX", repeat=length))
    # The whole matrix is compared, so a wrong global phase counts as a mismatch too.
    wrong = sum(not np.allclose(*map(matrix, normal_form(word)), atol=1e-9) for word in words)
    ok &= report(wrong == 0, f"length {length}: {wrong} of {len(words)} sequences change, expected 0")

print("pygridsynth from", pygridsynth.__file__)
sys.exit(0 if ok else 1)
