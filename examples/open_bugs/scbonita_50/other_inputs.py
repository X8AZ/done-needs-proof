"""scBONITA #50: the project's own example network and data, and random networks.

Run in src/scBONITA after `make`. Prints numbers, always exits 0.
1. data/hsa00010_processed.graphml with the 100 cells of data/trainingData.csv: the fitness errors the local search is
   given for genes without regulators. They should all be 0.
2. 200 random networks: the last state from scSyncBool against a plain Python simulation of the same rules. The signs of
   the edges are handed to C as integers here, which the project itself does not do (see NOTE.md).
3. A separate fault that patch.diff does not touch: B is 0 and is activated by A, which is also 0. B should stay 0.
"""

import contextlib
import ctypes
import io
import os
import random
import sys
import tempfile

import networkx as nx
import numpy as np

sys.path.insert(0, os.getcwd())
from singleCell import singleCell

NODE, STEP, CELL = 20000, 100, 15000
library = ctypes.CDLL(os.path.abspath("simulator.so"))


def pointer(array):
    return ctypes.c_void_p(array.ctypes.data)


# 1. the project's example
with contextlib.redirect_stdout(io.StringIO()):
    model = singleCell("data/trainingData.csv", sep=",", maxNodes=NODE, sampleCells=False)
    graph = nx.read_graphml("data/hsa00010_processed.graphml")
    rows = [model.geneList.index(gene) for gene in graph]
    model.geneList = [model.geneList[row] for row in rows]
    model.binMat = (model.expMat[rows] > 0.001).astype(float).tocsr()
    model.binMat.resize((len(rows), model.maxSamples))
    model._singleCell__inherit(graph)
    model._ruleMaker__updateCpointers()
    errors = model._ruleMaker__evaluateByNode([1] * model.size, [], [], library.scSyncBool, localSearch=True)
    scores = [
        model._ruleMaker__evaluateByNode([1] * model.size, [i], [i], library.importanceScore, importanceScores=True)[0]
        for i in range(len(model.nodeList))
    ]
inputs = [i for i, size in enumerate(model.andLenList) if size == 0]
bad = [i for i in inputs if errors[i]]
print(
    f"hsa00010, {len(model.sampleList)} cells: {len(inputs)} of {len(model.nodeList)} genes have no regulator, "
    f"{len(bad)} of them have a fitness error, sum of their errors {sum(errors[i] for i in inputs)}"
)
print("hsa00010: raw importance scores, highest first:", *sorted((round(s, 2) for s in scores), reverse=True)[:8])

# 2. random networks
rng = random.Random(50)
wrong_inputs = wrong_networks = n_inputs = 0
for _ in range(200):
    n = rng.randint(2, 12)
    lengths, parse, rules, terms = [], [0], [], []
    nodes, signs = np.zeros((n, 7, 3), dtype=np.intc), np.zeros((n, 7, 3), dtype=np.intc)
    for i in range(n):
        parents = rng.sample(range(n), min(n, rng.choice([0, 0, 1, 2, 3])))
        sets = [[p for k, p in enumerate(parents) if mask >> k & 1] for mask in range(1, 2 ** len(parents))]
        sign = {p: rng.randint(0, 1) for p in parents}
        bits = [rng.randint(0, 1) for _ in sets]
        if sets and not any(bits):
            bits[0] = 1  # the project never tries a rule with every bit 0
        for j, group in enumerate(sets):
            nodes[i, j] = group + [-1] * (3 - len(group))
            signs[i, j] = [sign[p] for p in group] + [-1] * (3 - len(group))
        terms.append([[(p, sign[p]) for p in group] for group, bit in zip(sets, bits) if bit])
        lengths.append(len(sets))
        rules += bits
        parse.append(len(rules))
    start = [rng.randint(0, 1) for _ in range(n)]
    state = list(start)
    for _ in range(STEP - 1):
        state = [
            int(any(all(state[p] != s for p, s in term) for term in terms[i])) if terms[i] else state[i]
            for i in range(n)
        ]
    data = np.zeros((n, CELL), dtype=np.intc)
    data[:, 0] = start
    states, errors = np.zeros((STEP, NODE), dtype=np.intc), np.zeros(NODE, dtype=np.intc)
    rules_c, lengths_c, parse_c = (np.array(x + [0], dtype=np.intc) for x in (rules, lengths, parse))
    nothing, positions = np.zeros(n, dtype=np.intc), np.arange(n, dtype=np.intc)
    library.scSyncBool(
        pointer(states), pointer(rules_c), len(rules), n, pointer(lengths_c), pointer(parse_c), pointer(nodes),
        pointer(signs), STEP, pointer(nothing), pointer(nothing), 1, pointer(data), pointer(positions),
        pointer(errors), 1, 0,
    )
    end = states[STEP - 1, :n].tolist()
    free = [i for i in range(n) if lengths[i] == 0]
    n_inputs += len(free)
    wrong_inputs += sum(end[i] != start[i] for i in free)
    wrong_networks += end != state
print(f"random networks: {wrong_networks} of 200 end in another state than the plain simulation")
print(f"random networks: {wrong_inputs} of {n_inputs} nodes without regulators changed")

# 3. the separate fault
with contextlib.redirect_stdout(io.StringIO()), tempfile.TemporaryDirectory() as folder:
    name = os.path.join(folder, "cells.csv")
    with open(name, "w") as table:
        table.write("Gene,cell1\nA,0\nB,0\n")
    model = singleCell(name, sep=",", maxNodes=NODE, sampleCells=False)
    model.binMat = model.expMat.copy()
    model.binMat.resize((2, model.maxSamples))
    model._singleCell__inherit(nx.DiGraph([("A", "B", {"signal": "a"})]))
    model._ruleMaker__updateCpointers()
    errors = model._ruleMaker__evaluateByNode([1], [], [], library.scSyncBool, localSearch=True)
print(f"not fixed: A = 0 activates B = 0, fitness error of B is {errors[1]}, should be 0")
print("simulator from", os.getcwd())
