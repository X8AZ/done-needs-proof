"""Inputs the reviewer tried that the first report did not mention. Run it with and without patch.diff applied to the
bento-tools it imports; it prints what that bento-tools does and asserts nothing. Outputs of both: result.json, "review".
"""

import sys
import tempfile
import warnings

warnings.filterwarnings("ignore")

import geopandas as gpd
import numpy as np
import pandas as pd
from anndata import AnnData
from shapely import affinity
from shapely.geometry import MultiPolygon, Point, Polygon, box
from spatialdata import SpatialData, read_zarr
from spatialdata.models import ShapesModel, TableModel

import bento
from bento.tools._point_features import RipleyStats


def data(shapes):
    ids = [f"c{i}" for i in range(len(shapes))]
    obs = pd.DataFrame({"id": ids, "region": pd.Categorical(["cells"] * len(ids))}, index=ids)
    table = AnnData(np.zeros((len(ids), 1)), obs=obs)
    return SpatialData(
        shapes={"cells": ShapesModel.parse(gpd.GeoDataFrame(geometry=shapes, index=ids))},
        tables={"table": TableModel.parse(table, region="cells", region_key="region", instance_key="id")},
    )


def spans(*shapes):
    sdata = data(list(shapes))
    bento.tl.span(sdata, "cells")
    column = sdata.shapes["cells"]["cells_span"]
    return f"{column.tolist()} {column.dtype}"


def every_angle():
    sdata = data([affinity.rotate(box(0, 0, 3, 4), angle, origin=(0, 0)) for angle in range(90)])
    bento.tl.span(sdata, "cells")
    low = (sdata.shapes["cells"]["cells_span"] < 4.5).sum()
    return f"{low} of 90 give 4, the others 5"


def recompute():
    sdata = data([box(0, 0, 2, 2)])
    sdata.shapes["cells"]["cells_span"] = 2
    bento.tl.span(sdata, "cells")
    kept = sdata.shapes["cells"]["cells_span"].tolist()
    bento.tl.span(sdata, "cells", recompute=True)
    return f"kept {kept}, recomputed {sdata.shapes['cells']['cells_span'].tolist()}"


def round_trip():
    sdata = data([box(0, 0, 2, 2), box(0, 0, 3, 4)])
    bento.tl.analyze_shapes(sdata, "cells", ["span", "area"], progress=False)
    with tempfile.TemporaryDirectory() as tmp:
        sdata.write(f"{tmp}/x.zarr")
        return read_zarr(f"{tmp}/x.zarr").shapes["cells"]["cells_span"].tolist()


def ripley(side):
    """RipleyStats, the one caller in the package, for a square cell with the span tl.span gives it."""
    cell = box(0, 0, side, side)
    sdata = data([cell])
    bento.tl.span(sdata, "cells")
    xy = np.random.default_rng(0).uniform(0, side, (40, 2))
    df = pd.DataFrame({"geometry": gpd.points_from_xy(*xy.T)})
    span = sdata.shapes["cells"]["cells_span"].iloc[0]
    values = dict(cells_span=span, cells_minx=0.0, cells_miny=0.0, cells_maxx=side, cells_maxy=side, cells_area=cell.area)
    out = RipleyStats("cells").extract(gpd.GeoDataFrame(df.assign(cells=cell, **values)))
    return f"span {span:.4f}, " + ", ".join(f"{k} {v:.4f}" for k, v in out.items())


tilted = affinity.rotate(box(0, 0, 3, 4), 30, origin=(0, 0))
cases = [
    ("3 x 4 rectangle turned 30 degrees", lambda: spans(tilted)),
    ("3 x 4 rectangle turned by 0, 1, ... 89 degrees", every_angle),
    ("circle of radius 10.3", lambda: spans(Point(0, 0).buffer(10.3))),
    ("square with a hole", lambda: spans(Polygon([(0, 0), (5, 0), (5, 5), (0, 5)], [[(1, 1), (2, 1), (2, 2)]]))),
    ("L shape", lambda: spans(Polygon([(0, 0), (4.5, 0), (4.5, 1), (1, 1), (1, 4.5), (0, 4.5)]))),
    ("2 x 2 square at coordinates of ten million", lambda: spans(box(1e7, 1e7, 1e7 + 2, 1e7 + 2))),
    ("square with a z coordinate", lambda: spans(Polygon([(0, 0, 9), (2, 0, 9), (2, 2, 0), (0, 2, 0)]))),
    ("polygon and multipolygon in one table", lambda: spans(box(0, 0, 2, 2), MultiPolygon([box(0, 0, 1, 1)]))),
    ("empty polygon next to a square", lambda: spans(box(0, 0, 2, 2), Polygon())),
    ("2000 x 1500 rectangle, exact 2500", lambda: spans(box(0, 0, 2000, 1500))),
    ("old whole-number column, then recompute", recompute),
    ("analyze_shapes, written to zarr and read back", round_trip),
    ("RipleyStats, square cell of side 0.5", lambda: ripley(0.5)),
    ("RipleyStats, square cell of side 2", lambda: ripley(2.0)),
    ("RipleyStats, square cell of side 20", lambda: ripley(20.0)),
    ("RipleyStats, square cell of side 400", lambda: ripley(400.0)),
]
for name, run in cases:
    try:
        got = run()
    except Exception as error:
        got = f"{type(error).__name__}: {str(error).splitlines()[0]}"
    print(f"{name}: {got}")

x = np.random.default_rng(1).uniform(0, 5000, 1_000_000)
same = (np.floor(x / 4 * 2) == np.floor(np.floor(x) / 4 * 2)).all()
print("a million random spans, RipleyStats uses as many radii with the span cut as with it exact:", bool(same))
print("bento from", bento.__file__, file=sys.stderr)
