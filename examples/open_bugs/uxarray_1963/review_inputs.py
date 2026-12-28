"""Second reviewer's extra inputs for pole_point_inside_polygon. python review_inputs.py [folder of test/meshfiles]

Exit 0 = no wrong answer in items 1 to 3 and 5 to 8, exit 1 = some. The other items are printed, not graded: item 4
breaks the requirement that nodes are unit vectors, 9 and 10 have no single right answer, 11 and 12 look at bounds.
Output of both versions: review_inputs.txt.

The oracle for items 1 to 4 is not the one in other_inputs.py: the faces are star-shaped around a known centre, so a
pole is inside exactly when it is inside one of the triangles (centre, node, next node), decided with exact fractions.
"""

import sys
import warnings
from fractions import Fraction
from pathlib import Path

import numpy as np

import uxarray as ux
from uxarray.grid.bounds import _populate_face_bounds
from uxarray.grid.geometry import pole_point_inside_polygon

warnings.filterwarnings("ignore", message="Duplicate dimension names")
rng = np.random.default_rng(20261228)
wrong_total = 0


def xyz_of(lon, lat):
    lon, lat = np.deg2rad(lon), np.deg2rad(lat)
    return np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=1)


def ask(xyz, pole):
    return bool(pole_point_inside_polygon(pole, np.arange(len(xyz)), *np.ascontiguousarray(xyz.T)))


def side(p, q, z):
    return (p[0] * q[1] - p[1] * q[0]) * z


def exact_star(centre, xyz, pole):
    """Exact test; None if the pole is on a boundary between two triangles of the fan."""
    c = [Fraction(float(v)) for v in centre]
    pts = [[Fraction(float(v)) for v in p] for p in xyz]
    for a, b in zip(pts, pts[1:] + pts[:1]):
        s = [side(p, q, pole) for p, q in ((c, a), (a, b), (b, c))]
        if min(s) > 0:  # nodes run anticlockwise around the centre
            return True
        if min(s) == 0:
            return None
    return False


def star(centre_lonlat, n, rmin, rmax):
    """n nodes, anticlockwise, at random angular distances (degrees) from the centre."""
    c = xyz_of(*[np.array([v]) for v in centre_lonlat])[0]
    east = np.cross([0, 0, 1.0], c)
    east /= np.linalg.norm(east)
    north = np.cross(c, east)
    t = np.sort((np.arange(n) + rng.uniform(0, 0.9, n)) * 2 * np.pi / n)
    r = np.deg2rad(rng.uniform(rmin, rmax, n))
    xyz = np.cos(r)[:, None] * c + np.sin(r)[:, None] * (np.cos(t)[:, None] * east + np.sin(t)[:, None] * north)
    return c, xyz / np.linalg.norm(xyz, axis=1)[:, None]


def tally(name, cases, graded=True):
    global wrong_total
    n = inside = yes = no = 0
    for got, want in cases:
        if want is None:
            continue
        n, inside, yes, no = n + 1, inside + want, yes + (got and not want), no + (want and not got)
    if graded:
        wrong_total += yes + no
    print(f"{name}: {n} answers, {inside} inside, {yes} wrongly inside, {no} wrongly outside", flush=True)


def stars(rmin, rmax, lat_range, change=lambda x: x, count=1500):
    for _ in range(count):
        centre = rng.uniform(0, 360), rng.uniform(*lat_range)
        c, xyz = star(centre, int(rng.integers(4, 11)), rmin, rmax)
        for pole in (1, -1):
            yield ask(change(xyz), pole), exact_star(c, xyz, pole)


tally("1 concave faces, 4 to 10 nodes, crossing the equator", stars(20, 80, (-60, 60)))
tally("2 small faces (0.1 to 2 degrees) around or beside a pole", stars(0.1, 2, (88, 89.99)))
tally("3 the same faces as 1 in kind, clockwise", stars(20, 80, (-60, 60), lambda x: x[::-1]))
tally("4 the same, coordinates in km, not unit vectors", stars(20, 80, (-60, 60), lambda x: x * 6371.0), graded=False)


def meridian_faces():
    for _ in range(1000):  # quads around a pole with nodes exactly at 0, 90, 180, 270
        s = rng.choice([-1, 1])
        lat = s * rng.uniform(1, 89.9, 4)
        for pole in (1, -1):
            yield ask(np.roll(xyz_of(np.array([0.0, 90, 180, 270]), lat), rng.integers(4), axis=0), pole), pole == s
    for _ in range(1000):  # edge exactly on lon 0, face to the east or west of it, any hemisphere
        lat = np.r_[np.sort(rng.uniform(-89, 89, 2)), rng.uniform(-80, 80)]
        for pole in (1, -1):
            yield ask(xyz_of(np.array([0.0, 0.0, rng.choice([-1, 1]) * rng.uniform(1, 170)]), lat), pole), False


tally("5 nodes at 0, 90, 180, 270; edges exactly along lon 0", meridian_faces())


def on_boundary():
    for _ in range(1000):
        s, a = rng.choice([-1, 1]), rng.uniform(0, 360)
        node = np.r_[[[0.0, 0.0, s]], xyz_of(np.array([a, a + 60]), s * rng.uniform(10, 80, 2))]
        edge = xyz_of(np.array([a, a + 180, a + 90]), s * rng.uniform(10, 80, 3))
        for xyz in (node, edge):
            for pole in (1, -1):
                yield ask(xyz, pole), pole == s


tally("6 a node on the pole, an edge over the pole (counts as inside)", on_boundary())


