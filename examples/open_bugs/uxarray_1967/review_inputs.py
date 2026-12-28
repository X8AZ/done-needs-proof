"""Second reviewer's extra inputs: python check_patch.py review_inputs.py

Exit 0 = every face right in items 1 to 4, exit 1 = some wrong. Items 5 to 8 are printed, not graded: they show limits.
Output of both versions: review_inputs.txt.
"""

import sys
import warnings

import cartopy.crs as ccrs
import numpy as np
import shapely
from shapely import box

import uxarray as ux

warnings.simplefilter("ignore")
rng = np.random.default_rng(20261228)
all_right = True


def grid(*faces):
    """One grid from faces given as (lon, lat) corners; shorter faces are padded."""
    conn, start = np.full((len(faces), max(map(len, faces))), -1), 0
    for i, face in enumerate(faces):
        conn[i, : len(face)] = np.arange(start, start + len(face))
        start += len(face)
    lon, lat = np.concatenate([np.array(f, dtype=float) for f in faces]).T
    return ux.Grid.from_topology(node_lon=lon, node_lat=lat, face_node_connectivity=conn, fill_value=-1)


def split(g, engine="geopandas", **kwargs):
    polygons = g.to_geodataframe(periodic_elements="split", engine=engine, **kwargs).geometry
    return list(polygons) if engine == "geopandas" else [p.to_shapely() for p in polygons]


def graded(name, make_got, want):
    global all_right
    try:
        good = sum(p.is_valid and p.symmetric_difference(w).area < 1e-2 for p, w in zip(make_got(), want, strict=True))
        text = f"{good} of {len(want)} right"
    except ValueError as error:
        good, text = 0, f"ValueError: {str(error)[:24]}"
    all_right &= good == len(want)
    print(f"{name}: {text}")


def tilted_cube(n, turn):
    """Cubed sphere turned so that the middle of a cube edge is on each pole. n odd: four faces have an edge over a pole."""
    t = np.tan(np.linspace(-np.pi / 4, np.pi / 4, n + 1))
    a, b = np.meshgrid(t, t, indexing="ij")
    one = np.ones_like(a)
    sides = [(one, a, b), (-one, b, a), (a, -one, b), (b, one, a), (a, b, one), (b, a, -one)]
    i, j = np.meshgrid(range(n), range(n), indexing="ij")
    k = (i * (n + 1) + j).ravel()
    corner = np.stack([k, k + n + 1, k + n + 2, k + 1], axis=1)
    xyz = np.concatenate([np.stack(s, -1).reshape(-1, 3)[corner] for s in sides])  # face, node, xyz
    xyz /= np.linalg.norm(xyz, axis=-1, keepdims=True)
    s, r = np.sqrt(0.5), np.deg2rad(turn)
    return xyz @ [[s, 0, -s], [0, 1, 0], [s, 0, s]] @ [[np.cos(r), np.sin(r), 0], [-np.sin(r), np.cos(r), 0], [0, 0, 1]]


# 1. A whole mesh, longitudes computed from x, y, z (so 180 apart only up to rounding), turned by 100 random angles
right = total = 0
for turn in rng.uniform(0, 360, 100):
    xyz = tilted_cube(5, turn)
    lonlat = np.rad2deg(np.stack([np.arctan2(xyz[..., 1], xyz[..., 0]), np.arcsin(xyz[..., 2])], axis=-1))
    middle = xyz + np.roll(xyz, -1, axis=1)
    over_pole = np.flatnonzero(np.any(np.hypot(middle[..., 0], middle[..., 1]) < 1e-9, axis=1))
    polygons = split(grid(*lonlat))
    for f in over_pole:
        # such a face touches the pole line along half of all longitudes: 180 of 360 degrees
        near_pole = box(-180, 89.9, 180, 90) if xyz[f, 0, 2] > 0 else box(-180, -90, 180, -89.9)
        right += polygons[f].is_valid and abs(polygons[f].intersection(near_pole).area - 18) < 0.2
        total += 1
