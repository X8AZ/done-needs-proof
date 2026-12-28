"""For ragged columns beyond the report's: does index i - n give the same as index i for every row i of n, and does
index -n - 1 raise IndexError? Prints one line per kind of column. Exit 0 = all right.
Needs hdmf, zarr and pynwb. check_patch.py runs it
without and with the patch; other_inputs.txt holds that output."""

import sys
import tempfile
import warnings
from datetime import datetime, timezone
from pathlib import Path

import hdmf
import numpy as np
import zarr
from hdmf.backends.hdf5 import HDF5IO
from hdmf.common import AlignedDynamicTable, DynamicTable, VectorData, VectorIndex, get_manager
from pynwb import NWBFile

warnings.simplefilter("ignore")
N = 4


def plain(value):
    """Nested lists of plain values, so that any two results can be compared."""
    if hasattr(value, "values") and hasattr(value, "index"):  # DataFrame
        value = value.values
    if isinstance(value, np.ndarray):
        value = value.tolist()
    if isinstance(value, (list, tuple)):
        return [plain(v) for v in value]
    return value.item() if isinstance(value, np.generic) else value


def attempt(lookup, i):
    try:
        return plain(lookup(i))
    except Exception as e:
        return type(e).__name__


def make_table(references=True):
    table = DynamicTable(name="t", description="d")
    table.add_column("x", "ragged", index=True)
    table.add_column("xx", "doubly ragged", index=2)
    table.add_column("e", "ragged, first row empty", index=True)
    if references:
        other = DynamicTable(name="other", description="d", id=list(range(N)))
        other.add_column("y", "plain", data=[10 * i for i in range(N)])
        table.add_column("r", "ragged references to rows of another table", index=True, table=other)
    for i in range(N):
        row = {"r": [i, 0]} if references else {}
        table.add_row(x=list(range(i + 1)), xx=[[i], [i, 10 * i]], e=[i] * i, **row)
    return table


def lookups(table, where):
    for name in ("x", "xx", "e"):
        yield f"{where}, column {name}", table[name].__getitem__
    yield f"{where}, column x, numpy integer", lambda i: table["x"][np.int64(i)]
    yield f"{where}, column x, list of two rows", lambda i: table["x"][[i, 1]]
    yield f"{where}, column x, array of two rows", lambda i: table["x"][np.array([i, 1])]
    yield f"{where}, table[i, 'x']", lambda i: table[i, "x"]
    if "r" in table.colnames:
        yield f"{where}, column r", table["r"].__getitem__
        yield f"{where}, column r as row numbers", lambda i: table["r"].get(i, index=True)
    yield f"{where}, whole row", lambda i: table.get(i, index=True)


wrong = 0


def check(name, lookup):
    global wrong
    same = [attempt(lookup, i - N) == attempt(lookup, i) for i in range(N)]
    readable = all(isinstance(attempt(lookup, i), list) for i in range(N))
    outside = attempt(lookup, -N - 1)
    ok = readable and all(same) and outside in ("IndexError", "BoundsCheckError")
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {name}: rows right {sum(same)} of {N}, index {-N - 1} raises {outside}")


for case in lookups(make_table(), "list"):
    check(*case)

data = VectorData(name="x", description="d", data=np.arange(10))
for name, ends in (("numpy", np.array([1, 3, 6, 10])), ("zarr", zarr.array(np.array([1, 3, 6, 10])))):
    check(f"index held in a {name} array", VectorIndex(name="x_index", data=ends, target=data).__getitem__)

aligned = AlignedDynamicTable(name="a", description="d", category_tables=[make_table(references=False)])
for _ in range(N):
    aligned.id.append(0)
check("AlignedDynamicTable, whole row", lambda i: aligned[i])

with tempfile.TemporaryDirectory() as tmp:
    path = str(Path(tmp, "t.h5"))
    with HDF5IO(path, manager=get_manager(), mode="w") as io:
        io.write(make_table(references=False))
    with HDF5IO(path, manager=get_manager(), mode="r") as io:
        for case in lookups(io.read(), "HDF5 file"):
            check(*case)

nwbfile = NWBFile("d", "id", datetime(2026, 1, 1, tzinfo=timezone.utc))
for i in range(N):
    nwbfile.add_unit(spike_times=[float(i)] * (i + 1))
check("PyNWB Units.get_unit_spike_times", nwbfile.units.get_unit_spike_times)

print("kinds that are wrong:", wrong)
print("hdmf from", hdmf.__file__)
sys.exit(1 if wrong else 0)
