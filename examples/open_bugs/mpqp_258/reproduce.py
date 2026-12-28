"""mpqp #258: does MIXER_BITFLIP match its documented formula?

H = sum over vertices v of  X_v * product over neighbours w of (I + (-1)^b Z_w) / 2
That is: v may flip only while every neighbour is in state b. The expected matrices are built from this rule, bit by bit.
Exit 0 if every matrix matches, else 1.
"""

import sys

import mpqp
import numpy as np
from mpqp.execution.vqa.qaoa import QaoaMixer, QaoaMixerType
from networkx import Graph

print("mpqp from", mpqp.__file__, file=sys.stderr)


def expected(edges, qubits, b):
    matrix = np.zeros((2**qubits, 2**qubits))
    neighbours = {v: {x for e in edges if v in e for x in e} - {v} for e in edges for v in e}
    for state in range(2**qubits):
        bits = [(state >> (qubits - 1 - q)) & 1 for q in range(qubits)]  # qubit 0 is the leftmost bit
        for v, around in neighbours.items():
            if all(bits[w] == b for w in around):
                matrix[state ^ (1 << (qubits - 1 - v)), state] = 1
    return matrix


def mixer(edges, qubits, b):
    return QaoaMixer(QaoaMixerType.MIXER_BITFLIP, Graph(edges), b).generate_mixer_hamiltonian(qubits)


wrong = 0
for name, edges, qubits in (
    ("the report, edge 0-1", [(0, 1)], 2),
    ("edges 0-1 0-2, as in the project's own test", [(0, 1), (0, 2)], 3),
    ("triangle and a tail", [(0, 1), (1, 2), (0, 2), (2, 3)], 4),
):
    for b in (0, 1):
        got = mixer(edges, qubits, b)
        ok = np.allclose(got, expected(edges, qubits, b))
        wrong += not ok
        print(f"{'ok  ' if ok else 'FAIL'} {name}, bitflip={b}: largest entry {np.abs(got).max():.1f}")

# What this means for tests/execution/test_qaoa.py, which expects qaoa_solver to answer 101 with this mixer.
row = mixer([(0, 1), (0, 2)], 3, 0)[0b101]
print(f"states the mixer of the project's own test connects to 101: {np.count_nonzero(np.abs(row) > 1e-12)}")
sys.exit(1 if wrong else 0)