def repeated():
    for _ in range(1000):
        c, xyz = star((rng.uniform(0, 360), rng.uniform(-80, 80)), 5, 20, 70)
        for pole in (1, -1):
            yield ask(np.repeat(xyz, rng.integers(1, 4, 5), axis=0), pole), exact_star(c, xyz, pole)


tally("7 nodes repeated (zero-length edges)", repeated())


def float32():
    for _ in range(1500):
        c, xyz = star((rng.uniform(0, 360), rng.uniform(-80, 80)), 6, 20, 70)
        x32 = xyz.astype(np.float32)
        for pole in (1, -1):
            yield ask(x32, pole), exact_star(c, x32, pole)


tally("8 float32 coordinates", float32())

print("9 pole outside a triangle by d radians from its nearest edge, called inside (1000 random triangles each):")
for d in (1e-6, 1e-7, 1e-8, 1e-9, 1e-10, 1e-11, 1e-13):
    hit = 0
    for _ in range(1000):
        a, h = rng.uniform(0, 2 * np.pi), rng.uniform(0.05, 0.5, 2)
        flat = np.array([[d, -h[0]], [d, h[1]], [d + 0.3, 0.0]])  # tangent plane at the pole
        flat = flat @ np.array([[np.cos(a), np.sin(a)], [-np.sin(a), np.cos(a)]])
        xyz = np.c_[flat, np.ones(3)]
        hit += ask(xyz / np.linalg.norm(xyz, axis=1)[:, None], 1)
    print(f"  d = {d:g}: {hit}")

print("10 faces of half the sphere or more, (north, south):")
for name, lon, lat in (
    ("three nodes on the equator", [0, 120, 240], [0, 0, 0]),
    ("the same turned by 7 degrees", [7, 127, 247], [0, 0, 0]),
    ("one node at 5 S, the rest on the equator", [7, 127, 247], [-5, 0, 0]),
    ("band of nodes alternating 10 N and 5 S", [7, 67, 127, 187, 247, 307], [10, -5, 10, -5, 10, -5]),
):
    x = xyz_of(np.array(lon, float), np.array(lat, float))
    print(f"  {name}: {ask(x, 1), ask(x, -1)}")

print("11 bounds of lat-lon boxes (is_latlonface=True), wrong beyond 1e-6 degrees of the box itself:")
for name, width, touches in (
    ("up to 170 degrees wide", (0.5, 170), False),
    ("185 to 350 degrees wide", (185, 350), False),
    ("up to 170 degrees wide, top side on the pole", (0.5, 170), True),
):
    bad_lat = bad_lon = 0
    for k in range(500):
        west = 0.0 if k % 2 else rng.uniform(0, 360)
        south, north = np.sort(rng.uniform(-88, 88, 2))
        if touches:
            north = 90.0
        east = west + rng.uniform(*width)
        mid = np.linspace(west, east, 4)  # four nodes per side, so no edge is longer than half a turn
        lon = np.r_[mid, mid[::-1]]
        lat = np.r_[np.full(4, south), np.full(4, north)]
        g = ux.Grid.from_topology((lon + 180) % 360 - 180, lat, np.arange(8)[None])
        (s, n), (w, e) = np.rad2deg(_populate_face_bounds(g, is_latlonface=True, return_array=True).values[0])
        bad_lat += abs(s - south) > 1e-6 or abs(n - north) > 1e-6
        bad_lon += abs((w - west + 180) % 360 - 180) > 1e-6 or abs((e - east + 180) % 360 - 180) > 1e-6
    print(f"  {name}: latitude wrong in {bad_lat} of 500, longitude in {bad_lon}")

if len(sys.argv) > 1:
    print("12 the project's own test grids: faces said to contain the (north, south) pole | bounds that reach 90 N, 90 S")
    print("   with grid.bounds | with is_latlonface=True")
    root = Path(sys.argv[1])
    for f in (
        "ugrid/outCSne30/outCSne30.ug", "ugrid/outRLL1deg/outRLL1deg.ug", "ugrid/ov_RLL10deg_CSne4/ov_RLL10deg_CSne4.ug", "ugrid/geoflow-small/grid.nc",
        "mpas/QU/480/grid.nc", "mpas/QU/oQU480.231010.nc", "scrip/outCSne8/outCSne8.nc", "scrip/ne30pg2/grid.nc",
        "exodus/outCSne8/outCSne8.g", "esmf/ne30/ne30pg3.grid.nc", "geos-cs/c12/test-c12.native.nc4",
        "icon/R02B04/icon_grid_0010_R02B04_G.nc", "fesom/soufflet-netcdf/grid.nc",
    ):  # fmt: skip
        if not (root / f).exists():
            print(f"  {f}: not found")
            continue
        g = ux.open_grid(root / f)
        g.normalize_cartesian_coordinates()
        x = [np.asarray(v.values) for v in (g.node_x, g.node_y, g.node_z)]
        conn, size = g.face_node_connectivity.values, g.n_nodes_per_face.values
        said = [sum(pole_point_inside_polygon(p, c[:n], *x) for c, n in zip(conn, size)) for p in (1, -1)]
        reach = []
        for b in (g.bounds.values, _populate_face_bounds(g, is_latlonface=True, return_array=True).values):
            lat = np.rad2deg(b[:, 0])
            reach.append((int((lat[:, 1] > 90 - 1e-6).sum()), int((lat[:, 0] < -90 + 1e-6).sum())))
        print(f"  {f}: {len(conn)} faces, {tuple(said)} | {reach[0]} | {reach[1]}", flush=True)

print("uxarray from", ux.__file__)
sys.exit(1 if wrong_total else 0)
