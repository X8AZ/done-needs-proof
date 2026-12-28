"""Phase error (in units of pi) of other gates transpiled to native gates. Shows what the patch does NOT fix.

Exit 1 while any gate has a phase error; that is so with and without the patch.
"""

import sys
import warnings

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit.library import CXGate, CZGate, HGate, PhaseGate, RXGate, RZGate, RZZGate, SGate, UGate, XGate
from qiskit.quantum_info import Operator

import qiskit_ionq
from qiskit_ionq import IonQProvider
from qiskit_ionq.ionq_backend import IonQSimulatorBackend
from qiskit_ionq.ionq_optimizer_plugin import TrappedIonOptimizerPlugin
from qiskit_ionq import ionq_equivalence_library as library

warnings.simplefilter("ignore")


def error(got, want):
    factor = np.trace(Operator(want).data.conj().T @ Operator(got).data) / 2**want.num_qubits
    assert np.isclose(abs(factor), 1), "not the same operator up to a phase"
    return np.angle(factor) / np.pi + 0.0


def show(name, value):
    value = 0.0 if abs(value) < 1e-9 else value
    print(f"{name}: {value:+.4f}")
    return value == 0


def circuit_of(gate):
    circuit = QuantumCircuit(gate.num_qubits)
    circuit.append(gate, range(gate.num_qubits))
    return circuit


def compile_(circuit, level):
    backend = IonQSimulatorBackend(IonQProvider(), gateset="native", num_qubits=circuit.num_qubits)
    return transpile(circuit, backend, optimization_level=level)


ok = True
for gate in (UGate(0, 0, 0), HGate(), XGate(), SGate(), RZGate(0.3), RXGate(0.3), PhaseGate(0.4),
             CXGate(), CZGate(), RZZGate(0.3)):
    want = circuit_of(gate)
    for level in (0, 1, 2, 3):
        ok &= show(f"{gate.name} {[float(p) for p in gate.params]} level {level}", error(compile_(want, level), want))

# The registered CX rules on their own, without the transpiler.
for rule in ("cx_gate_equivalence_via_ms", "cx_gate_equivalence_via_zz"):
    kept = []

    class Catch:
        @staticmethod
        def add_equivalence(gate, circuit):
            kept.append((gate, circuit))

    real, library.SessionEquivalenceLibrary = library.SessionEquivalenceLibrary, Catch
    getattr(library, rule)()
    library.SessionEquivalenceLibrary = real
    ok &= show(rule, error(kept[0][1], circuit_of(kept[0][0])))

# IonQ's own optimizer run on an already compiled circuit.
want = QuantumCircuit(1)
want.u(0.25, 0.5, 0.75, 0)
want.u(1.0, 2.0, 3.0, 0)
got = compile_(want, 0)
show("two U gates, compiled", error(got, want))
ok &= show("two U gates, compiled, then TrappedIonOptimizerPlugin level 1",
           error(TrappedIonOptimizerPlugin().pass_manager(optimization_level=1).run(got), want))
print("qiskit_ionq from", qiskit_ionq.__file__)
sys.exit(0 if ok else 1)
