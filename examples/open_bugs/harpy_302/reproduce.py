"""harpy #302: bin_counts on labels with at most 255 instances. Exit 1 with the bug, 0 without.

The first case is the example given in the issue; the others were added. Each line says whether a table was made and the
type of its instance ids.
"""

import logging
import sys
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

import anndata as ad
import harpy as hp
import numpy as np
import pandas as pd
from loguru import logger
from scipy import sparse
from spatialdata import SpatialData
from spatialdata.models import Labels2DModel, TableModel

logger.remove()
logging.disable(logging.WARNING)
print(f"harpy from {Path(hp.__file__).parent.parent}")
ID = "cell_ID"
failures = 0


def spots():
    adata = ad.AnnData(
        X=sparse.csr_matrix(np.eye(2, dtype=np.float32)),
        obs=pd.DataFrame(index=["a", "b"]),
        var=pd.DataFrame(index=["gene1", "gene2"]),
    )
    adata.obsm["spatial"] = np.array([[5.0, 5.0], [15.0, 5.0]])
    return SpatialData(tables={"spots": TableModel.parse(adata)})


def report(case, sdata, *labels_names, want_ids):
    """Bin the spots into each labels element in turn, all into one table."""
    global failures
    try:
        for name in labels_names:
            sdata = hp.tb.bin_counts(sdata, table_name="spots", labels_name=name, output_table_name="binned")
        table = sdata["binned"]
        ids = table.obs[ID]
        counts = np.asarray(sparse.csr_matrix(table.X[:]).todense())
        good = (
            ids.tolist() == want_ids
            and ids.dtype.kind in "iu"
            and counts.tolist() == np.eye(2).tolist() * len(labels_names)
        )
        text = f"ids {ids.tolist()} as {ids.dtype}"
    except TypeError as error:
        good, text = False, f"TypeError: ... {str(error).rsplit('. ', 1)[-1]}"
    failures += not good
    print(f"{'ok  ' if good else 'FAIL'} {case}: {text}")


# The issue's example: a 20 x 30 px grid of 10 x 10 px squares.
sdata = hp.im.add_grid_labels(
    spots(), shape=(20, 30), size=10, grid_type="square", output_shapes_name="shapes", output_labels_name="grid"
)
report(f"the issue's example, 6 squares, {sdata['grid'].dtype} labels", sdata, "grid", want_ids=[1, 2])


# The same two squares as labels of every integer type, then appended to a table that has 64-bit ids.
def with_labels(**dtypes):
    sdata = spots()
    values = np.repeat([[1, 2]], 10, axis=1).repeat(10, axis=0)
    for name, dtype in dtypes.items():
        sdata[name] = Labels2DModel.parse(values.astype(dtype), dims=("y", "x"))
    return sdata


for dtype in ("uint8", "int8", "uint16", "int16", "uint32", "int32", "uint64", "int64"):
    report(f"{dtype} labels", with_labels(labels=dtype), "labels", want_ids=[1, 2])
for first, second in (("uint64", "uint8"), ("int64", "uint8"), ("int64", "int8"), ("uint8", "uint64")):
    report(
        f"{first} labels, then {second} appended",
        with_labels(first=first, second=second),
        "first",
        "second",
        want_ids=[1, 2, 1, 2],
    )

print(f"{failures} of 13 cases fail")
sys.exit(1 if failures else 0)
