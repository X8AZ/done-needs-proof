"""graphqomb #250: does simulating a Pattern change what the next simulator of the same Pattern returns?

Each case is simulated with seeds 0 to 7, once with one Pattern shared by all seeds and once with a fresh Pattern per
seed. Both use the same seed, so the measurement results and the final state must be the same.
Exit 1 if any run differs. Needs graphqomb and stim.
"""

import copy
import sys

import numpy as np

import graphqomb
from graphqomb import clifford_algebra
from graphqomb.common import Plane, PlannerMeasBasis
from graphqomb.graphstate import GraphState
from graphqomb.qompiler import qompile
from graphqomb.simulator import PatternSimulator, SimulatorBackend
from graphqomb.stim_glue.importer import stim_text_to_pattern  # graphqomb.stim_importer in the report

REPORT = "RX 0\nRX 1\nTICK\nCZ 1 0\nMY 0\nH 0\nH 1"  # from the issue


def report():
    return stim_text_to_pattern(REPORT).pattern


def line(cflow=None):
    """Three nodes in a line; the first two are measured and correct the later ones."""
    graph = GraphState()
    nodes = [graph.add_node() for _ in range(3)]
    graph.add_edge(nodes[0], nodes[1])
    graph.add_edge(nodes[1], nodes[2])
    graph.register_input(nodes[0], 0)
    graph.register_output(nodes[2], 0)
    for node in nodes[:2]:
        graph.assign_meas_basis(node, PlannerMeasBasis(Plane.XY, 0.31))
    return qompile(graph, {0: {1}, 1: {2}}, {0: {2}}, cflow=cflow)


def run(pattern, seed):
    simulator = PatternSimulator(pattern, SimulatorBackend.StateVector)
    simulator.simulate(np.random.default_rng(seed))
    return simulator.results, np.asarray(simulator.state.state()).ravel()


def live(frame):
    return copy.deepcopy((frame.x_pauli, frame.z_pauli, getattr(frame, "coset", None)))


wrong = 0
for name, build in [
    ("the report's circuit", report),
    ("three-node line, Pauli corrections", line),
    ("three-node line, a conditional S as well", lambda: line({0: {2: clifford_algebra.S}})),
]:
    shared = build()
    start = live(shared.frame)
    overlaps, same_results, changed = [], True, False
    for seed in range(8):
        results, state = run(shared, seed)
        expected_results, expected = run(build(), seed)
        same_results &= results == expected_results
        changed |= live(shared.frame) != start
        overlaps.append(abs(np.vdot(expected, state)) ** 2)
    bad = sum(overlap < 1 - 1e-9 for overlap in overlaps)
    fail = bool(bad) or changed or not same_results
    wrong += fail
    print(
        f"{'FAIL' if fail else 'ok  '} {name}: {bad} of 8 states wrong, smallest overlap {min(overlaps):.3f}, "
        f"pattern.frame {'changed' if changed else 'unchanged'}"
    )

print("graphqomb from", graphqomb.__file__)
sys.exit(1 if wrong else 0)
