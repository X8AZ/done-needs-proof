"""Which one-qubit targets come out wrong. Not part of the fix: it sizes the bug.

480 targets with a fixed seed, epsilon 1e-3, in four groups of 120. C runs over the 24 Clifford gates, 5 targets each.
Wrong = the distance sqrt(1 - overlap^2), which ignores a global phase, is above 0.01, ten times epsilon.
The first two groups were written first and found nothing. The last two, the shape used in the report, were added then.
"""

import math

import mpmath
import numpy as np

import pygridsynth
from pygridsynth.unitary_approximation import approximate_one_qubit_unitary

rng = np.random.default_rng(33)


def rotation(angle):
    axis = rng.normal(size=3)
    x, y, z = axis / np.linalg.norm(axis)
    return math.cos(angle / 2) * np.eye(2) - 1j * math.sin(angle / 2) * np.array([[z, x - 1j * y], [x + 1j * y, -z]])


def random_unitary():
    a = rng.normal(size=4)
    a, b, c, d = a / np.linalg.norm(a)
    return np.array([[a + 1j * b, c + 1j * d], [-c + 1j * d, a - 1j * b]])


H, S = np.array([[1, 1], [1, -1]]) / math.sqrt(2), np.diag([1, 1j])
cliffords, queue = [], [np.eye(2, dtype=complex)]
while queue:
    u = queue.pop(0)
    if all(abs(np.trace(u.conj().T @ v)) / 2 < 0.999 for v in cliffords):
        cliffords.append(u)
        queue += [u @ H, u @ S]
assert len(cliffords) == 24


def rz(angle):
    return np.diag([np.exp(-0.5j * angle), np.exp(0.5j * angle)])


near = [c @ rotation(rng.uniform(0.001, 0.01)) for c in cliffords for _ in range(5)]
groups = {
    "random": [random_unitary() for _ in range(120)],
    "C times a small rotation about a random axis": near,
    "C Rz(angle), angle 0.001 to 0.01": [c @ rz(rng.uniform(0.001, 0.01)) for c in cliffords for _ in range(5)],
    "C Rz(angle), angle 0 to 2 pi": [c @ rz(rng.uniform(0, 2 * math.pi)) for c in cliffords for _ in range(5)],
}
for name, targets in groups.items():
    distances = []
    for u in targets:
        u = u / np.sqrt(np.linalg.det(u))
        circuit, _ = approximate_one_qubit_unitary(mpmath.matrix(u.tolist()), "1e-3", wires=[0])
        v = np.array(circuit.to_complex_matrix(1).tolist(), dtype=complex)
        distances.append(math.sqrt(max(0, 1 - (abs(np.trace(u.conj().T @ v)) / 2) ** 2)))
    print(f"{name}: {sum(d > 0.01 for d in distances)} of {len(distances)} wrong, largest distance {max(distances):.4f}")
print("pygridsynth from", pygridsynth.__file__)
