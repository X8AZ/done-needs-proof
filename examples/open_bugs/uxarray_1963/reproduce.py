"""uxarray issue 1963: a face with an edge or node on or near lon=0 is said to contain a pole, or not, wrongly.

Run with any Python that has uxarray. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import numpy as np

import uxarray as ux
from uxarray.grid.bounds import _populate_face_bounds
from uxarray.grid.geometry import _pole_point_inside_polygon_cartesian

ok = True


def check(name, got, want):
    global ok
    ok &= got == want
    print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got}, expected {want}")


faces = {
    "the report": ([[1e-8, 50], [-1e-8, 40], [5, 45]], (False, False)),
    "the report, southern hemisphere": ([[1e-8, -50], [-1e-8, -40], [5, -45]], (False, False)),
    "triangle around the north pole, node at lon 0": ([[0, 80], [120, 80], [240, 80]], (True, False)),
    "the same triangle turned by 1 degree": ([[1, 80], [121, 80], [241, 80]], (True, False)),
    "triangle around the south pole, crossing the equator": ([[10, 5], [130, -20], [250, -20]], (False, True)),
}
for name, (corners, want) in faces.items():
    grid = ux.open_grid([corners], latlon=True)
    nodes = grid.face_node_connectivity.values[0]
    xyz = np.stack([grid.node_x.values, grid.node_y.values, grid.node_z.values], axis=1)[nodes]
    edges = np.stack([xyz, np.roll(xyz, -1, axis=0)], axis=1)
    got = tuple(bool(_pole_point_inside_polygon_cartesian(pole, edges)) for pole in ("North", "South"))
    check(f"{name}, contains (north, south) pole", got, want)

grid = ux.open_grid([faces["the report"][0]], latlon=True)
lat = np.rad2deg(grid.bounds.values[0, 0]).round(6).tolist()
check("the report, latitude bounds from grid.bounds", lat, [40.0, 50.0])
lat = np.rad2deg(_populate_face_bounds(grid, is_latlonface=True, return_array=True).values[0, 0]).round(6).tolist()
check("the report, latitude bounds with is_latlonface=True", lat, [40.0, 50.0])

print("uxarray from", ux.__file__)
sys.exit(0 if ok else 1)
