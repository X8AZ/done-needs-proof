"""Inputs the report and the first check did not use. python review_inputs.py BEFORE/integrators.py AFTER/integrators.py [TEXT]

Long runs have an exact answer: M independent molecules at constant pressure have mean volume (M + 1) kT / P.
For the interacting fluid the mean of (static + kinetic pressure) must equal the target pressure.
Exit 0 if the first file misses every answer by more than 10 % and the second meets every one within 10 %.
"""

import importlib.util
import sys
import warnings

import ase
import numpy as np
from ase import Atoms, units
from ase.calculators.calculator import Calculator, all_changes
from ase.calculators.lj import LennardJones
from ase.md.velocitydistribution import MaxwellBoltzmannDistribution

warnings.filterwarnings("ignore")


def load(path):
    spec = importlib.util.spec_from_file_location("integrators", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.StochasticVelocityCellRescaling


class Springs(Calculator):
    """Atoms 2i and 2i+1 joined by a spring (k = 0: no forces at all). Coordinates are never wrapped."""

    implemented_properties = ["energy", "forces", "stress"]

    def __init__(self, k):
        super().__init__()
        self.k = k

    def calculate(self, atoms=None, properties=("energy",), system_changes=all_changes):
        super().calculate(atoms, properties, system_changes)
        pos = self.atoms.positions
        f, stress = np.zeros_like(pos), np.zeros((3, 3))
        energy = 0.0
        if self.k:
            d = pos[1::2] - pos[::2]
            f[::2], f[1::2] = self.k * d, -self.k * d
            energy = 0.5 * self.k * (d**2).sum()
            stress = self.k * d.T @ d / self.atoms.get_volume()
        self.results = {"energy": energy, "forces": f, "stress": stress.flat[[0, 4, 8, 5, 2, 1]]}


def run(cls, symbols, cell, T, molecules, k=0.0, dt=2.0, steps=40_000, seed=5, redraw=0):
    rng = np.random.default_rng(seed)
    kT = units.kB * T
    n = len(Atoms(symbols))
    atoms = Atoms(symbols, scaled_positions=rng.random((n, 3)), cell=cell, pbc=True)
    exact = atoms.get_volume()
    P = (molecules + 1) * kT / exact
    if k:
        atoms.positions[1::2] = atoms.positions[::2] + rng.normal(0, np.sqrt(kT / k), (n // 2, 3))
    atoms.calc = Springs(k)
    MaxwellBoltzmannDistribution(atoms, temperature_K=T, rng=rng)
    dyn = cls(atoms, dt * units.fs, T, betaT=1 / P, pressure_au=P, taut=50 * units.fs, taup=200 * units.fs, rng=rng)
    if redraw:  # free springs do not share energy with the molecules' flight; new velocities now and then do that
        dyn.attach(lambda: MaxwellBoltzmannDistribution(atoms, temperature_K=T, rng=rng), interval=redraw)
    dyn.run(3_000)
    v = []
    dyn.attach(lambda: v.append(atoms.get_volume()), interval=5)
    dyn.run(steps)
    return stats(np.array(v) / exact)


def fluid(cls, T=300.0, steps=10_000):
    """32 argon atoms, Lennard-Jones, dense gas: is the mean internal pressure the target?"""
    rng = np.random.default_rng(7)
    grid = np.stack(np.meshgrid(*[np.arange(4)] * 3, indexing="ij"), -1).reshape(-1, 3)[::2] / 4
    atoms = Atoms("Ar32", scaled_positions=grid, cell=[14.0] * 3, pbc=True)
    atoms.calc = LennardJones(sigma=3.4, epsilon=0.0104, rc=5.0, smooth=True)
    MaxwellBoltzmannDistribution(atoms, temperature_K=T, rng=rng)
    P = 500 * units.bar
    dyn = cls(atoms, 4 * units.fs, T, betaT=1 / P, pressure_au=P, taut=50 * units.fs, taup=400 * units.fs, rng=rng)
    dyn.run(2_000)
    p = []

    def sample():
        p.append(-atoms.get_stress()[:3].mean() + 2 / 3 * atoms.get_kinetic_energy() / atoms.get_volume())

    dyn.attach(sample, interval=5)
    dyn.run(steps)
    return stats(np.array(p) / P)


def stats(x):
    blocks = x[: len(x) // 20 * 20].reshape(20, -1).mean(axis=1)
    return x.mean(), blocks.std(ddof=1) / np.sqrt(20)


cube = [10.0] * 3
slanted = [[12, 0, 0], [5, 11, 0], [3, -4, 10]]
cases = {
    "8 atoms, 1000 K": lambda c: run(c, "He8", cube, 1000, 8, dt=1.0),
    "108 atoms, 50 K": lambda c: run(c, "Ar108", [20.0] * 3, 50, 108),
    "slanted cell": lambda c: run(c, "Ar32", slanted, 300, 32),
    "mixed masses (H and Xe)": lambda c: run(c, "H16Xe16", cube, 300, 32),
    "16 spring dumbbells (N2 masses)": lambda c: run(c, "N32", cube, 300, 16, k=2.0, dt=1.0, redraw=100),
    "Lennard-Jones argon, mean pressure / target": fluid,
}
if len(sys.argv) > 3:  # only the cases whose label contains this text
    cases = {k: v for k, v in cases.items() if sys.argv[3] in k}
print(f"ase {ase.__version__}; 1 is exact")
good = True
for label, case in cases.items():
    (b, be), (a, ae) = (case(load(path)) for path in sys.argv[1:3])
    ok = abs(b - 1) > 0.1 > abs(a - 1)
    good &= ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: before {b:.3f} +- {be:.3f}, after {a:.3f} +- {ae:.3f}", flush=True)
sys.exit(0 if good else 1)
