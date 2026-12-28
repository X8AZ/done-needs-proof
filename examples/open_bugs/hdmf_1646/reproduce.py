"""hdmf-dev/hdmf issue 1646: a list column with mixed types is silently cast to the type of its first element.

Writes the lists of the report to an HDF5 file, one row at a time, and reads them back.
Run with any Python that has hdmf installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys
import tempfile
from pathlib import Path

import hdmf
from hdmf.backends.hdf5 import HDF5IO
from hdmf.common import DynamicTable, get_manager


def write_and_read(values, path):
    table = DynamicTable(name="table", description="example")
    table.add_column(name="reaction_time", description="example")
    for value in values:
        table.add_row(reaction_time=value)
    with HDF5IO(path, manager=get_manager(), mode="w") as io:
        io.write(table)
    with HDF5IO(path, manager=get_manager(), mode="r") as io:
        data = io.read()["reaction_time"].data
        return data[:].tolist(), data.dtype


failed = False
with tempfile.TemporaryDirectory() as tmp:
    for i, values in enumerate(([1, 2.7], [2.7, 1], [True, 1.5], [1, 2], [True, "yes", False, "no"])):
        try:
            stored, dtype = write_and_read(values, str(Path(tmp, f"{i}.h5")))
        except Exception as e:  # the values have no type in common: an error is what the report asks for
            ok = "both numbers and strings" in str(e)
            result = f"error: {e}"
        else:
            ok = stored == values
            result = f"stored as {stored} ({dtype})"
        failed |= not ok
        print(f"{'ok  ' if ok else 'FAIL'} {values} {result}")
print("hdmf from", hdmf.__file__)
sys.exit(1 if failed else 0)
