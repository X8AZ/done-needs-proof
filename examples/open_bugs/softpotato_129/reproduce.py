"""oliverrdz/softpotato issue 129: simulate_sweep refuses a 1D NumPy array of parameter values.

Runs the report's sweep twice, with the five scan rates as a NumPy array and as a list. The list works in every version,
so the array must give the same five results. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import numpy as np
import softpotato
from softpotato.geometry import PlanarGeometry
from softpotato.reactions import ButlerVolmer, Species
from softpotato.techniques import CyclicVoltammetry, simulate_sweep

common = dict(diffusivity=1e-9, standard_potential=0.0)
ox = Species("Ox", bulk_concentration=1.0, n_electrons=1, **common)
red = Species("Red", bulk_concentration=0.0, n_electrons=-1, **common)


def sweep(values):
    return simulate_sweep(
        lambda v: CyclicVoltammetry(
            E_start=0.4, E_vertex1=-0.4, E_vertex2=0.4, scan_rate=v, n_cycles=1, dE=0.002
        ),
        [ox, red],
        values=values,
        geometry=PlanarGeometry(area=1e-4),
        kinetics=ButlerVolmer(k0=1e-4, alpha=0.5, E0=0.0, n=1),
    )


scan_rates = np.linspace(0.2, 1, 5)
from_list = sweep([float(v) for v in scan_rates])
print(f"ok   values as a list: {len(from_list)} results")
try:
    from_array = sweep(scan_rates)
except TypeError as error:
    fixed = False
    print(f"FAIL values as a NumPy array: TypeError: {error}")
else:
    fixed = list(from_array) == list(from_list) and all(
        np.array_equal(from_array[v].current, from_list[v].current) for v in from_list
    )
    print(f"{'ok  ' if fixed else 'FAIL'} values as a NumPy array: {len(from_array)} results, same as the list: {fixed}")

print("softpotato from", softpotato.__file__)
sys.exit(0 if fixed else 1)
