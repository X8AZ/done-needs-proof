"""Inputs tried by the second agent: what is stored and read back, on HDF5 and Zarr. Run once without and once with
the patch; review_inputs.txt holds both outputs. Needs hdmf and hdmf-zarr."""

import enum
import tempfile
import warnings
from datetime import datetime
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import zarr
from hdmf.backends.hdf5 import H5DataIO, HDF5IO
from hdmf.build import BuildManager, ObjectMapper, TypeMap
from hdmf.common import DynamicTable, ElementIdentifiers, VectorData, get_manager
from hdmf.container import Container
from hdmf.data_utils import DataChunkIterator
from hdmf.spec import AttributeSpec, GroupSpec, NamespaceCatalog, SpecCatalog, SpecNamespace
from hdmf.utils import docval
from hdmf_zarr import ZarrIO

warnings.simplefilter("ignore")


class Level(enum.IntEnum):
    LOW = 1


class Foo(Container):
    @docval({"name": "name", "type": str, "doc": "name"}, {"name": "attr", "type": list, "doc": "a list"})
    def __init__(self, **kwargs):
        super().__init__(name=kwargs["name"])
        self.attr = kwargs["attr"]


def column(data):
    ids = ElementIdentifiers(name="id", data=[0, 1])
    return DynamicTable(name="t", description="d", id=ids, columns=[VectorData(name="c", description="d", data=data)])


def ragged(*rows):
    table = DynamicTable(name="t", description="d")
    table.add_column("c", "d", index=True)
    for row in rows:
        table.add_row(c=row)
    return table


def store_table(io_class, table, path):
    with io_class(path, manager=get_manager(), mode="w") as io:
        io.write(table)
    opened = h5py.File(path) if io_class is HDF5IO else zarr.open(path, mode="r")
    data = opened["c"]
    return f"{data[:].tolist()} ({data.dtype})"


def store_attribute(io_class, value, path):
    """The list as an attribute whose spec says 'numeric'."""
    spec = GroupSpec("d", data_type_def="Foo", attributes=[AttributeSpec("attr", "d", "numeric", shape=[None])])
    catalog = SpecCatalog()
    catalog.register_spec(spec, "test.yaml")
    namespaces = NamespaceCatalog()
    namespace = SpecNamespace("d", "core", [{"source": "test.yaml"}], version="1.0.0", catalog=catalog)
    namespaces.add_namespace("core", namespace)
    type_map = TypeMap(namespaces)
    type_map.register_container_type("core", "Foo", Foo)
    type_map.register_map(Foo, ObjectMapper)
    with io_class(path, manager=BuildManager(type_map), mode="w") as io:
        io.write(Foo(name="root", attr=value))
    opened = h5py.File(path) if io_class is HDF5IO else zarr.open(path, mode="r")
    return str(opened.attrs["attr"])


seconds = np.timedelta64(5, "s")
lists = {
    "tuple (1, 2.7)": lambda: column((1, 2.7)),
    "ragged rows [1, 2], [2.5]": lambda: ragged([1, 2], [2.5]),
    "ragged rows [1, 2], ['a']": lambda: ragged([1, 2], ["a"]),
    "from_dataframe, object column 1, 2.7": lambda: DynamicTable.from_dataframe(
        pd.DataFrame({"c": pd.Series([1, 2.7], dtype=object)}), name="t"),
    "H5DataIO([1, 2.7])": lambda: column(H5DataIO([1, 2.7], compression="gzip")),
    "DataChunkIterator(iter([1, 2.7]), buffer_size=1)": lambda: column(
        DataChunkIterator(iter([1, 2.7]), buffer_size=1)),
    "[1, 2.5, 2**70]": lambda: ragged([1, 2.5, 2**70]),
}
for text, value in (
    ("[1, Decimal('2.7')]", [1, Decimal("2.7")]), ("[1, Fraction(5, 2)]", [1, Fraction(5, 2)]),
    ("[1, datetime]", [1, datetime(2020, 1, 1)]), ("[1, timedelta64 5 s]", [1, seconds]),
    ("[1.5, timedelta64 5 s]", [1.5, seconds]), ("[timedelta64 5 s, 1]", [seconds, 1]),
    ("[1, complex64 1+2j]", [1, np.complex64(1 + 2j)]), ("[1.5, longdouble 2.5]", [1.5, np.longdouble(2.5)]),
    ("[float16 1, 70000]", [np.float16(1), 70000]), ("[IntEnum, 2.5]", [Level.LOW, 2.5]),
    ("[2, IntEnum]", [2, Level.LOW]), ("[1, 0-d array 2.5]", [1, np.array(2.5)]),
    ("[1, np.str_ '2']", [1, np.str_("2")]), ("[1, b'2']", [1, b"2"]), ("[1.5, 'nan']", [1.5, "nan"]),
    ("[1.5, pd.NA]", [1.5, pd.NA]), ("[[1, 2], ['a', 'b']]", [[1, 2], ["a", "b"]]),
    ("[[1, 2], array [1.5, 2.5]]", [[1, 2], np.array([1.5, 2.5])]), ("[True, uint8 200]", [True, np.uint8(200)]),
    ("[int32 -1, uint32 2**32 - 1]", [np.int32(-1), np.uint32(2**32 - 1)]),
):
    lists[text] = lambda value=value: column(value)

with tempfile.TemporaryDirectory() as tmp:
    jobs = [(text, store_table, make) for text, make in lists.items()]
    jobs += [(f"attribute {v}", store_attribute, lambda v=v: v) for v in ([1, 2.7], [1, "a"])]
    for io_class in (HDF5IO, ZarrIO):
        for i, (text, store, make) in enumerate(jobs):
            if io_class is ZarrIO and text.startswith("H5DataIO"):
                continue
            try:
                result = store(io_class, make(), str(Path(tmp, f"{io_class.__name__}{i}")))
            except Exception as e:
                cause = f" <- {e.__cause__}" if e.__cause__ else ""
                result = f"{type(e).__name__}: {e}{cause}".splitlines()[0]
            print(f"{io_class.__name__} {text} -> {result}")
