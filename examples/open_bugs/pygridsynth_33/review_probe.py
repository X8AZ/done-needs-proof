"""Inputs tried by the second agent, beyond the report and reproduce.py. Exit 0 = nothing wrong, exit 1 = something is.

Run on both versions with `python check_patch.py review_probe.py`; output in review_probe.txt.
Needs mpmath 1.3.0 (with 1.4.1 the two-qubit code stops with a TypeError, patch or no patch).
Circuits are multiplied out here with numpy, not with the project's own matrix code. Seeds are fixed.
"""

import itertools
import math
import random
import sys

import mpmath
import numpy as np

import pygridsynth
from pygridsynth.domega_unitary import DOmegaUnitary
from pygridsynth.gridsynth import gridsynth_gates
from pygridsynth.mixed_synthesis import mixed_synthesis_sequential
from pygridsynth.multi_qubit_unitary_approximation import approximate_multi_qubit_unitary
from pygridsynth.normal_form import Clifford, NormalForm, Syllable
from pygridsynth.quantum_circuit import QuantumCircuit
from pygridsynth.quantum_gate import HGate, SGate, SXGate, TGate, WGate
from pygridsynth.synthesis_of_cliffordT import decompose_domega_unitary
from pygridsynth.unitary_approximation import approximate_one_qubit_unitary

w = np.exp(1j * np.pi / 4)
M = {"H": np.array([[1, 1], [1, -1]]) / math.sqrt(2), "S": np.diag([1, 1j]), "T": np.diag([1, w]),
     "X": np.array([[0, 1], [1, 0]]), "W": w * np.eye(2)}
G = {"H": HGate, "S": SGate, "T": TGate, "X": SXGate}
H, S, X = M["H"], M["S"], M["X"]
rnd = random.Random(1)
all_wrong = []


def report(name, wrong, total, extra=""):
    all_wrong.append(wrong)
    print(f"{name}: {wrong} wrong of {total}", extra)


def mat(word):
    u = np.eye(2, dtype=complex)
    for c in word:
        u = u @ M[c]
    return u


def cm(circuit):
    return mat(circuit.to_simple_str()) * np.exp(1j * float(circuit.phase))


def nf(word, phase=0, wire=0):
    gates = [WGate() if c == "W" else G[c](wire) for c in word]
    return NormalForm.from_circuit(QuantumCircuit(phase, gates))


def off(a, b):
    return not np.allclose(a, b, atol=1e-8)


def rz(a):
    return np.diag([np.exp(-0.5j * a), np.exp(0.5j * a)])


def distance(u, v):
    return math.sqrt(max(0, 1 - (abs(np.trace(u.conj().T @ v)) / len(u)) ** 2))


def su(u):
    return u / complex(np.linalg.det(u)) ** (1 / len(u))


def arr(m):
    return np.array(m.tolist(), dtype=complex)


words = [x for n in range(1, 7) for x in itertools.product("HSTXW", repeat=n)]
report("1 every H/S/T/X/W word of length 1 to 6", sum(off(mat(x), cm(nf(x).to_circuit([0]))) for x in words), len(words))

words = ["".join(rnd.choice("HSTXW") for _ in range(300)) for _ in range(500)]
report("2 random words of length 300", sum(off(mat(x), cm(nf(x).to_circuit([0]))) for x in words), len(words))

wrong = total = 0
for a, b, c, d in itertools.product(range(3), range(2), range(4), range(8)):
    for start in ([], [Syllable.T], [Syllable.HT], [Syllable.SHT], [Syllable.T, Syllable.HT]):
        form = NormalForm(list(start), Clifford(a, b, c, d))
        before = cm(form.to_circuit([0]))
        form._append_gate(TGate(0))
        total += 1
        wrong += off(before @ M["T"], cm(form.to_circuit([0])))
report("3 all 192 Clifford values after 5 beginnings, then one T", wrong, total)

forms = {}
for n in range(7):
    for x in itertools.product("HSTX", repeat=n):
        forms.setdefault(tuple(np.round(mat(x).ravel(), 6) + 0.0), set()).add(repr(nf(x)))
report("4 unitaries with more than one normal form, words up to length 6", sum(len(v) > 1 for v in forms.values()), len(forms))

