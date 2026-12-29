"""scBONITA #50, review: ten inputs the first version of this folder did not try.

Run in src/scBONITA after `make`. Every state of the simulation (not only the last) is compared with a plain Python
simulation written for this review. Prints one line per input, always exits 0. Signs are handed to C as integers.
"""

import ctypes
import os
import random
import subprocess
import tempfile

import numpy as np

STEP, CELL = 100, 15000
library = ctypes.CDLL(os.path.abspath("simulator.so"))


def ints(values):
    return np.array(values, dtype=np.intc, order="C")


def simulate(parents, start, ko=(), ki=(), ki_value=1):
    """parents[i] is a list of (gene, inverted); a gene is on when any parent is, and keeps its value without parents"""
    rows = [list(start)]
    for _ in range(STEP - 1):
        old = rows[-1]
        rows.append(
            [
                0 if i in ko else ki_value if i in ki else int(any(old[p] != s for p, s in ps)) if ps else old[i]
                for i, ps in enumerate(parents)
            ]
        )
    return rows


def run(function, parents, cells, ko=(), ki=(), positions=None, local=1, lib=library, node=20000, cell=CELL):
    """call one C function; returns the states (of the last cell, or of all cells for the old functions) and errors"""
    n, positions = len(parents), positions or list(range(len(parents)))
    inputs, signs = np.zeros((n, 7, 3), np.intc), np.zeros((n, 7, 3), np.intc)
    for i, ps in enumerate(parents):
        for j, (p, s) in enumerate(ps):
            inputs[i, j], signs[i, j] = [p, -1, -1], [s, -1, -1]
    lengths = [len(ps) for ps in parents]
    parse = [sum(lengths[:i]) for i in range(n + 1)]
    data = np.zeros((node if node < 100 else n, cell), np.intc)
    for c, values in enumerate(cells):
        for i, value in enumerate(values):
            data[positions[i], c] = value
    old = function.startswith("scSyncBool_")
    states = np.zeros((node, STEP, cell) if old else (STEP, node), np.intc)
    errors, found, score = np.zeros(20000, np.intc), ints([0, 0]), np.zeros(1)
    knock = [ints([i in k for i in range(n)]) for k in (ko, ki)]
    network = (ints([1] * parse[-1] + [0]), parse[-1], n, ints(lengths), ints(parse), inputs, signs, STEP, *knock)
    tail = (len(cells), data, ints(positions))
    arguments = {
        "scSyncBool": (states, *network, *tail, errors, local, 0),
        "cluster": (states, found, 0, *network, data, ints(positions)),
        "importanceScore": (states, *network, *tail, score),
    }.get(function, (states, *network, *tail))
    getattr(lib, function)(
        *(ctypes.c_void_p(a.ctypes.data) if isinstance(a, np.ndarray) else ctypes.c_int(a) for a in arguments)
    )
    if old:
        return states[:n], errors
    return [[int(row[p]) for p in positions] for row in states[:, :]], errors


def report(name, good):
    print(f"{'ok   ' if good else 'WRONG'} {name}")


ALONE = [[], [], []]
got, _ = run("scSyncBool", ALONE, [[1, 0, 1]], ko=[0])
report("1. knocking out the first gene leaves two unconnected genes alone", got == simulate(ALONE, [1, 0, 1], ko=[0]))
got, _ = run("scSyncBool", ALONE, [[0, 0, 1]], ki=[0])
report("2. knocking in the first gene leaves two unconnected genes alone", got == simulate(ALONE, [0, 0, 1], ki=[0]))
loop = [[(0, 1)], [], [(1, 0)]]
got, errors = run("scSyncBool", loop, [[0, 1, 1]])
report("3. the first gene switches every step (inhibits itself), the second stays", got == simulate(loop, [0, 1, 1]))
got, _ = run("scSyncBool", [[(1, 0)], [(2, 1)], []], [[1, 1, 0]], positions=[2, 0, 1])
report("4. genes stored in another order than the network's", got == simulate([[(1, 0)], [(2, 1)], []], [1, 1, 0]))
cells = [[a, b, c] for a in (0, 1) for b in (0, 1) for c in (0, 1)]
got, errors = run("scSyncBool", ALONE, cells)
report("5. 8 cells with every pattern, errors per gene (local search)", not errors.any())
got, errors = run("scSyncBool", ALONE, cells, local=0)
report("6. the same, errors per cell (genetic algorithm)", not errors.any())
fan = [[(4, 0)], [], [(1, 1)], [], [(3, 0), (1, 0)]]
got, _ = run("scSyncBool", fan, [[0, 1, 0, 0, 0]])
report("7. five genes, two of them without regulators, one gene with two", got == simulate(fan, [0, 1, 0, 0, 0]))
chain = [[(1, 0)], [], [(3, 1)], []]
got, _ = run("importanceScore", chain, [[1, 1, 0, 0], [0, 1, 1, 0]], ko=[1], ki=[1])
report(  # importanceScore sets a knocked-in gene to 0, not 1: the project's code, not touched by the patch
    "8. importanceScore, second gene knocked, two cells", got == simulate(chain, [0, 1, 1, 0], ki=[1], ki_value=0)
)
bad, rng = {"scSyncBool": 0, "cluster": 0}, random.Random(1050)
for _ in range(300):
    n = rng.randint(1, 60)
    net = [[(rng.randrange(n), rng.randint(0, 1))] if rng.random() < 0.6 else [] for _ in range(n)]
    start, order = [rng.randint(0, 1) for _ in range(n)], rng.sample(range(n), n)
    for f in bad:
        bad[f] += run(f, net, [start], positions=order)[0] != simulate(net, start)
report(f"9. 300 networks of 1 to 60 genes, every step, shuffled storage: wrong networks {bad}", not any(bad.values()))

# 10. the two old functions need 120 TB at the compiled sizes, so they are compiled here for 8 genes and 4 cells
with tempfile.TemporaryDirectory() as folder:
    text = open("simulator.c").read()
    small = text.replace("#define NODE 20000", "#define NODE 8").replace("#define CELL 15000", "#define CELL 4")
    assert small.count("#define NODE 8") == small.count("#define CELL 4") == 1
    with open(f"{folder}/small.c", "w") as file:
        file.write(small)
    subprocess.run(["gcc", "-w", "-o", f"{folder}/small.so", "-fPIC", "-O3", "-shared", f"{folder}/small.c"], check=True)
    lib, good = ctypes.CDLL(f"{folder}/small.so"), True
    for f in ("scSyncBool_old", "scSyncBool_python"):
        got, _ = run(f, ALONE, [[1, 0, 1]], lib=lib, node=8, cell=4)
        good &= got[:, STEP - 1, 0].tolist() == [1, 0, 1]
report("10. scSyncBool_old and scSyncBool_python, compiled for 8 genes", good)
print("simulator from", os.getcwd())
