"""Print what a column holds after a write and a read, for lists beyond the report's, on HDF5 and Zarr, and the time
to infer the type of long lists. Run once without and once with the patch; other_inputs.txt holds both outputs.
Needs hdmf and hdmf-zarr."""

import tempfile
import time
import warnings
from pathlib import Path

import numpy as np
from hdmf.backends.hdf5 import HDF5IO
from hdmf.build import ObjectMapper
from hdmf.common import DynamicTable, VectorData, get_manager
from hdmf.spec import DatasetSpec
from hdmf_zarr import ZarrIO

warnings.simplefilter("ignore")


def write_and_read(io_class, values, path):
    column = VectorData(name="c", description="d", data=values)
    with io_class(path, manager=get_manager(), mode="w") as io:
        io.write(DynamicTable(name="t", description="d", columns=[column]))
    with io_class(path, manager=get_manager(), mode="r") as io:
        data = io.read()["c"].data
        return f"{data[:].tolist()} ({data.dtype})"


nan = float("nan")
cases = [
    [1, nan], [True, 2], [3, True], [np.float32(1), 1.1], [np.float32(1.5), 2], [np.int8(1), np.int64(300)],
    [np.uint8(1), -1], [[1, 2], [3, 4.5]], [np.array([1, 2]), np.array([1.5, 2.5])], [1, None], [1.5, None],
    [1, 2.7, None], [True, None], [1, "2"], ["a", 1], [2**53 + 1, 2.5], [np.int64(2**60 + 1), np.uint64(5)],
    [np.int64(1), np.uint64(2**63)], ["a", b"b"],
]
with tempfile.TemporaryDirectory() as tmp:
    for io_class in (HDF5IO, ZarrIO):
        for i, values in enumerate(cases):
            try:
                result = write_and_read(io_class, values, str(Path(tmp, f"{io_class.__name__}{i}")))
            except Exception as e:
                result = f"{type(e).__name__}: {e}".splitlines()[0]
            print(f"{io_class.__name__} {values} -> {result}")

spec = DatasetSpec("d", name="x")
for label, values in (("1,000,000 floats", [1.5] * 10**6), ("1,000,000 strings", ["a"] * 10**6)):
    start = time.process_time()
    ObjectMapper.convert_dtype(spec, values)
    print(f"time to infer the type of {label}: {time.process_time() - start:.2f} s")
