"""Random faces with one edge through a pole: is the split polygon the region the face covers?

The expected polygon is built here from the way the face was made, not with uxarray's rule: longitudes unwrapped, the
pole line added, and a bend where an edge crosses longitude 180 (at the great circle's latitude). Polygons are compared
on 2000 random points per face; more than 0.2% different counts as wrong (coordinates are float32 in uxarray).
Seeded, so the counts repeat. Exit 0 = every face right, exit 1 = not.
"""

import sys
import warnings
from collections import Counter

import numpy as np
import shapely

import uxarray as ux

warnings.simplefilter("ignore")
rng = np.random.default_rng(1967)


def bend(lon0, lat0, lon1, lat1, lon):
    """Latitude at which the great circle through two points crosses longitude lon."""
    a, b, m = np.deg2rad([lon0, lon1, lon])
    t0, t1 = np.tan(np.deg2rad([lat0, lat1]))
    return np.rad2deg(np.arctan((t0 * np.sin(b - m) + t1 * np.sin(m - a)) / np.sin(b - a)))


def make(clockwise):
    """A face with an edge from lon0 over the pole to lon0 + 180 and 1 to 3 more nodes on one side."""
    lon0, side, south = rng.uniform(-180, 180), rng.choice([-1, 1]), rng.random() < 0.5
    turn = np.sort(rng.uniform(15, 165, rng.integers(1, 4)))
    lon = np.array([lon0 + 180, *(lon0 + 180 + side * turn), lon0 + 180 + side * 180])
    lat = np.array([rng.uniform(87, 89), *np.full(len(turn), 86.8), rng.uniform(87, 89)])
    want = [(lon[0], 90)]
    for i in range(len(lon)):
        want.append((lon[i], lat[i]))
        if i + 1 < len(lon):
            cuts = [m for m in (-540, -180, 180, 540) if min(lon[i], lon[i + 1]) < m < max(lon[i], lon[i + 1])]
            want += [(m, bend(lon[i], lat[i], lon[i + 1], lat[i + 1], m)) for m in cuts]
    want = np.array([*want, (lon[-1], 90)])
    nodes = np.stack([(lon + 180) % 360 - 180, lat], axis=1)
    if south:
        want[:, 1] *= -1
        nodes[:, 1] *= -1
    if clockwise == ((side > 0) != south):
        nodes = nodes[::-1]
    return np.roll(nodes, rng.integers(len(nodes)), axis=0), shapely.Polygon(want)


def outcome(nodes, want, method):
    grid = ux.Grid.from_topology(
        node_lon=nodes[:, 0], node_lat=nodes[:, 1], face_node_connectivity=np.arange(len(nodes))[None]
    )
    try:
        if method == "to_geodataframe":
            got = grid.to_geodataframe(periodic_elements="split", engine="geopandas").geometry[0]
        else:
            paths = grid.to_polycollection(periodic_elements="split").get_paths()
            got = shapely.union_all([shapely.make_valid(shapely.Polygon(p.vertices)) for p in paths])
    except ValueError:
        return "raised"
    if not got.is_valid:
        return "invalid"
    lon, lat = rng.uniform(-180, 180, 2000), np.sign(nodes[0, 1]) * rng.uniform(86, 90, 2000)
    inside = np.any([shapely.contains_xy(want, lon + turn, lat) for turn in (-720, -360, 0, 360, 720)], axis=0)
    differ = np.mean(shapely.contains_xy(got, lon, lat) != inside)
    lowest = abs(got.bounds[1] if nodes[0, 1] > 0 else got.bounds[3])  # a stray part outside the sampled band
    return "right" if differ <= 0.002 and lowest > 86 else "wrong"


ok = True
for method, clockwise in (("to_geodataframe", False), ("to_geodataframe", True), ("to_polycollection", False)):
    n = Counter(outcome(*make(clockwise), method) for _ in range(500))
    ok &= n["right"] == 500
    print(f"{method}, {'clockwise' if clockwise else 'counterclockwise'}: "
          f"{n['right']} right, {n['wrong']} wrong, {n['raised']} raised, {n['invalid']} invalid")

print("uxarray from", ux.__file__)
sys.exit(0 if ok else 1)
