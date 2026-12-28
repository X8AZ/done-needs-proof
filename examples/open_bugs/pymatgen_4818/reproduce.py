"""pymatgen #4818: does the MP2020 correction of a compound depend on the order its elements are written in?

Exit 0 if no order of the elements changes a correction, 1 if one does.
Run it in a copy of the pymatgen repository; check_patch.py does that with and without patch.diff.
"""

import itertools
import os
import sys
import warnings
import zlib

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.join(os.getcwd(), "src"))
from monty.serialization import loadfn

import pymatgen.analysis.compatibility as module
from pymatgen.core import Composition, Element
from pymatgen.entries.compatibility import MaterialsProject2020Compatibility
from pymatgen.entries.computed_entries import ComputedEntry

compat = MaterialsProject2020Compatibility(check_potcar=False)
ANIONS = ("Br", "I", "Se", "Si", "Sb", "Te", "H", "N", "F", "Cl")  # the list in get_adjustments


def corrections(amounts):
    """The correction in eV for every order of the elements, the order as given first."""
    result = []
    for order in itertools.permutations(amounts.items()):
        entry = ComputedEntry(dict(order), 0, parameters={"run_type": "GGA"})
        try:
            adjustments = compat.get_adjustments(entry)
            result.append(f"{sum(a.value for a in adjustments):.3f}")
        except module.CompatibilityError:  # e.g. an Fe oxide without a U value
            result.append("rejected")
    return result


wrong = 0


def show(name, amounts):
    global wrong
    found = corrections(amounts)
    good = len(set(found)) == 1
    wrong += not good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {found[0]} eV as written, {found[-1]} eV reversed")


show("PdH (the report)", {"Pd": 1, "H": 1})
show("PdH2, where pymatgen guesses H -1", {"Pd": 1, "H": 2})
show("CSe3, where pymatgen guesses C -2 and Se +2/3", {"C": 1, "Se": 3})
for anion in ANIONS:
    for other in Element:
        if other.X == Element(anion).X and other.symbol != anion:
            show(f"Li + {other.symbol} + {anion}", {"Li": 1, other.symbol: 1, anion: 1})

# every formula in the experimental data that pymatgen ships
rows = loadfn(os.path.join(os.path.dirname(module.__file__), "exp_compounds.json.gz"))
formulas = sorted({row["formula"] for row in rows})
values = {f: corrections(Composition(f).get_el_amt_dict()) for f in formulas}
unstable = [f for f in formulas if len(set(values[f])) > 1]
wrong += len(unstable)
print(f"{len(formulas)} shipped formulas, order changes the correction of {len(unstable)}:", *unstable)


def tied(formula):
    xs = [el.X for el in Composition(formula)]
    return xs.count(max(xs)) > 1


rest = [f for f in formulas if not tied(f)]
print(f"checksum of the corrections of the {len(rest)} without a tie at the top: "
      f"{zlib.crc32(repr([values[f] for f in rest]).encode()):08x}")
print("module from", os.path.dirname(os.path.abspath(module.__file__)))
sys.exit(1 if wrong else 0)
