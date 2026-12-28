"""Inputs that neither the report nor other_inputs.py tried, written by the reviewer of the patch.

`simulate` really runs for the last line only; for the rest a stand-in returns at once. Prints what simulate_sweep did
with each input. Exit 0 = as expected with the patch. Run both ways with: python check_patch.py review_inputs.py
"""

import sys

import numpy as np
import softpotato
from softpotato.geometry import PlanarGeometry
from softpotato.reactions import Species
from softpotato.techniques import Chronoamperometry, CyclicVoltammetry, pipeline, simulate_sweep

species = [
    Species("Ox", diffusivity=1e-9, bulk_concentration=1.0, n_electrons=1),
    Species("Red", diffusivity=1e-9, bulk_concentration=0.0, n_electrons=-1),
]


class Subclass(np.ndarray):
    pass


def cv(v):
    return CyclicVoltammetry(E_start=0.4, E_vertex1=-0.4, E_vertex2=0.4, scan_rate=v, dE=0.002)


def any_value(_):
    return cv(0.1)


def keys(techniques, values):
    try:
        return repr(list(simulate_sweep(techniques, species, values=values)))
    except Exception as error:
        return type(error).__name__


ok = True


def check(name, got, expected):
    global ok
    ok &= got == expected
    print(f"{'ok  ' if got == expected else 'FAIL'} {name}: {got}")


real = pipeline.simulate
pipeline.simulate = lambda tech, mechanism, **kwargs: tech
two = np.array([0.1, 0.2])
locked = two.copy()
locked.setflags(write=False)
check("read-only array", keys(cv, locked), "[0.1, 0.2]")
check("array in falling order", keys(cv, np.logspace(-2, 0, 3)[::-1]), "[1.0, 0.1, 0.01]")
check("subclass of ndarray", keys(cv, two.view(Subclass)), "[0.1, 0.2]")
check("array of strings", keys(any_value, np.array(["slow", "fast"])), "['slow', 'fast']")
check("object array", keys(any_value, np.array(["a", 2, None], dtype=object)), "['a', 2, None]")
check("structured array", keys(any_value, np.array([(0.1, 1)], dtype=[("v", float), ("n", int)])), "[(0.1, 1)]")
check("repeated values collapse, as in a list", keys(cv, np.array([0.1, 0.1, 0.2])), keys(cv, [0.1, 0.1, 0.2]))
check("NaN is refused by the technique, as in a list", keys(cv, np.array([np.nan])), "ValueError")
check("masked element becomes None", keys(any_value, np.ma.array(two, mask=[0, 1])), "[0.1, None]")
check("datetime64[ns] array gives integers", keys(any_value, np.array([5], dtype="M8[ns]")), "[5]")
check("function calling a NumPy method, array", keys(lambda v: cv(v.round(2)), two), "AttributeError")
check("function calling a NumPy method, list(array)", keys(lambda v: cv(v.round(2)), list(two)) != "AttributeError", True)
check("range", keys(cv, range(1, 3)), "[1, 2]")
check("array of values with a list of techniques", keys([cv(0.1)], two), "ValueError")
check("array of values with a mapping", keys({1: cv(0.1)}, two), "ValueError")
pipeline.simulate = real


def currents(values):
    try:
        results = simulate_sweep(
            lambda E: Chronoamperometry(E, 0.1), species, values=values, geometry=PlanarGeometry(1e-4)
        )
    except TypeError:
        return ["TypeError"]
    return [result.current.tolist() for result in results.values()]


steps = np.linspace(-0.3, -0.1, 3)
same = currents(steps) == currents([float(E) for E in steps])
check("step potentials of a chronoamperometry, same currents as a list", same, True)
check("the caller's array is untouched", steps.tolist() == np.linspace(-0.3, -0.1, 3).tolist(), True)
print("softpotato from", softpotato.__file__)
sys.exit(0 if ok else 1)
