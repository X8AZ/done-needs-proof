"""Inputs tried by the reviewing agent, none of them in reproduce.py or other_inputs.py. Phase errors in units of pi.

`python check_patch.py review_inputs.py` runs it without and with the patch. Exit 0 = cases 1 to 9 are
right. Cases 10 and 11 show what a submitted job contains, and case 12 is known to stay wrong with the patch. Nothing
is sent to IonQ.
"""

import json
import sys
import warnings

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.circuit import ClassicalRegister, Parameter, QuantumRegister
from qiskit.circuit.random import random_circuit
from qiskit.quantum_info import Operator

import qiskit_ionq
from qiskit_ionq import IonQProvider, helpers
from qiskit_ionq.ionq_backend import IonQSimulatorBackend
from qiskit_ionq.ionq_optimizer_plugin import TrappedIonOptimizerPlugin

warnings.simplefilter("ignore")
rng = np.random.default_rng(2930)


def backend(n):
    return IonQSimulatorBackend(IonQProvider(), gateset="native", num_qubits=n)


def compiled(circuit, level=0):
    return transpile(circuit, backend(circuit.num_qubits), optimization_level=level)


def error(got, want):
    factor = np.trace(Operator(want).data.conj().T @ Operator(got).data) / 2**want.num_qubits
    if not np.isclose(abs(factor), 1):
        return np.nan
    value = abs(np.angle(factor)) / np.pi
    return 0.0 if value < 1e-8 else value


def u_chain(count):
    circuit = QuantumCircuit(1)
    for _ in range(count):
        circuit.u(*rng.uniform(-7, 7, 3), 0)
    return circuit


ok = True


def show(name, value):
    print(f"{name}: {value}")


def fmt(values):
    global ok  # pylint: disable=global-statement
    ok &= max(values) == 0
    return f"largest phase error {max(values):.4f}"


# 1 named one-qubit gates
names = ("sx", "sxdg", "t", "tdg", "sdg", "y", "z", "id")
values = []
for name in names:
    circuit = QuantumCircuit(1)
    getattr(circuit, name)(0)
    values += [error(compiled(circuit, level), circuit) for level in range(4)]
show("1 " + " ".join(names) + ", levels 0 to 3", fmt(values))
# 2 chains of U
show("2 50 chains of 2 to 6 U gates, levels 0 to 3",
     fmt([error(compiled(c, i % 4), c) for i, c in enumerate(u_chain(2 + i % 5) for i in range(50))]))
# 3 one-qubit gates on three qubits
chains = [random_circuit(3, 4, max_operands=1, seed=seed) for seed in range(20)]
show("3 20 random 3-qubit circuits of one-qubit gates", fmt([error(compiled(c, i % 4), c) for i, c in enumerate(chains)]))
# 4 one parameter used in all three angles, inside expressions
a = Parameter("a")
circuit = QuantumCircuit(1)
circuit.u(2 * a, a - 1, -a / 3, 0)
show("4 U(2a, a-1, -a/3), bound after transpiling",
     fmt([error(compiled(circuit).assign_parameters({a: v}), circuit.assign_parameters({a: v})) for v in (-3.0, 0.0, 1.7)]))
# 5 the circuit already has a global phase
circuit = u_chain(1)
circuit.global_phase = 1.234
show("5 a circuit that already has a global phase", fmt([error(compiled(circuit), circuit)]))
# 6 large angles
circuit = QuantumCircuit(1)
circuit.u(1e4, -2e4, 3e4, 0)
show("6 U(1e4, -2e4, 3e4)", fmt([error(compiled(circuit), circuit)]))
# 7 there and back
circuit = u_chain(2)
back = transpile(compiled(circuit), basis_gates=["rz", "sx", "x", "cx"], optimization_level=1)
show("7 native and back to rz, sx, x", fmt([error(back, circuit)]))
# 8 compiled block controlled in superposition
circuit = u_chain(1)
wanted = QuantumCircuit(2)
wanted.append(circuit.to_gate().control(1), [0, 1])
got = QuantumCircuit(2)
got.append(compiled(circuit).to_gate().control(1), [0, 1])
same = Operator(got) == Operator(wanted)
ok &= same
show("8 compiled block under a control equals the controlled original", same)
# 9 IonQ's optimizer after compiling
for level in (1, 2, 3):
    plugin = TrappedIonOptimizerPlugin().pass_manager(optimization_level=level)
    pairs = [(plugin.run(compiled(c)), c) for c in (u_chain(2) for _ in range(30))]
    show(f"9 30 pairs of U, compiled, then TrappedIonOptimizerPlugin level {level}", fmt([error(*p) for p in pairs]))


# 10 and 11 what is submitted
def submitted(circuit):
    return json.loads(helpers.qiskit_to_ionq(circuit, backend(1), {"shots": 1}))


circuit = QuantumCircuit(1, 1)
circuit.u(0.25, 0.5, 0.75, 0)
circuit.measure(0, 0)
body = submitted(compiled(circuit))
header = helpers.decompress_metadata_string(body["metadata"]["qiskit_header"])
show("10 submitted job", f"gates {body['input']}, header global_phase {header['global_phase']:.4f}")

circuit = QuantumCircuit(QuantumRegister(1, "q"), ClassicalRegister(2, "c"))
circuit.u(0.25, 0.5, 0.75, 0)
circuit.measure(0, 0)
circuit.u(0.25, 0.5, 0.75, 0)
circuit.measure(0, 1)
circuit = compiled(circuit)
show("11 mid-circuit measurement, sent as OpenQASM 3",
     f"circuit global_phase {circuit.global_phase:.4f}, gphase in the text: {'gphase' in submitted(circuit)['input']['data']}")

result = ok
# 12 controlled gates, which go through CX: known to stay wrong
for name, args in (("ch", ()), ("cu", (0.3, 0.4, 0.5, 0.6)), ("cp", (0.4,)), ("swap", ())):
    circuit = QuantumCircuit(2)
    getattr(circuit, name)(*args, 0, 1)
    show(f"12 {name}{args}", fmt([error(compiled(circuit), circuit)]))

print("qiskit_ionq from", qiskit_ionq.__file__)
sys.exit(0 if result else 1)