all_right &= right == total
print(f"1 tilted cubed sphere, 150 faces, 100 turns: {right} of {total} faces over a pole right")

# 2. Two halves of a polar cap that share the edge, beside a triangle and a hexagon (rows of different length)
mesh = [[(-120, 80), (-60, 80), (0, 80), (60, 80)], [(0, 0), (10, 0), (5, 8)],
        [(-120, -80), (60, -80), (0, -80), (-60, -80)], [(30, 60), (90, 60), (150, 60), (150, 80), (90, 80), (30, 80)]]
want = [box(-120, 80, 60, 90), shapely.Polygon(mesh[1]), box(-120, -90, 60, -80), box(30, 60, 150, 80)]
graded("2 mesh with 3, 4 and 6 nodes per face", lambda: split(grid(*mesh)), want)
graded("2 the same, engine spatialpandas", lambda: split(grid(*mesh), engine="spatialpandas"), want)

# 3. Large faces: the nodes of the edge anywhere from -80 to 80 degrees, the pole nearer to them is the one crossed
faces, want = [], []
for _ in range(300):
    lon0, lat0, lat1 = rng.uniform(-179, -1), *rng.uniform(-80, 80, 2)
    pole = np.copysign(90, lat0 + lat1)
    low = min(lat0, lat1, -5) - 1 if pole > 0 else max(lat0, lat1, 5) + 1
    corners = [(lon0, lat0), (lon0 + 60, low), (lon0 + 120, low), (lon0 + 180, lat1)]
    faces.append(corners[:: rng.choice([-1, 1])])
    want.append(shapely.Polygon([*corners, (lon0 + 180, pole), (lon0, pole)]))
graded("3 large faces, many across the equator", lambda: [split(grid(f))[0] for f in faces], want)

# 4. A projection with project=False only moves the longitude at which faces are split
cap = [(-135, 87.88), (-45, 87.88), (45, 87.88)]
graded("4 project=False, central longitude 0", lambda: split(grid(cap), projection=ccrs.Robinson(), project=False),
       [box(-135, 87.88, 45, 90)])
graded("4 project=False, central longitude 30.3",
       lambda: split(grid(cap), projection=ccrs.Robinson(central_longitude=30.3), project=False),
       [box(-165.3, 87.88, 14.7, 90)])


def show(name, *face):
    try:
        p = split(grid(face))[0]
        text = f"area {p.area:.1f}, latitudes {p.bounds[1]:.2f} to {p.bounds[3]:.2f}, valid: {p.is_valid}"
    except ValueError as error:
        text = f"ValueError: {str(error)[:24]}"
    print(f"{name}: {text}")


print("5 the edge runs along longitudes 0 and 180 (right area: 1800)")
for stored in (180, -180):
    for side in (90, -90):
        show(f"  180 stored as {stored}, third node at {side}", (0, 80), (side, 80), (stored, 80))
print("6 the edge misses the pole: longitudes slightly less than 180 apart (area with the great circle edge: 381, last one 368)")
for less in (1e-6, 1e-4, 0.01, 1):
    show(f"  {less} degrees less", (-135, 87.88), (-45, 87.88), (45 - less, 87.88))
print("7 a face with an edge along longitude 180, nowhere near a pole (right area: 100)")
for stored, other in ((180, 170), (180, -170), (-180, 170), (-180, -170)):
    show(f"  180 stored as {stored}, the other nodes at {other}", (stored, 10), (stored, 20), (other, 20), (other, 10))
print("8 not defined or not handled")
show("  the edge joins opposite points of the sphere", (0, 30), (90, 0), (180, -30))
show("  one edge over each pole", (0, 60), (0, -60), (180, -60), (180, 60))

print("uxarray from", ux.__file__)
sys.exit(0 if all_right else 1)