words = ["".join(x) for n in range(1, 9) for x in itertools.product("HST", repeat=n)]
bad = [x for x in words if off(mat(x), cm(nf(x).to_circuit([0])))]
report("5 words with no X gate, length 1 to 8", len(bad), len(words), "shortest: " + bad[0] if bad else "")

words = list(itertools.product("HSTX", repeat=4))
report("6 phase 0.7 on wire 3", sum(off(mat(x) * np.exp(0.7j), cm(nf(x, 0.7, 3).to_circuit([3]))) for x in words), len(words))

wrong = 0
for _ in range(300):
    x = "".join(rnd.choice("HSTX") for _ in range(rnd.randint(1, 30)))
    wrong += off(mat(x), cm(decompose_domega_unitary(DOmegaUnitary.from_gates(x), wires=[0])))
report("7 decompose_domega_unitary on exact words", wrong, 300)

angles = [k / 7 for k in range(1, 11)] + [k * math.pi / 4 + d for k in range(9) for d in (0, 1e-3)] + [-1.3, math.pi - 1e-6]
wrong = 0
for angle, eps in itertools.product(angles, ("1e-3", "1e-8")):
    wrong += np.linalg.norm(rz(angle) - mat(gridsynth_gates(mpmath.mpf(angle), mpmath.mpf(eps))), 2) > 1.01 * float(eps)
report("8 gridsynth_gates", wrong, 2 * len(angles))

targets = {"X Rz(.3)": X @ rz(0.3), "Rz(.3) X": rz(0.3) @ X, "Y": 1j * X @ np.diag([1, -1]), "H Rz(1.1)": H @ rz(1.1),
           "Rz(1.1) H": rz(1.1) @ H, "Rz(.4) H Rz(1.1)": rz(0.4) @ H @ rz(1.1), "H Rz(.5) H": H @ rz(0.5) @ H,
           "H S Rz(.001)": H @ S @ rz(0.001), "S H Rz(2)": S @ H @ rz(2)}
for options in ({}, {"up_to_phase": True}, {"decompose_partially": True}):
    for eps in ("1e-3", "1e-6"):
        bad = []
        for name, u in targets.items():
            out = approximate_one_qubit_unitary(mpmath.matrix(su(u).tolist()), eps, wires=[0], **options)
            v = cm(out[0]) @ (rz(float(out[1].theta)) if "decompose_partially" in options else np.eye(2))
            if distance(su(u), v) > 2 * float(eps):
                bad.append(name)
        report(f"9 one-qubit targets, {options or 'default options'}, epsilon {eps}", len(bad), len(targets), ", ".join(bad))

rng = np.random.default_rng(5)
cx = np.eye(4)[[0, 1, 3, 2]]
targets = {"(H S Rz(.001)) x (H S Rz(1.1))": np.kron(H @ S @ rz(0.001), H @ S @ rz(1.1)),
           "(X Rz(.3)) x (S H Rz(2))": np.kron(X @ rz(0.3), S @ H @ rz(2)),
           "(H x H S) CX (Rz(.7) x Rz(.002))": np.kron(H, H @ S) @ cx @ np.kron(rz(0.7), rz(0.002))}
targets.update({"CZ": np.diag([1, 1, 1, -1]), "CX": cx})
for i in range(5):
    targets[f"random {i}"] = np.linalg.qr(rng.normal(size=(4, 4)) + 1j * rng.normal(size=(4, 4)))[0]
for name, u in targets.items():
    circuit, _ = approximate_multi_qubit_unitary(mpmath.matrix(su(u).tolist()), 2, "1e-3")
    d = distance(su(u), arr(circuit.to_complex_matrix(2)))
    report(f"10 two-qubit target {name}, epsilon 1e-3", int(d > 0.01), 1, f"distance {d:.1g}")

for name, u in {"H S Rz(.001)": H @ S @ rz(0.001), "S H Rz(2)": S @ H @ rz(2), "H Rz(1.1)": H @ rz(1.1)}.items():
    circuits = mixed_synthesis_sequential(mpmath.matrix(su(u).tolist()), 1, 1e-3, 16, seed=1)[0]
    wrong = sum(distance(su(u), cm(c)) > 0.01 for c in circuits)
    report(f"11 mixed_synthesis_sequential, {name}, circuits", wrong, len(circuits))
print("pygridsynth from", pygridsynth.__file__)
sys.exit(1 if any(all_wrong) else 0)
