"""All five joins on inputs the report did not mention. Prints results, judges nothing. Run through check_patch.py."""

import warnings
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
import spatialdata
from anndata import AnnData
from shapely.geometry import Point
from spatialdata import SpatialData, match_sdata_to_table
from spatialdata.models import Labels2DModel, PointsModel, ShapesModel, TableModel

warnings.simplefilter("ignore")
print(f"spatialdata from {Path(spatialdata.__file__).parents[1]}")


def shapes():
    return ShapesModel.parse(gpd.GeoDataFrame({"geometry": [Point(0, 0), Point(1, 1)], "radius": 1.0}, index=[0, 1]))


def show(sdata):
    elements = {k: v.index.compute().tolist() for k, v in sdata.points.items()}
    elements |= {k: v.index.tolist() for k, v in sdata.shapes.items()}
    elements |= {k: "labels" for k in sdata.labels}
    tables = {k: list(zip(v.obs["region"], v.obs["instance_id"].tolist(), strict=True)) for k, v in sdata.tables.items()}
    return f"elements {elements}, tables {tables}"


points = PointsModel.parse(pd.DataFrame({"x": [0.0, 1, 2], "y": [0.0, 1, 2]}))
labels = Labels2DModel.parse(np.array([[0, 1], [2, 3]]))
cases = {
    "two elements": ({"a": shapes(), "b": shapes()}, [("a", 0), ("a", 1), ("b", 1), ("b", 7)]),
    "all matched": ({"a": shapes()}, [("a", 0), ("a", 1)]),
    "none matched": ({"a": shapes()}, [("a", 8), ("a", 9)]),
    "points": ({"p": points}, [("p", 0), ("p", 9)]),
    "labels": ({"l": labels}, [("l", 1), ("l", 9)]),
    "labels and unmatched shapes": ({"l": labels, "a": shapes()}, [("l", 1), ("a", 9)]),
}
for name, (elements, rows) in cases.items():
    for how in ("left", "left_exclusive", "inner", "right", "right_exclusive"):
        obs = pd.DataFrame({"region": pd.Categorical([r for r, _ in rows]), "instance_id": [i for _, i in rows]})
        obs.index = obs.index.astype(str)
        table = TableModel.parse(
            AnnData(X=np.zeros((len(rows), 1)), obs=obs),
            region=sorted(elements),
            region_key="region",
            instance_key="instance_id",
        )
        sdata = SpatialData.init_from_elements({**elements, "t": table})
        try:
            got = show(match_sdata_to_table(sdata, table_name="t", how=how))
        except Exception as e:  # noqa: BLE001
            got = f"{type(e).__name__}: {e}"
        print(f"{name}, {how}: {got}")
