"""Do any split polygons change on the project's own sample grids?

Usage: python sample_grids.py path/to/uxarray/test/meshfiles

Prints, per grid: faces, edges between longitudes 180 degrees apart, how many of those have no node on a pole, and a
fingerprint of all split polygons from to_geodataframe and (grids up to 12000 faces) to_polycollection.
sample_grids_before.txt and sample_grids_after.txt are its outputs without and with patch.diff.
"""

import hashlib
import sys
import warnings
from pathlib import Path

import numpy as np

import uxarray as ux
from uxarray.grid.geometry import _build_polygon_shells

warnings.simplefilter("ignore")
FILES = """icon/R02B04/icon_grid_0010_R02B04_G.nc scrip/ne30pg2/grid.nc mpas/QU/480/grid.nc
mpas/QU/mesh.QU.1920km.151026.nc mpas/QU/oQU480.231010.nc esmf/ne30/ne30pg3.grid.nc ugrid/fesom/fesom.mesh.diag.nc
ugrid/outRLL1deg/outRLL1deg.ug ugrid/geoflow-small/grid.nc fesom/soufflet-netcdf/grid.nc
geos-cs/c12/test-c12.native.nc4 ugrid/outCSne30/outCSne30.ug ugrid/ne120_TCsubset/ne120_TCsubset.ug
mpas/dyamond-30km/gradient_grid_subset.nc scrip/outCSne8/outCSne8.nc exodus/outCSne8/outCSne8.g
ugrid/ov_RLL10deg_CSne4/ov_RLL10deg_CSne4.ug ugrid/quad-hexagon/grid.nc exodus/mixed/mixed.exo""".split()


def fingerprint(chunks):
    return hashlib.sha256(b"|".join(chunks)).hexdigest()[:12]


total = 0
for name in FILES:
    g = ux.open_grid(Path(sys.argv[1], name))
    total += g.n_face
    shells = _build_polygon_shells(g.node_lon.values, g.node_lat.values, g.face_node_connectivity.values, g.n_face,
                                   g.n_max_face_nodes, g.n_nodes_per_face.values)
    lon, lat = shells[:, :, 0], np.abs(shells[:, :, 1])
    edges = np.abs(np.diff(lon, axis=1)) == 180
    off_pole = edges & (lat[:, 1:] != 90) & (lat[:, :-1] != 90)
    gdf = fingerprint([p.wkb for p in g.to_geodataframe(periodic_elements="split", engine="geopandas").geometry])
    poly = "not run"
    if g.n_face <= 12000:
        poly = fingerprint([p.vertices.tobytes() for p in g.to_polycollection(periodic_elements="split").get_paths()])
    print(f"{name}: {g.n_face} faces, {edges.sum()} edges, {off_pole.sum()} off the pole, {gdf}, {poly}")
print(f"{len(FILES)} grids, {total} faces")
