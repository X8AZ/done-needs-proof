"""cclib issue 1955: the CML and CJSON writers ignore `indices` and always write the last geometry.

Run with cclib installed: python reproduce.py
Exit code 1 and "WRONG" lines before the fix, exit code 0 after it. The molecule and the calls are the ones in the
issue (as summarised in candidates.jsonl); the bond part, which needs Open Babel, was added here.
"""

import json
import logging
import re
import sys

from cclib.io import ccwrite
from cclib.parser.data import ccData

import numpy as np


logging.disable(logging.CRITICAL)  # cclib warns that charge and multiplicity are missing; not the point here


def cml_x(text):
    return [float(x) for x in re.findall(r'x3="([^"]+)"', text)]


def cjson_x(text):
    return json.loads(text)["atoms"]["coords"]["3d"][::3]


def xyz_x(text):
    return [float(line.split()[1]) for line in text.strip().splitlines()[2:]]


wrong = 0


def check(what, got, want):
    global wrong
    wrong += got != want
    print(f"{'ok   ' if got == want else 'WRONG'} {what}: got {got}, wanted {want}")


one_atom = ccData(
    {
        "natom": 1,
        "atomnos": np.array([1]),
        "atomcoords": np.array([[[0.0, 0.0, 0.0]], [[1.0, 0.0, 0.0]], [[2.0, 0.0, 0.0]]]),
        "metadata": {"comments": ["g0", "g1", "g2"]},
    }
)
for name, read in (("xyz", xyz_x), ("cml", cml_x), ("cjson", cjson_x)):
    check(f"{name}, indices=[1], x", read(ccwrite(one_atom, name, indices=[1])), [1.0])
    check(f"{name}, no indices, x", read(ccwrite(one_atom, name)), [2.0])

# Two hydrogens that are bonded only in geometry 1: the bonds must belong to the same geometry as the atoms.
two_atoms = ccData(
    {
        "natom": 2,
        "atomnos": np.array([1, 1]),
        "atomcoords": np.array([[[0.0, 0.0, 0.0], [x, 0.0, 0.0]] for x in (4.0, 0.74, 5.0)]),
    }
)
bonds = json.loads(ccwrite(two_atoms, "cjson", indices=[1])).get("bonds")
if bonds is None:
    print("not checked: bonds (Open Babel is not installed)")
else:
    check("cjson, indices=[1], bonded pair", bonds["connections"]["index"], [0, 1])
    check("cml, indices=[1], bonds", ccwrite(two_atoms, "cml", indices=[1]).count("<bond "), 1)

sys.exit(1 if wrong else 0)
