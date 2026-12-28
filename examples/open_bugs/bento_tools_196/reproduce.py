"""bento-tools issue 196: tl.span cuts the diameter of a shape down to a whole number.

Run with any Python that has bento-tools. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys
import warnings

warnings.filterwarnings("ignore")

import geopandas as gpd
import numpy as np
import pandas as pd
from anndata import AnnData
from shapely.geometry import MultiPolygon, box
from spatialdata import SpatialData
from spatialdata.models import ShapesModel, TableModel

import bento


def span(shape):
    obs = pd.DataFrame({"id": ["a"], "region": pd.Categorical(["cells"])}, index=["a"])
    table = TableModel.parse(
        AnnData(np.zeros((1, 1)), obs=obs), region="cells", region_key="region", instance_key="id"
    )
    shapes = ShapesModel.parse(gpd.GeoDataFrame(geometry=[shape], index=["a"]))
    sdata = SpatialData(shapes={"cells": shapes}, tables={"table": table})
    bento.tl.span(sdata, "cells")
    return sdata.shapes["cells"].loc["a", "cells_span"]


ok = True
for name, shape, want in (
    ("the report, 2 x 2 square", box(0, 0, 2, 2), 8**0.5),
    ("0.5 x 0.5 square", box(0, 0, 0.5, 0.5), 0.5**0.5),
    ("3 x 4 rectangle", box(0, 0, 3, 4), 5.0),
    ("two separate squares", MultiPolygon([box(0, 0, 2, 2), box(5, 5, 7, 7)]), np.nan),
):
    got = span(shape)
    good = bool(np.isclose(got, want, equal_nan=True))
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: span = {got:.6f}, expected {want:.6f}")

print("bento from", bento.__file__, file=sys.stderr)
sys.exit(0 if ok else 1)
