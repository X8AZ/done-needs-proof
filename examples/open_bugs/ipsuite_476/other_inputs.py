"""Which pressure does the barostat act on? Exit 1 if it is not the static plus one kinetic term.

python other_inputs.py PATH/TO/integrators.py
One barostat step without noise shows the pressure the code used: it is read back from the change in volume.
"""

import importlib.util
import sys
import warnings

import numpy as np
from ase import units
from ase.build import bulk
from ase.calculators.emt import EMT
from ase.calculators.lj import LennardJones
from ase.constraints import FixAtoms
from ase.md.velocitydistribution import MaxwellBoltzmannDistribution
from ase.stress import voigt_6_to_full_3x3_stress

warnings.filterwarnings("ignore", category=DeprecationWarning)
spec = importlib.util.spec_from_file_location("integrators", sys.argv[1])
integrators = importlib.util.module_from_spec(spec)
spec.loader.exec_module(integrators)


class NoNoise:
    def standard_normal(self, size=None):
        return np.zeros(size)


class Stress3x3(EMT):
    """A calculator that hands back the full 3x3 stress instead of six numbers."""

    def get_stress(self, atoms=None):
        return voigt_6_to_full_3x3_stress(super().get_stress(atoms))


def pressures(atoms):
    static = -atoms.get_stress()[:3].mean()
    return static, 2 / 3 * atoms.get_kinetic_energy() / atoms.get_volume()


def one_step(label, atoms, calc, constrain=False):
    atoms.calc = calc
    atoms.rattle(0.05, seed=3)
    if constrain:
        atoms.set_constraint(FixAtoms([0, 1, 2]))
    MaxwellBoltzmannDistribution(atoms, temperature_K=300, rng=np.random.default_rng(1))
    static, kinetic = pressures(atoms)
    dt, taup, beta, v0 = 1 * units.fs, 1000 * units.fs, 1.0, atoms.get_volume()
    dyn = integrators.StochasticVelocityCellRescaling(
        atoms, dt, 300, betaT=beta, pressure_au=0.0, taup=taup, rng=NoNoise()
    )
    dyn.scale_positions_and_cell()
    used = np.log(atoms.get_volume() / v0) * taup / (beta * dt)
    n = (used - static) / kinetic
    print(f"{'ok  ' if abs(n - 1) < 1e-6 else 'FAIL'} {label}: kinetic term counted {n:.4f} times")
    return abs(n - 1) < 1e-6


good = [
    one_step("copper, cubic cell", bulk("Cu", cubic=True) * (2, 2, 2), EMT()),
    one_step("copper, slanted cell", bulk("Cu") * (3, 3, 3), EMT()),
    one_step("copper, 3x3 stress", bulk("Cu", cubic=True) * (2, 2, 2), Stress3x3()),
    one_step("copper, 3 atoms fixed", bulk("Cu", cubic=True) * (2, 2, 2), EMT(), constrain=True),
    one_step("argon, Lennard-Jones", bulk("Ar", cubic=True) * (2, 2, 2), LennardJones(sigma=3.4, epsilon=0.0104, rc=5)),
]
sys.exit(0 if all(good) else 1)
