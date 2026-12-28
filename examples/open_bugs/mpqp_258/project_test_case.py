"""The one case in tests/execution/test_qaoa.py that uses MIXER_BITFLIP: graph 0-1, 0-2, bitflip=0, expected answer 101.

Prints what qaoa_solver answers, and the probability of 101 at the parameters it found and at 500 random ones.
"""

import numpy as np
import scipy.linalg
from mpqp import IBMDevice, Optimizer
from mpqp.execution.vqa.qaoa import QaoaMixer, QaoaMixerType, qaoa_solver
from mpqp.execution.vqa.qubo import QuboAtom
from networkx import Graph

x, y, z = QuboAtom("x"), QuboAtom("y"), QuboAtom("z")
problem = -3 * x - 2 * y + 4 * x * y - z
mixer = QaoaMixer(QaoaMixerType.MIXER_BITFLIP, Graph([(0, 1), (0, 2)]), 0)

cost_matrix = problem.to_cost_hamiltonian().matrix
mixer_matrix = mixer.generate_mixer_hamiltonian(3)


def probabilities(parameters):
    state = np.full(8, 8**-0.5, dtype=complex)
    for gamma, beta in zip(parameters[::2], parameters[1::2]):
        state = scipy.linalg.expm(-1j * gamma * cost_matrix) @ state
        state = scipy.linalg.expm(-1j * beta * mixer_matrix) @ state
    return np.abs(state) ** 2


answer = qaoa_solver(problem, 2, mixer, IBMDevice.AER_SIMULATOR, Optimizer.POWELL, [1.0] * 4)
print(f"answer {answer.final_state}, the project's test expects 101")
found = probabilities(answer.final_parameters)
print(f"at the parameters found: P(101) = {found[0b101]:.3f}, P(100) = {found[0b100]:.3f}")
rng = np.random.default_rng(0)
p101 = [probabilities(rng.uniform(-6, 6, 4))[0b101] for _ in range(500)]
print(f"at 500 random parameters: P(101) from {min(p101):.3f} to {max(p101):.3f}")
