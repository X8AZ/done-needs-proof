"""scBONITA #50, review: the project's own scoring of one pathway (genetic algorithm, local search, importance scores).

Run in src/scBONITA after `make`, with `python -O`: deap 1.4.3 has an assert that stops the project's genetic algorithm
(the project pins deap 1.3.1). Always exits 0.
1. singleCell.__scoreNodes, unchanged, on a network of 5 genes and 20 cells of made-up 0/1 data: the rules and scores.
   It shows that the steps still run, not that the rules are better.
2. The fitness errors of data/hsa00010_processed.graphml with the knockout list that __scoreNodes really passes. It is
   [0, 0, ...], meant as "none", but __evaluateByNode reads it as "knock out gene 0": a separate fault, not fixed.
"""

import contextlib
import csv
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

random.seed(5)
np.random.seed(5)
genes = ["C", "A", "B", "D", "E"]  # A and B have no regulators
cells = [(a, b) for a in (0, 1) for b in (0, 1)] * 5
rows = {"A": [a for a, b in cells], "B": [b for a, b in cells]}
rows["C"] = [int(a and b) for a, b in cells]
rows["D"], rows["E"] = rows["C"], rows["B"]
with tempfile.TemporaryDirectory() as folder, contextlib.redirect_stdout(io.StringIO()):
    table = os.path.join(folder, "cells.csv")
    with open(table, "w") as file:
        file.write("Gene," + ",".join(f"cell{i}" for i in range(20)) + "\n")
        file.writelines(f"{g}," + ",".join(map(str, rows[g])) + "\n" for g in genes)
    model = singleCell(table, sep=",", maxNodes=20000, sampleCells=False)
    model.binMat = model.expMat.copy()
    model.binMat.resize((5, model.maxSamples))
    net = nx.DiGraph()
    net.add_nodes_from(genes)
    net.add_edges_from([("A", "C"), ("B", "C"), ("C", "D"), ("B", "E")], signal="a")
    graph = os.path.join(folder, "net.graphml")
    nx.write_graphml(net, graph)
    model._singleCell__scoreNodes(graph, parallelSearch=False)
    rules = open(graph + "_rules_LS.txt").read()
    scores = [r for f in os.listdir(folder) if f.endswith("importanceScores.csv") for r in csv.reader(open(f"{folder}/{f}"))]
print("rules after local search:", *rules.splitlines(), sep="\n  ")
print("importance scores:", *scores, sep="\n  ")

with contextlib.redirect_stdout(io.StringIO()):
    model = singleCell("data/trainingData.csv", sep=",", maxNodes=20000, sampleCells=False)
    graph = nx.read_graphml("data/hsa00010_processed.graphml")
    places = [model.geneList.index(gene) for gene in graph]
    model.geneList = [model.geneList[place] for place in places]
    model.binMat = (model.expMat[places] > 0.001).astype(float).tocsr()
    model.binMat.resize((len(places), model.maxSamples))
    model._singleCell__inherit(graph)
    model._ruleMaker__updateCpointers()
    model._singleCell__setupEmptyKOKI()
    simulate = ctypes.CDLL(os.path.abspath("simulator.so")).scSyncBool
    lists = {"no knockouts": [], "the project's list": model.knockoutLists}
    errors = {k: model._ruleMaker__evaluateByNode([1] * model.size, v, [], simulate, localSearch=True) for k, v in lists.items()}
free = [i for i, size in enumerate(model.andLenList) if size == 0]
print("hsa00010: places of the genes without regulators in the network:", free)
for name, error in errors.items():
    print(f"hsa00010, {name}: errors of the genes without regulators {[error[i] for i in free]}, first gene {error[0]}")
print("simulator from", os.getcwd())
