"""harpy #302, second agent's inputs, none of them in reproduce.py. Exit 1 if a judged case is wrong, else 0.

"ok"/"FAIL" cases are judged: a table from 8-bit labels must have the ids, counts and centres of the table made from the
same labels in 32 or 64 bits, or the rows named in the case. "note" cases are only recorded: they concern behaviour the
patch does not decide. Run both ways with: python check_patch.py review_inputs.py
"""

import logging
import sys
import tempfile
import warnings
from pathlib import Path

warnings.filterwarnings("ignore")

import anndata as ad
import harpy as hp
import numpy as np
import pandas as pd
import spatialdata as sd
from loguru import logger
from scipy import sparse
from spatialdata import SpatialData, read_zarr
from spatialdata.models import Image2DModel, Labels2DModel, PointsModel, TableModel
from spatialdata.transformations import Scale

logger.remove()
logging.disable(logging.WARNING)
print(f"harpy from {Path(hp.__file__).parent.parent}")
ID = "cell_ID"
rng = np.random.default_rng(0)
XY = rng.uniform(0, 64, (4000, 2))
COUNTS = rng.poisson(1, (4000, 5)).astype(np.float32)
GRID = np.kron(np.arange(256).reshape(16, 16), np.ones((4, 4), int))  # background 0, ids 1 to 255


def make(xy=XY, counts=COUNTS, **labels):
    adata = ad.AnnData(
        X=sparse.csr_matrix(counts),
        obs=pd.DataFrame(index=[f"spot{i}" for i in range(len(xy))]),
        var=pd.DataFrame(index=[f"g{i}" for i in range(counts.shape[1])]),
    )
    adata.obsm["spatial"] = xy
    sdata = SpatialData(tables={"spots": TableModel.parse(adata)})
    for name, values in labels.items():
        sdata[name] = parse(values)
    return sdata


def parse(values, **kwargs):
    return Labels2DModel.parse(values.copy(), dims=("y", "x"), **kwargs)


def on_disk(sdata, tmp):
    sdata.write(f"{tmp}/a.zarr")
    return read_zarr(f"{tmp}/a.zarr")


def bin_into(sdata, labels, table="binned", **kwargs):
    return hp.tb.bin_counts(sdata, table_name="spots", labels_name=labels, output_table_name=table, **kwargs)


def dense(table):
    x = table.X
    x = x.to_memory() if hasattr(x, "to_memory") else x.compute() if hasattr(x, "compute") else x
    return sparse.csr_matrix(x).toarray()


def same_as_wide(sdata):
    """Bin into "narrow" (8-bit) and "wide" labels of the same shape and compare the two tables."""
    narrow = bin_into(sdata, "narrow", "narrow_table")["narrow_table"]
    wide = bin_into(sdata, "wide", "wide_table")["wide_table"]
    assert narrow.obs[ID].tolist() == wide.obs[ID].tolist(), "ids differ"
    assert np.array_equal(dense(narrow), dense(wide)), "counts differ"
    assert np.allclose(narrow.obsm["spatial"], wide.obsm["spatial"]), "centres differ"
    return f"{len(narrow)} ids up to {narrow.obs[ID].max()} as {narrow.obs[ID].dtype}, equal to the wide table"


def uint8_full():
    return same_as_wide(make(narrow=GRID.astype("uint8"), wide=GRID.astype("uint32")))


def int8_full():
    values = np.where(GRID > 127, 0, GRID)
    return same_as_wide(make(narrow=values.astype("int8"), wide=values.astype("int64")))


def scaled():
    sdata = make(xy=XY * 3)
    scale = {"global": Scale([3, 3], ("x", "y"))}
    sdata["narrow"] = parse(GRID.astype("uint8"), transformations=scale)
    sdata["wide"] = parse(GRID.astype("uint32"), transformations=scale)
    return same_as_wide(sdata)


def multiscale():
    sdata = make(wide=GRID.astype("uint32"))
    sdata["narrow"] = parse(GRID.astype("uint8"), scale_factors=[2])
    return same_as_wide(sdata)


def empty_bin():
    counts = COUNTS.copy()
    counts[GRID[XY[:, 1].astype(int), XY[:, 0].astype(int)] == 7] = 0
    text = same_as_wide(make(counts=counts, narrow=GRID.astype("uint8"), wide=GRID.astype("uint32")))
    assert text.startswith("254 ids")
    return text


def custom_keys():
    sdata = make(narrow=GRID.astype("uint8"))
    table = bin_into(sdata, "narrow", instance_key="iid", region_key="reg", cell_index_name="cc", chunks=16)["binned"]
    assert table.obs["iid"].tolist() == list(range(1, 256))
    return f"255 ids as {table.obs['iid'].dtype}"


def hexagons():
    sdata = hp.im.add_grid_labels(
        make(), shape=(64, 64), size=6, grid_type="hexagon", output_shapes_name="shapes", output_labels_name="narrow"
    )
    sdata["wide"] = parse(sdata["narrow"].data.compute().astype("uint32"))
    assert sdata["narrow"].dtype == "uint8"
    return same_as_wide(sdata)


def disk_append():
    with tempfile.TemporaryDirectory() as tmp:
        sdata = on_disk(make(narrow=GRID.astype("uint8"), flipped=GRID[::-1].astype("uint8")), tmp)
        bin_into(bin_into(sdata, "narrow"), "flipped", overwrite=True)
        table = read_zarr(f"{tmp}/a.zarr")["binned"]
        assert table.obs[ID].tolist() == list(range(1, 256)) * 2
        return f"510 ids as {table.obs[ID].dtype}"


