"""Inputs the first report did not mention, for coffea issue 1710. Written by the reviewing agent, not the author.

Run in the root of a coffea checkout, with coffea and its dask, dask-awkward and graphed extras installed:
python review_inputs.py
Exit code 1 if any case is wrong. The b-tag cases compare against a separate row-by-row reading of the csv files.
"""

import csv
import gzip
import sys

import awkward as ak
import dask_awkward as dak
import graphed
import numpy as np
from graphed.awkward import AwkwardBackend, from_awkward

from coffea.btag_tools import BTagScaleFactor
from coffea.lookup_tools.dense_mapped_lookup import dense_mapped_lookup

wrong = inputs = 0


def report(what, ok, detail=""):
    global wrong, inputs
    inputs += 1
    wrong += not ok
    print(f"{'ok   ' if ok else 'WRONG'} {inputs}. {what}{': ' if detail else ''}{detail}")


def check(what, call, want):
    try:
        got = call()
    except Exception as error:
        report(what, False, f"{type(error).__name__}: {str(error).splitlines()[0]}")
        return
    ok = ak.to_list(got) == want
    report(what, ok, f"got {ak.to_list(got)}" + ("" if ok else f", wanted {want}"))


def raises(what, call, text):
    try:
        got = call()
    except ValueError as error:
        report(what, text in str(error), "ValueError")
    else:
        report(what, False, f"got {ak.to_list(got)}, wanted a ValueError")


def lookup(mapping, formulas, feval_dim=0):
    edges = [np.arange(n + 1.0) for n in np.shape(mapping)]
    return dense_mapped_lookup(edges, np.array(mapping), np.array(formulas), feval_dim)


# bin 0 is 2, bin 1 has no correction, bin 2 is 9.5 + x
look = lookup([0, -1, 1], ["2.0", "9.5 + x"])
jagged = ak.Array([[0.5, 1.5], [], [2.5]])
check("dask-awkward array", lambda: look(dak.from_awkward(jagged, 2), ignore_missing=True).compute(), [[2, 1], [], [12]])
raises(
    "dask-awkward array without ignore_missing",
    lambda: look(dak.from_awkward(jagged, 2)).compute(),
    "No correction was available",
)
check("2-dimensional numpy array", lambda: look(np.array([[0.5, 1.5], [1.5, 2.5]]), ignore_missing=True), [[2, 1], [1, 12]])
single = np.array([0.5, 1.5, 2.5], dtype="f4")
result = look(single, ignore_missing=True)
report("float32 values", result.tolist() == [2, 1, 12] and result.dtype == np.float32, f"got {result}, {result.dtype}")
check("integer values", lambda: look(np.array([0, 1, 2]), ignore_missing=True), [2, 1, 11.5])
check("empty array", lambda: look(np.array([]), ignore_missing=True), [])
check("missing values in an awkward array", lambda: look(ak.Array([1.5, None, 0.5]), ignore_missing=True), [1, None, 2])
check(
    "out of range on both sides, both end bins missing",
    lambda: lookup([-1, 0, -1], ["7.0"])(np.array([-5.0, 1.5, 50.0]), ignore_missing=True),
    [1, 7, 1],
)
check(
    "no feval_dim, and only the unused last formula needs x",
    lambda: lookup([0, -1], ["2.0", "x"], None)(np.array([0.5, 1.5]), ignore_missing=True),
    [2, 1],
)
two = lookup([[0, -1], [-1, 1]], ["2.0", "9.5 + x"], 1)
check(
    "two axes, jagged awkward arrays",
    lambda: two(ak.Array([[0.5], [1.5, 1.5]]), ak.Array([[1.5], [1.5, 0.5]]), ignore_missing=True),
    [[1], [11, 1]],
)
session = graphed.Session(AwkwardBackend())
deferred = look(from_awkward("x", jagged, session=session), ignore_missing=True)
check("graphed array", lambda: session.materialize(deferred), [[2, 1], [], [12]])


def table(name):
    with (gzip.open if name.endswith("gz") else open)(name, "rt") as f:
        rows = [[cell.strip() for cell in row] for row in csv.reader(f, skipinitialspace=True)][1:]
    return [(r[0], r[1], r[2], int(r[3]), *map(float, r[4:10]), r[10].strip()) for r in rows if r]


def expected(rows, point, shift, flavor, eta, pt, discr):
    """The formula of the row that holds this jet, or 1 without one. An eta < 0 may use the row for |eta|."""
    btv = {5: 0, 4: 1, 0: 2}[flavor]
    for e in (eta, -eta) if eta < 0 else (eta,):
        for r in rows[shift, btv]:
            if r[4] <= e < r[5] and r[6] <= pt < r[7] and (point != 3 or r[8] <= discr < r[9]):
                x = discr if point == 3 else pt
                return eval(r[10], {"log": np.log, "sqrt": np.sqrt, "x": x})
    return 1.0


rng = np.random.default_rng(20261228)
for name, point, methods in (
    ("testBTagSF.btag.csv", 0, "comb,comb,incl"),
    ("testBTagSF.btag.csv", 2, "mujets,mujets,incl"),
    ("testBTagSF.btag.csv", 3, "iterativefit,iterativefit,iterativefit"),
    ("DeepJet_102XSF_WP_V1.btag.csv.gz", 1, "comb,comb,incl"),
    ("DeepCSV_102XSF_V1.btag.csv.gz", 1, "comb,comb,incl"),
    ("DeepCSV_102XSF_V1.btag.csv.gz", 3, "iterativefit"),
    ("DeepCSV_102XSF_V1.btag.csv.gz", 3, "iterativefit,iterativefit,iterativefit"),
    ("DeepCSV_2016LegacySF_V1_TuneCP5.btag.csv.gz", 3, "iterativefit,iterativefit,iterativefit"),
):
    path = "tests/samples/" + name
    sf = BTagScaleFactor(path, point, methods)
    method = methods.split(",")  # b, c, light: with one name only, the class keeps the b rows and drops the others
    rows = {}
    for r in table(path):
        if int(r[0]) == point and r[3] < len(method) and r[1] == method[r[3]]:
            rows.setdefault((r[2], r[3]), []).append(r)
    shifts = sorted({s for s, _ in rows})
    if len(shifts) > 10:  # each formula is compiled, and all of them take minutes and gigabytes
        shifts = [s for s in ("central", "up_jes", "down_hf", "up_cferr1") if s in shifts]
    rows = {(s, b): rows.get((s, b), []) for s in shifts for b in range(3)}
    n = 150
    flavor = rng.choice([0, 4, 5], n)
    eta, pt, discr = rng.uniform(-2.39, 2.39, n), rng.uniform(31, 590, n), rng.uniform(0.001, 0.999, n)
    bad = missing = 0
    for shift in shifts:
        want = np.array([expected(rows, point, shift, *jet) for jet in zip(flavor.tolist(), eta, pt, discr)])
        got = sf.eval(shift, flavor, eta, pt, discr, ignore_missing=True)
        bad += int((~np.isclose(got, want, rtol=1e-9)).sum())
        missing += int(sum(not rows[shift, {5: 0, 4: 1, 0: 2}[f]] for f in flavor.tolist()))
    report(
        f"{name}, working point {point}, {methods}",
        bad == 0,
        f"{bad} wrong of {n * len(shifts)} values ({len(shifts)} shifts, {missing} for a flavor without rows)",
    )

print(f"inputs: {inputs}, wrong: {wrong}")
sys.exit(1 if wrong else 0)
