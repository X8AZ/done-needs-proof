"""Other kinds of `values`, and the array sweep passed on to plot_sweep and analyze_randles_sevcik.

`simulate` really runs for the last line only; for the rest a stand-in returns at once, because only the handling of
`values` is of interest. Prints what simulate_sweep did with each kind. Exit 0 = as expected.
"""

import sys

import numpy as np
import softpotato
from softpotato.geometry import PlanarGeometry
from softpotato.reactions import ButlerVolmer, Species
from softpotato.techniques import CyclicVoltammetry, analyze_randles_sevcik, pipeline, plot_sweep, simulate_sweep

ox = Species("Ox", diffusivity=1e-9, bulk_concentration=1.0, n_electrons=1)
red = Species("Red", diffusivity=1e-9, bulk_concentration=0.0, n_electrons=-1)
area = 1e-4


def cv(v):
    return CyclicVoltammetry(E_start=0.4, E_vertex1=-0.4, E_vertex2=0.4, scan_rate=v, dE=0.002)


def keys(values):
    try:
        return repr(list(simulate_sweep(cv, [ox, red], values=values)))
    except (TypeError, ValueError) as error:
        return type(error).__name__


ok = True


def check(name, got, expected):
    global ok
    ok &= got == expected
    print(f"{'ok  ' if got == expected else 'FAIL'} {name}: {got}")


real = pipeline.simulate
pipeline.simulate = lambda tech, mechanism, **kwargs: tech
check("list", keys([0.2, 0.4]), "[0.2, 0.4]")
check("tuple", keys((0.2, 0.4)), "[0.2, 0.4]")
check("float array", keys(np.array([0.2, 0.4])), "[0.2, 0.4]")
check("integer array", keys(np.arange(1, 3)), "[1, 2]")
check("one-element array", keys(np.array([0.2])), "[0.2]")
check("every second element of an array", keys(np.array([0.2, 0.3, 0.4])[::2]), "[0.2, 0.4]")
check("empty list", keys([]), "ValueError")
check("empty array", keys(np.array([])), "ValueError")
check("2D array", keys(np.array([[0.2, 0.4]])), "TypeError")
check("0D array", keys(np.array(0.2)), "TypeError")
check("string", keys("ab"), "TypeError")
check("generator", keys(v for v in (0.2, 0.4)), "TypeError")
single = np.array([0.2, 0.4], dtype=np.float32)
try:
    found = all(v in simulate_sweep(cv, [ox, red], values=single) for v in single)
except TypeError:
    found = "TypeError"
check("float32 array, results found by the array's own elements", found, True)
pipeline.simulate = real


def used(values):
    try:
        results = simulate_sweep(
            cv, [ox, red], values=values, geometry=PlanarGeometry(area), kinetics=ButlerVolmer(k0=1e-2, alpha=0.5)
        )
    except TypeError:
        return "TypeError"
    labels = [text.get_text() for text in plot_sweep(results)[1].get_legend().get_texts()]
    fit = analyze_randles_sevcik(results, n=1, area=area, c_bulk=1.0)
    return f"labels {labels}, fitted D {fit.d:.3e}"


rates = [0.05, 0.1, 0.2]
check("plot_sweep and analyze_randles_sevcik, array as list", used(np.array(rates)), used(rates))
print("softpotato from", softpotato.__file__)
sys.exit(0 if ok else 1)
