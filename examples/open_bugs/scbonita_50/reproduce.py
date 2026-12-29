"""scBONITA #50: a node without regulators must keep its value in the C simulation.

Run in src/scBONITA after `make`. Four networks in which every gene without regulators has to stay as it was measured,
simulated with the three functions of simulator.c that work on one trajectory (scSyncBool, cluster, importanceScore).
Exit 1 if any gene without regulators changes.
"""

import contextlib
import ctypes
import io
import os
import sys
import tempfile

import networkx as nx
import numpy as np

sys.path.insert(0, os.getcwd())
from singleCell import singleCell

NODE, STEP = 20000, 100  # the sizes compiled into simulator.c
library = ctypes.CDLL(os.path.abspath("simulator.so"))


def load(edges, values):
    """a singleCell object with one cell, ready to simulate the network"""
    graph = nx.DiGraph()
    graph.add_nodes_from(values)
    graph.add_edges_from(edges, signal="a")
    with tempfile.TemporaryDirectory() as folder:
        name = os.path.join(folder, "cells.csv")
        with open(name, "w") as table:
            table.write("Gene,cell1\n" + "".join(f"{gene},{value}\n" for gene, value in values.items()))
        model = singleCell(name, sep=",", maxNodes=NODE, sampleCells=False)
    model.binMat = model.expMat.copy()
    model.binMat.resize((len(values), model.maxSamples))
    model._singleCell__inherit(graph)
    model._ruleMaker__updateCpointers()
    return model


def last_state(model, function):
    """call one C function directly and return the last simulated state of every node"""

    def ints(values):
        return np.array(values, dtype=np.intc, order="C")

    n = len(model.nodeList)
    states = np.zeros((STEP, NODE), dtype=np.intc)
    data = ints(model.binMat.toarray())
    rules, nothing, found = ints([1] * model.size + [0]), ints([0] * n), ints([0, 0])
    lengths, parse, positions = ints(model.andLenList), ints(model.individualParse), ints(model.nodePositions)
    inputs, inverted = ints(model.andNodes), ints(model.andNodeInvert)
    errors, score = np.zeros(NODE, dtype=np.intc), np.zeros(1)
    network = (rules, model.size, n, lengths, parse, inputs, inverted, STEP, nothing, nothing)
    arguments = {
        "scSyncBool": (states, *network, 1, data, positions, errors, 1, 0),
        "cluster": (states, found, 0, *network, data, positions),
        "importanceScore": (states, *network, 1, data, positions, score),
    }[function]
    getattr(library, function)(
        *(ctypes.c_void_p(a.ctypes.data) if isinstance(a, np.ndarray) else ctypes.c_int(a) for a in arguments)
    )
    return {gene: int(states[STEP - 1, place]) for gene, place in zip(model.nodeList, model.nodePositions)}


wrong = 0
for name, edges, values in [
    ("the report's two genes", [], {"A": 1, "B": 0}),
    ("the same, other values", [], {"A": 0, "B": 1}),
    ("A and B regulate C", [("A", "C"), ("B", "C")], {"A": 1, "B": 0, "C": 1}),
    ("regulated gene listed first", [("A", "C"), ("B", "C")], {"C": 0, "A": 1, "B": 0}),
]:
    with contextlib.redirect_stdout(io.StringIO()):  # the constructors print a lot
        model = load(edges, values)
        inputs = [gene for gene, size in zip(model.nodeList, model.andLenList) if size == 0]
        errors = model._ruleMaker__evaluateByNode([1] * model.size, [], [], library.scSyncBool, localSearch=True)
        states = {f: last_state(model, f) for f in ("scSyncBool", "cluster", "importanceScore")}
    errors = {gene: error for gene, error in zip(model.nodeList, errors) if gene in inputs}
    expected = {gene: values[gene] for gene in inputs}
    ends = {f: {gene: state[gene] for gene in inputs} for f, state in states.items()}
    fail = any(errors.values()) or any(end != expected for end in ends.values())
    wrong += fail
    print(f"{'FAIL' if fail else 'ok  '} {name}: measured {expected}, fitness errors {errors}")
    for function, end in ends.items():
        print(f"       {function} ends at {end}")

print("simulator from", os.getcwd())
sys.exit(1 if wrong else 0)
