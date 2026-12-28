"""The reviewer's extra inputs for pymatgen #4818: each compound in every element order, through the public classes.

Prints "same" or "ORDER" (the order changes the correction) with the corrections found. check_patch.py runs it in the
copy without and with patch.diff. Exit 0 if every input where all elements have an electronegativity is "same".
"""

import itertools
import os
import sys
import warnings
import zlib

warnings.filterwarnings("ignore")
sys.path.insert(0, os.path.join(os.getcwd(), "src"))
import pymatgen.analysis.compatibility as module
from pymatgen.analysis.compatibility import MaterialsProject2020Compatibility, MaterialsProjectAqueousCompatibility
from pymatgen.core import Composition, DummySpecies, Element, Lattice, Species, Structure
from pymatgen.entries.computed_entries import ComputedEntry, ComputedStructureEntry

GGA = {"run_type": "GGA"}
bound = MaterialsProject2020Compatibility(check_potcar=False)
no_value = {el.symbol for el in Element if el.X != el.X}  # X is NaN: He, Ne, Ar and Rf to Og
counts = {True: [0, 0], False: [0, 0]}  # all elements have X?: [inputs, order dependent]


def correction(comp, compat=bound, **data):
    entry = compat.process_entry(ComputedEntry(comp, 0, parameters=GGA, data=dict(data)))
    return "rejected" if entry is None else f"{entry.correction:.3f}"


def show(name, found, has_x=True):
    good = len(set(found)) == 1
    counts[has_x][0] += 1
    counts[has_x][1] += not good
    print(f"{'same ' if good else 'ORDER'} {name}: {' or '.join(sorted(set(found)))} eV")


def orders(name, amounts, **kwargs):
    found = [correction(dict(order), **kwargs) for order in itertools.permutations(amounts.items())]
    show(name, found, has_x=not no_value & {getattr(el, "symbol", el) for el in amounts})


formulas = "HPdRu HOsIrPd IrH IrH3 Mg2IrH5 PdHSi PdHO Cu30Si9 C60Se CSe2 CHSe PdD HDPd HAr LiHAr LiHeCl"
for formula in formulas.split():
    orders(formula, dict(Composition(formula).items()))
orders("Cu1.5 Si0.5", {"Cu": 1.5, "Si": 0.5})
orders("Pd+ and H- as species", {Species("Pd", 1): 1, Species("H", -1): 1})
orders("PdH with a dummy species", {DummySpecies("Xa", 0): 1, Element("H"): 1, Element("Pd"): 1})
for states in ({"Pd": 0, "H": 0}, {"Pd": -1, "H": 1}, {"Pd": 0.5, "H": -0.5}):
    orders(f"PdH, charges given as {states}", {"Pd": 1, "H": 1}, oxidation_states=states)
for option in ("no_check", "require_exact"):
    compat = MaterialsProject2020Compatibility(check_potcar=False, strict_anions=option)
    orders(f"PdH, strict_anions={option}", {"Pd": 1, "H": 1}, compat=compat)
orders("PdH, compat_type=GGA", {"Pd": 1, "H": 1}, compat=MaterialsProject2020Compatibility("GGA", check_potcar=False))

# rock-salt PdH as a structure: sites listed by hand, and in pymatgen's own sorted order, which puts H first
structure = Structure(Lattice.cubic(4.1), ["Pd", "H"], [[0, 0, 0], [0.5, 0.5, 0.5]])
found = []
for struct in (structure, structure.get_sorted_structure()):
    entry = bound.process_entry(ComputedStructureEntry(struct, 0, parameters=GGA))
    found.append(f"{entry.correction:.3f}")
show("PdH structure", found)
print("  PdH structure in pymatgen's sorted order:", found[1], "eV")

# the aqueous scheme, which uses the MP2020 scheme for solids
aqueous = MaterialsProjectAqueousCompatibility(bound, o2_energy=-4.9, h2o_energy=-14.9, h2o_adjustments=-0.2)
found = []
for comp in ({"Pd": 1, "H": 1}, {"H": 1, "Pd": 1}):
    done = aqueous.process_entries([ComputedEntry(comp, 0, parameters=GGA), ComputedEntry("H2", -6, parameters=GGA)])
    found += [f"{entry.correction:.3f}" for entry in done if len(entry.composition) == 2]
show("PdH, aqueous scheme", found)
for has_x, label in ((True, "all elements have an electronegativity"), (False, "one has none")):
    print(f"named inputs where {label}: {counts[has_x][0]}, order dependent: {counts[has_x][1]}")

# every pair of elements in five ratios
found = {}
for a, b in itertools.combinations([el.symbol for el in Element], 2):
    for n, m in ((1, 1), (1, 2), (2, 1), (1, 3), (3, 1)):
        found[a, n, b, m] = (correction({a: n, b: m}), correction({b: m, a: n}))
with_x = {key: pair for key, pair in found.items() if not no_value & {key[0], key[2]}}
rest = {key: pair for key, pair in found.items() if key not in with_x}
bad = sum(x != y for x, y in with_x.values())
print(f"{len(with_x)} binaries where both have an electronegativity, order dependent: {bad}")
print(f"{len(rest)} binaries where one has none, order dependent: {sum(x != y for x, y in rest.values())}")
untied = [pair for key, pair in with_x.items() if Element(key[0]).X != Element(key[2]).X]
print(f"checksum of the {len(untied)} without a tie: {zlib.crc32(repr(untied).encode()):08x}")
ties = sorted(el.symbol for el in Element for an in ("O", "F") if el.symbol != an and el.X == Element(an).X)
print("elements tied with O or F, where the +U correction would be affected:", ties or "none")
print("module from", os.path.dirname(os.path.abspath(module.__file__)))
sys.exit(1 if bad or counts[True][1] else 0)