def replace():
    sdata = bin_into(make(narrow=GRID.astype("uint8")), "narrow")
    table = bin_into(sdata, "narrow", append=False, overwrite=True)["binned"]
    assert len(table) == 255
    return f"255 ids as {table.obs[ID].dtype}"


def append(*dtypes):
    def case():
        sdata = make()
        for i, dtype in enumerate(dtypes):
            sdata[f"labels{i}"] = parse((GRID % 100).astype(dtype))
            sdata = bin_into(sdata, f"labels{i}")
        ids = sdata["binned"].obs[ID]
        assert ids.tolist() == list(range(1, 100)) * len(dtypes)
        return f"ids as {ids.dtype}"

    return case


def spatialdata_reads_it():
    sdata = bin_into(make(narrow=np.where(GRID < 50, GRID, 0).astype("uint8")), "narrow")
    assert len(sd.match_table_to_element(sdata, "narrow", "binned")) == 49
    assert len(sd.get_values("g0", sdata=sdata, element_name="narrow", table_name="binned")) == 49
    del sdata.tables["spots"]
    crop = sd.bounding_box_query(
        sdata, axes=("x", "y"), min_coordinate=[0, 0], max_coordinate=[10, 10], target_coordinate_system="global"
    )
    assert sorted(crop["binned"].obs[ID]) == [1, 2, 16, 17, 18, 32, 33, 34]
    return "match, get_values and bounding_box_query find the rows"


def feature_matrix():
    with tempfile.TemporaryDirectory() as tmp:
        sdata = make(narrow=GRID.astype("uint8"))
        sdata["image"] = Image2DModel.parse(rng.random((2, 64, 64)), dims=("c", "y", "x"))
        sdata = bin_into(on_disk(sdata, tmp), "narrow")
        sdata = hp.tb.add_feature_matrix(
            sdata,
            labels_name="narrow",
            image_name="image",
            table_name="binned",
            features=["mean", "area"],
            feature_key="features",
        )
        values = np.asarray(sdata["binned"].obsm["features"])
        assert values.shape == (255, 3) and np.isfinite(values).all()
        return "every row gets its features"


def concat(second):
    def case():
        sdata = make(narrow=GRID.astype("uint8"), other=GRID.astype(second))
        sdata = bin_into(bin_into(sdata, "narrow", "a"), "other", "b")
        table = hp.tb.concat([sdata["a"], sdata["b"]])
        return f"{len(table)} ids as {table.obs[ID].dtype}"

    return case


def after_aggregate_points(dtype, reread):
    def case():
        with tempfile.TemporaryDirectory() as tmp:
            sdata = make(narrow=GRID.astype(dtype), flipped=GRID[::-1].astype("uint8"))
            points = pd.DataFrame(
                {"x": XY[:, 0], "y": XY[:, 1], "gene": pd.Categorical([f"g{i % 5}" for i in range(4000)])}
            )
            sdata["points"] = PointsModel.parse(points, coordinates={"x": "x", "y": "y"}, feature_key="gene")
            sdata = on_disk(sdata, tmp)
            sdata = hp.tb.aggregate_points(
                sdata, labels_name="flipped", points_name="points", output_table_name="binned"
            )
            if reread:
                sdata = read_zarr(f"{tmp}/a.zarr")
            ids = bin_into(sdata, "narrow", overwrite=True)["binned"].obs[ID]
            assert ids.tolist() == list(range(1, 256)) * 2
            return f"510 ids as {ids.dtype}"

    return case


JUDGED = {
    "uint8 labels, ids 1 to 255": uint8_full,
    "int8 labels, ids 1 to 127": int8_full,
    "uint8 labels scaled by 3 in the coordinate system": scaled,
    "uint8 labels with two scales": multiscale,
    "uint8 labels, one square whose spots have no counts": empty_bin,
    "uint8 labels, other key names, chunks=16": custom_keys,
    "33 hexagons from add_grid_labels": hexagons,
    "store on disk, two uint8 elements in one table, read back": disk_append,
    "uint8 labels twice, append=False, overwrite=True": replace,
    "uint8 then uint8": append("uint8", "uint8"),
    "uint8 then int8": append("uint8", "int8"),
    "uint8 then int64": append("uint8", "int64"),
    "uint16 then uint8": append("uint16", "uint8"),
    "int16 then uint8": append("int16", "uint8"),
    "spatialdata uses the uint8 labels' table": spatialdata_reads_it,
    "add_feature_matrix on the uint8 labels' table": feature_matrix,
    "hp.tb.concat of two uint8 labels' tables": concat("uint8"),
    "aggregate_points table read back, then uint8": after_aggregate_points("uint8", True),
}
RECORDED = {
    "aggregate_points table read back, then int64": after_aggregate_points("int64", True),
    "aggregate_points table as returned, then uint8": after_aggregate_points("uint8", False),
    "aggregate_points table as returned, then uint16": after_aggregate_points("uint16", False),
    "int8 then uint64": append("int8", "uint64"),
    "uint64 then int8": append("uint64", "int8"),
    "hp.tb.concat of a uint8 and a uint32 labels' table": concat("uint32"),
}

failures = 0
for case, function in {**JUDGED, **RECORDED}.items():
    try:
        good, text = True, function()
    except Exception as error:
        text = " ".join(str(error).split())
        good, text = False, f"{type(error).__name__}: " + (text if len(text) < 130 else f"{text[:60]} ... {text[-60:]}")
    failures += case in JUDGED and not good
    print(f"{('ok  ' if good else 'FAIL') if case in JUDGED else 'note'} {case}: {text}")
print(f"{failures} of {len(JUDGED)} judged cases fail; {len(RECORDED)} more recorded")
sys.exit(1 if failures else 0)
