"""The reviewer's extra inputs for the exclusive joins. Exit 1 if a graded one is wrong; "note" lines are not graded.

Run through check_patch.py, which runs it on spatialdata before and after the patch.
"""

import sys
import tempfile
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
from spatialdata.models import Labels2DModel, Labels3DModel, PointsModel, ShapesModel, TableModel
from spatialdata.transformations import Scale, get_transformation, set_transformation

warnings.simplefilter("ignore")
print(f"spatialdata from {Path(spatialdata.__file__).parents[1]}")


def shapes(index=(0, 1)):
    points = [Point(i, i) for i in range(len(index))]
    return ShapesModel.parse(gpd.GeoDataFrame({"geometry": points, "radius": 1.0}, index=list(index)))


def make(elements, rows, **obs_columns):
    ids = {"region": pd.Categorical([r for r, _ in rows]), "instance_id": [i for _, i in rows]}
    obs = pd.DataFrame(ids | obs_columns)
    obs.index = [f"c{i}" for i in range(len(obs))]
    x = np.arange(len(rows), dtype=float).reshape(-1, 1)
    table = TableModel.parse(
        AnnData(X=x, obs=obs), region=sorted(set(obs["region"])), region_key="region", instance_key="instance_id"
    )
    return SpatialData.init_from_elements({**elements, "t": table})


def show(sdata):
    out = {k: v.index.compute().tolist() for k, v in sdata.points.items()}
    out |= {k: v.index.tolist() for k, v in sdata.shapes.items()}
    out |= dict.fromkeys(sdata.labels, "labels")
    out |= {k: list(zip(v.obs["region"], v.obs["instance_id"].tolist(), strict=True)) for k, v in sdata.tables.items()}
    return out


LEFT, RIGHT = "left_exclusive", "right_exclusive"
bad = 0


def check(name, func, want):
    global bad
    try:
        got = func()
    except Exception as e:  # noqa: BLE001
        got = f"{type(e).__name__}: {e}"
    bad += got != want
    print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got}" + ("" if got == want else f" (expected {want})"))


def note(name, func):
    try:
        got = func()
    except Exception as e:  # noqa: BLE001
        got = f"{type(e).__name__}: {e}"
    print(f"note {name}: {got}")


s = make({"a": shapes(("x", "y"))}, [("a", "x"), ("a", "z")])
check("string ids, left", lambda: show(match_sdata_to_table(s, "t", how=LEFT)), {"a": ["y"]})
check("string ids, right", lambda: show(match_sdata_to_table(s, "t", how=RIGHT)), {"t": [("a", "z")]})

s = make({"a": shapes(), "b": shapes()}, [("b", 9), ("a", 8), ("b", 0), ("a", 0), ("b", 7)])

check(
    "interleaved regions, row order",
    lambda: show(match_sdata_to_table(s, "t", how=RIGHT)),
    {"t": [("b", 9), ("a", 8), ("b", 7)]},
)
check(
    "interleaved regions, X follows obs",
    lambda: match_sdata_to_table(s, "t", how=RIGHT)["t"].X.ravel().tolist(),
    [0, 1, 4],
)


s = make({"a": shapes()}, [("a", 0), ("a", 5), ("gone", 3)])
for how in ("left", LEFT, "inner", "right", RIGHT):
    note(
        f"table names an element that is not there, {how}", lambda how=how: show(match_sdata_to_table(s, "t", how=how))
    )

volume = Labels3DModel.parse(np.arange(8).reshape(2, 2, 2))
s = make({"l": volume}, [("l", 1), ("l", 99)])
check("3D labels, right", lambda: show(match_sdata_to_table(s, "t", how=RIGHT)), {"t": [("l", 99)]})
pyramid = Labels2DModel.parse(np.arange(64).reshape(8, 8), scale_factors=[2])
s = make({"l": pyramid}, [("l", 1), ("l", 99)])
check("multiscale labels, right", lambda: show(match_sdata_to_table(s, "t", how=RIGHT)), {"t": [("l", 99)]})

s = make({"a": shapes(), "b": shapes()}, [("a", 0), ("a", 5), ("b", 0), ("b", 6)], group=["u", "u", "u", "v"])
q = an.col("group") == "u"
check("query drops a row, left", lambda: show(s.filter_by_table_query("t", obs_expr=q, how=LEFT)), {"a": [1], "b": [1]})
check("query drops a row, right", lambda: show(s.filter_by_table_query("t", obs_expr=q, how=RIGHT)), {"t": [("a", 5)]})
in_b = an.col("region") == "b"
for how in ("right", RIGHT):
    note(
        f"element_names=['b'], {how}",
        lambda how=how: show(filter_by_table_query(s, "t", element_names=["b"], obs_expr=in_b, how=how)),
    )
check(
    "element_names=['b'], filter_tables=False, right",
    lambda: show(filter_by_table_query(s, "t", False, ["b"], obs_expr=in_b, how=RIGHT)),
    {"t": [("b", 6)]},
)
check(
    "table argument under a new name",
    lambda: show(match_sdata_to_table(s, "new", table=s["t"][s["t"].obs["region"] == "b"].copy(), how=RIGHT)),
    {"new": [("b", 6)]},
)
v = an.col("group") == "v"
check(
    "query leaves no row for a, left", lambda: show(s.filter_by_table_query("t", obs_expr=v, how=LEFT)), {"b": [0, 1]}
)
none = an.col("instance_id") > 100
for how in ("left", LEFT, "inner", "right", RIGHT):
    note(f"query matches no row, {how}", lambda how=how: show(s.filter_by_table_query("t", obs_expr=none, how=how)))


def untouched():
    before = show(s), str(s["t"].uns)
    match_sdata_to_table(s, "t", how=RIGHT)
    match_sdata_to_table(s, "t", how=LEFT)
    return (show(s), str(s["t"].uns)) == before


check("the input object is not changed", untouched, True)


def round_trip(how, rows=(("p", 0), ("p", 9), ("a", 0), ("a", 1))):
    points = PointsModel.parse(pd.DataFrame({"x": [0.0, 1, 2], "y": [0.0, 1, 2]}))
    p = make({"p": points, "a": shapes()}, rows)
    set_transformation(p["p"], Scale([2.0, 2.0], axes=("x", "y")), "cs")
    out = match_sdata_to_table(p, "t", how=how)
    with tempfile.TemporaryDirectory() as tmp:
        out.write(Path(tmp, "out.zarr"))
        back = SpatialData.read(Path(tmp, "out.zarr"))
        scale = get_transformation(back["p"], "cs").scale.tolist() if "p" in back else None
        return show(back), scale


check("points with a scale, saved and read, left", lambda: round_trip(LEFT), ({"p": [1, 2]}, [2.0, 2.0]))
check("points with a scale, saved and read, right", lambda: round_trip(RIGHT), ({"t": [("p", 9)]}, None))
check(
    "no row matches, saved and read, plain left join",
    lambda: round_trip("left", [("p", 9)]),
    ({"p": [0, 1, 2], "t": []}, [2.0, 2.0]),
)
print(f"{bad} wrong")
sys.exit(bool(bad))
