"""An ideal gas at constant pressure has a known mean volume. Exit 1 if the integrator's mean is more than 10 % off.

python reproduce.py PATH/TO/integrators.py [STEPS [SEED]]     (needs only ase and numpy; the file is loaded on its own)
The system, the numbers and the sampling are the report's; the report runs 200000 steps with seed 1.
"""

import importlib.util
import sys
import warnings

import numpy as np
from ase import Atoms, units
from ase.calculators.calculator import Calculator, all_changes
from ase.md.velocitydistribution import MaxwellBoltzmannDistribution

warnings.filterwarnings("ignore", category=DeprecationWarning)
steps = int(sys.argv[2]) if len(sys.argv) > 2 else 200_000
seed = int(sys.argv[3]) if len(sys.argv) > 3 else 1

spec = importlib.util.spec_from_file_location("integrators", sys.argv[1])
integrators = importlib.util.module_from_spec(spec)
spec.loader.exec_module(integrators)


class Zero(Calculator):
    implemented_properties = ["energy", "forces", "stress"]

    def calculate(self, atoms=None, properties=("energy",), system_changes=all_changes):
        super().calculate(atoms, properties, system_changes)
        self.results = {"energy": 0.0, "forces": np.zeros((len(self.atoms), 3)), "stress": np.zeros(6)}


N, T = 32, 300.0
kT = units.kB * T
P = (N + 1) * kT / 1000.0  # so the exact mean volume is 1000 A^3
exact_mean, exact_var = (N + 1) * kT / P, (N + 1) * (kT / P) ** 2

rng = np.random.default_rng(seed)
atoms = Atoms(f"Ar{N}", positions=rng.uniform(0, 10, (N, 3)), cell=[10] * 3, pbc=True)
atoms.calc = Zero()
MaxwellBoltzmannDistribution(atoms, temperature_K=T, rng=rng)
dyn = integrators.StochasticVelocityCellRescaling(
    atoms, 2 * units.fs, T, betaT=1 / P, pressure_au=P, taut=50 * units.fs, taup=200 * units.fs, rng=rng
)
dyn.run(5_000)
volumes = []
dyn.attach(lambda: volumes.append(atoms.get_volume()), interval=5)
dyn.run(steps)

v = np.asarray(volumes)
blocks = v[: len(v) // 20 * 20].reshape(20, -1).mean(axis=1)
mean, error = v.mean() / exact_mean, blocks.std(ddof=1) / np.sqrt(20) / exact_mean
ok = abs(mean - 1) < 0.1
print(f"{'ok  ' if ok else 'FAIL'} <V>/exact = {mean:.3f} +- {error:.3f}, Var(V)/exact = {v.var() / exact_var:.2f} ({steps} steps, seed {seed})")
sys.exit(0 if ok else 1)
