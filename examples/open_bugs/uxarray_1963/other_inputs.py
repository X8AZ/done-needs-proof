"""Compare pole_point_inside_polygon with exact arithmetic on 8000 random faces, both poles each.

Three kinds of face lie in one hemisphere. Projected from the sphere's centre onto the plane touching the pole, great
circles are straight lines and the pole is the origin, so the answer is a plane point-in-polygon test. The fourth kind,
triangles crossing the equator, is decided by which side of each edge the pole is on. Both use exact fractions on the
node coordinates that uxarray is given.

With the path of an ICON R02B04 grid file as argument (test/meshfiles/icon/R02B04/ in the project), it also counts the
faces said to contain a pole. A pole of that grid is a node shared by 5 faces, so 5 and 5 is right.

Exit 0 = nothing wrong, exit 1 = something wrong.
"""

import collections
import sys
from fractions import Fraction

import numpy as np

import uxarray as ux
from uxarray.grid.geometry import pole_point_inside_polygon


def exact_one_hemisphere(xyz, pole):
    if xyz[0][2] * pole < 0:
        return False
    pts = [(Fraction(x) / abs(Fraction(z)), Fraction(y) / abs(Fraction(z))) for x, y, z in xyz]
    inside = False
    for (x1, y1), (x2, y2) in zip(pts, pts[1:] + pts[:1]):
        cross = x1 * y2 - x2 * y1
        assert cross != 0 or x1 * x2 + y1 * y2 > 0, "the pole is exactly on an edge"
        if (y1 > 0) != (y2 > 0) and (cross > 0) == (y2 > y1):
            inside = not inside
    return inside


def exact_triangle(xyz, pole):
    a, b, c = ([Fraction(v) for v in p] for p in xyz)

    def side(p, q, r):
        return (
            (p[1] * q[2] - p[2] * q[1]) * r[0]
            + (p[2] * q[0] - p[0] * q[2]) * r[1]
            + (p[0] * q[1] - p[1] * q[0]) * r[2]
        )

    turn, r = side(a, b, c), (0, 0, pole)
    return all(side(p, q, r) * turn > 0 for p, q in ((a, b), (b, c), (c, a)))


rng = np.random.default_rng(1963)
wrong = 0
for kind in (
    "random longitudes",
    "one node at lon 0",
    "one edge within 1e-8 degrees of lon 0",
    "triangles crossing the equator",
):
    seen = collections.Counter()
    exact = exact_one_hemisphere
    for _ in range(2000):
        n = int(rng.integers(3, 6))
        lon = np.sort(rng.uniform(0, 360, n))
        lat = rng.uniform(5, 85, n)
        if kind.startswith("one node"):
            lon[0] = 0.0
        elif kind.startswith("one edge"):  # the face lies east of an edge that runs along lon 0
            lon = np.r_[rng.uniform(-1e-8, 1e-8, 2), np.sort(rng.uniform(1, 60, n - 2))]
            lat = np.r_[80.0, 10.0, np.sort(rng.uniform(15, 75, n - 2))]
        elif kind.startswith("triangles"):
            n, exact = 3, exact_triangle
            lon, lat = rng.uniform(0, 360, 3), np.r_[rng.uniform(-85, -5), rng.uniform(5, 85), rng.uniform(-85, 85)]
        lon, lat = np.deg2rad(lon), np.deg2rad(rng.choice([-1, 1]) * lat)
        xyz = np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=1)
        for pole in (1, -1):
            want = exact(xyz.tolist(), pole)
            got = bool(pole_point_inside_polygon(pole, np.arange(n), *xyz.T.copy()))
            seen["inside"] += want
            seen["false yes"] += got and not want
            seen["false no"] += want and not got
    wrong += seen["false yes"] + seen["false no"]
    print(
        f"{kind}: 4000 answers, {seen['inside']} poles inside, "
        f"{seen['false yes']} wrongly inside, {seen['false no']} wrongly outside"
    )

if len(sys.argv) > 1:
    grid = ux.open_grid(sys.argv[1])
    grid.normalize_cartesian_coordinates()
    faces = list(zip(grid.face_node_connectivity.values, grid.n_nodes_per_face.values))
    xyz = grid.node_x.values, grid.node_y.values, grid.node_z.values
    counts = [sum(pole_point_inside_polygon(pole, f[:n], *xyz) for f, n in faces) for pole in (1, -1)]
    reach = int((np.rad2deg(grid.bounds.values[:, 0, 1]) > 90 - 1e-6).sum())
    wrong += counts != [5, 5]
    print(f"ICON grid: {len(faces)} faces, north pole in {counts[0]}, south pole in {counts[1]}, bounds reach 90 in {reach}")

print("uxarray from", ux.__file__)
sys.exit(1 if wrong else 0)
