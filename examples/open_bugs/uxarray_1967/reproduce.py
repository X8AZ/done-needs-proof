"""uxarray issue 1967: splitting a face with an edge through a pole raises, or gives a polygon that misses the pole.

Run with any Python that has uxarray, geopandas, spatialpandas and cartopy.
Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys
import warnings

import numpy as np
import shapely

import uxarray as ux

warnings.simplefilter("ignore")  # antimeridian warns when it reverses a clockwise face
ok = True

faces = {
    # name: (corners as lon, lat; the lon-lat boxes the face covers)
    "the report": ([[-135, 87.88], [45, 87.88], [-45, 87.88]], [(-135, 87.88, 45, 90)]),
    "the report, counterclockwise": ([[-135, 87.88], [-45, 87.88], [45, 87.88]], [(-135, 87.88, 45, 90)]),
    "at the south pole": ([[-135, -87.88], [45, -87.88], [-45, -87.88]], [(-135, -90, 45, -87.88)]),
    "crosses longitude 180 too": ([[90, 87], [180, 87], [-90, 87]], [(90, 87, 180, 90), (-180, 87, -90, 90)]),
    "nowhere near a pole": ([[0, 10], [20, 10], [20, 30], [0, 30]], [(0, 10, 20, 30)]),
}
for name, (corners, boxes) in faces.items():
    lon, lat = np.array(corners, dtype=float).T
    grid = ux.Grid.from_topology(node_lon=lon, node_lat=lat, face_node_connectivity=np.arange(len(lon))[None])
    want = shapely.union_all([shapely.box(*box) for box in boxes])
    try:
        got = grid.to_geodataframe(periodic_elements="split", engine="geopandas").geometry[0]
        good = got.is_valid and got.symmetric_difference(want).area < 1e-3
        text = f"latitudes {got.bounds[1]:.2f} to {got.bounds[3]:.2f}, area {got.area:.1f}"
    except ValueError as error:
        good, text = False, f"ValueError: {str(error)[:24]}"
    ok &= good
    print(f"{'ok  ' if good else 'FAIL'} {name}: {text}; "
          f"expected {want.bounds[1]:.2f} to {want.bounds[3]:.2f}, area {want.area:.1f}")

print("uxarray from", ux.__file__)
sys.exit(0 if ok else 1)
