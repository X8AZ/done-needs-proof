"""spatialdata #1227: the exclusive joins of match_sdata_to_table and filter_by_table_query.

The two shapes and the two table rows are the report's: instance 0 is in both, shape 1 has no table row, table row 5 has
no shape. The second case adds an element whose instances all match. Exit 1 if any join is wrong or raises.
"""

import sys
import warnings
from pathlib import Path

import annsel as an
import geopandas as gpd
import numpy as np
import pandas as pd
import spatialdata
from anndata import AnnData
from shapely.geometry import Point
from spatialdata import SpatialData, filter_by_table_query, match_sdata_to_table
from spatialdata.models import ShapesModel, TableModel

warnings.simplefilter("ignore")


def make(rows, elements):
    obs = pd.DataFrame({"region": pd.Categorical([r for r, _ in rows]), "instance_id": [i for _, i in rows]})
    obs.index = obs.index.astype(str)
    table = TableModel.parse(
        AnnData(X=np.zeros((len(rows), 1)), obs=obs),
        region=elements,
        region_key="region",
        instance_key="instance_id",
    )
    frame = gpd.GeoDataFrame({"geometry": [Point(0, 0), Point(1, 1)], "radius": [1.0, 1.0]}, index=[0, 1])
    return SpatialData(shapes={e: ShapesModel.parse(frame.copy()) for e in elements}, tables={"t": table})


def show(sdata):
    shapes = {k: v.index.tolist() for k, v in sdata.shapes.items()}
    tables = {k: v.obs["instance_id"].tolist() for k, v in sdata.tables.items()}
    return f"shapes {shapes}, tables {tables}"


print(f"spatialdata from {Path(spatialdata.__file__).parents[1]}")
one = make([("shp", 0), ("shp", 5)], ["shp"])
two = make([("full", 0), ("full", 1), ("shp", 0), ("shp", 5)], ["full", "shp"])
bad = False
for case, sdata in (("report", one), ("two elements", two)):
    for how, want in (
        ("left_exclusive", "shapes {'shp': [1]}, tables {}"),
        ("right_exclusive", "shapes {}, tables {'t': [5]}"),
    ):
        for func in (match_sdata_to_table, filter_by_table_query):
            extra = {"obs_expr": an.col("instance_id") >= 0} if func is filter_by_table_query else {}
            try:
                got = show(func(sdata, table_name="t", how=how, **extra))
            except Exception as e:  # noqa: BLE001
                got = f"{type(e).__name__}: {e}"
            bad |= got != want
            print(f"{'ok  ' if got == want else 'FAIL'} {case}, {how}, {func.__name__}: {got}")
sys.exit(bad)
