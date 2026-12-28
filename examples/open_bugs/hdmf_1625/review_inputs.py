"""Inputs tried by the reviewer, who did not write the patch. Each ragged column is compared with a plain Python list of
its rows, for every index from -n - 3 to n + 2: inside the list's range the values must agree, outside it an error is due.
Needs hdmf, hdmf-zarr and pynwb (the command is claim HDMF-1625-4 in claims.json). Exit 0 = all right."""

import random
import sys
import tempfile
import warnings
from datetime import datetime, timezone
from pathlib import Path

import hdmf
import numpy as np
from hdmf.backends.hdf5 import H5DataIO, HDF5IO
from hdmf.common import DynamicTable, DynamicTableRegion, EnumData, VectorData, VectorIndex, get_manager
from hdmf_zarr.backend import ZarrIO
from pynwb import NWBFile

warnings.simplefilter("ignore")


def plain(v):
    if hasattr(v, "iloc"):
        v = v.values
    if isinstance(v, np.ndarray):
        v = v.tolist()
    if isinstance(v, (list, tuple)):
        return [plain(x) for x in v]
    return v.item() if isinstance(v, np.generic) else v


wrong = 0


def report(name, bad, total):
    global wrong
    wrong += bool(bad)
    print(f"{'FAIL' if bad else 'ok  '} {name}: {total - len(bad)} of {total} right" + (f"; wrong: {bad[:4]}" if bad else ""))


def against_list(name, lookup, rows):
    n, bad = len(rows), []
    indices = range(-n - 3, n + 3)
    for i in indices:
        try:
            got = plain(lookup(i))
        except IndexError:  # zarr's BoundsCheckError is one too
            got = "error"
        if got != (rows[i] if -n <= i < n else "error"):
            bad.append(i)
    report(name, bad, len(indices))


def equal(name, lookup, expected):
    try:
        got = plain(lookup())
    except Exception as e:
        got = type(e).__name__
    report(name, [] if got == expected else [got], 1)


def column(rows, wrap=lambda ends: ends):
    data = VectorData(name="x", description="d", data=[v for row in rows for v in row])
    return VectorIndex(name="x_index", data=wrap(np.cumsum([len(r) for r in rows]).tolist()), target=data)


rng = random.Random(1625)
rows = [[rng.randrange(1000) for _ in range(rng.randrange(5))] for _ in range(300)]
against_list("300 random rows, some empty, more values than fit in uint8", column(rows).__getitem__, rows)
against_list("all rows empty", column([[], [], []]).__getitem__, [[], [], []])
against_list("no rows", column([]).__getitem__, [])
against_list("index wrapped in H5DataIO, not yet written", column(rows[:9], H5DataIO).__getitem__, rows[:9])
equal("128 rows, np.int8(-128)", lambda: column([[i] for i in range(128)])[np.int8(-128)], [0])
equal("list with the first row twice, [-3, 0, -1]", lambda: column([[1], [2, 3], [4]])[[-3, 0, -1]], [[1], [1], [4]])
equal("slice [-3:-1]", lambda: column([[1], [2, 3], [4]])[-3:-1], [[1], [2, 3]])
equal("slice [::-1]", lambda: column([[1], [2, 3], [4]])[::-1], [[4], [2, 3], [1]])
equal("boolean mask", lambda: column([[1], [2, 3], [4]])[[True, False, True]], [[1], [4]])
equal("list with one row too far, [-1, -4]", lambda: column([[1], [2, 3], [4]])[[-1, -4]], "IndexError")

triple = [[[[1, 2], [3]], [[4]]], [[[5]]], [[[6], []], [[7, 8]]]]
table = DynamicTable(name="t", description="d")
table.add_column("xxx", "triply ragged", index=3)
for row in triple:
    table.add_row(xxx=row)
against_list("triply ragged column", table["xxx"].__getitem__, triple)
table.add_row(xxx=[[[9]]])
against_list("triply ragged column after another add_row", table["xxx"].__getitem__, triple + [[[[9]]]])

enum = EnumData(name="e", description="d", data=[0, 1, 1, 0, 1], elements=VectorData(name="e_elements", description="d", data=["a", "b"]))
against_list("ragged EnumData", VectorIndex(name="e_index", data=[2, 3, 5], target=enum).__getitem__, [["a", "b"], ["b"], ["a", "b"]])

table = DynamicTable(name="t", description="d")
table.add_column("x", "ragged", index=True)
for row in ([1], [2, 3], [4]):
    table.add_row(x=row)
against_list("table.get(i, df=False)", lambda i: table.get(i, df=False)[1], [[1], [2, 3], [4]])
equal("table[[-3, -1]]", lambda: table[[-3, -1]]["x"].tolist(), [[1], [4]])
region = DynamicTableRegion(name="r", data=[0, 2, 1], description="d", table=table)
against_list("region into a ragged table", lambda i: region[i]["x"].iloc[0], [[1], [4], [2, 3]])

with tempfile.TemporaryDirectory() as tmp:
    for name, io_class, path in (("HDF5", HDF5IO, "t.h5"), ("Zarr", ZarrIO, "t.zarr")):
        path = str(Path(tmp, path))
        fresh = DynamicTable(name="root", description="d")  # hdmf-zarr cannot read back a top-level table of another name
        fresh.add_column("x", "ragged", index=True)
        for row in ([1], [2, 3], [4]):
            fresh.add_row(x=row)
        with io_class(path, manager=get_manager(), mode="w") as io:
            io.write(fresh)
        with io_class(path, manager=get_manager(), mode="r") as io:
            read = io.read()
            against_list(f"{name} file, column", read["x"].__getitem__, [[1], [2, 3], [4]])
            against_list(f"{name} file, whole row", lambda i: read[i]["x"].iloc[0], [[1], [2, 3], [4]])
    with HDF5IO(str(Path(tmp, "t.h5")), manager=get_manager(), mode="a") as io:
        read = io.read()
        read.add_row(x=[5, 6])
        against_list("HDF5 file opened with 'a', after add_row", read["x"].__getitem__, [[1], [2, 3], [4], [5, 6]])

nwbfile = NWBFile("d", "id", datetime(2026, 1, 1, tzinfo=timezone.utc))
for i in range(3):
    nwbfile.add_unit(spike_times=[float(i)], obs_intervals=[[float(i), i + 1.0]])
against_list("PyNWB Units.get_unit_obs_intervals", nwbfile.units.get_unit_obs_intervals, [[[float(i), i + 1.0]] for i in range(3)])

print("inputs that are wrong:", wrong)
print("hdmf from", hdmf.__file__)
sys.exit(1 if wrong else 0)
