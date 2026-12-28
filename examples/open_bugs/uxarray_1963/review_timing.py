"""CPU time per call of pole_point_inside_polygon on three test grids: python review_timing.py FOLDER_OF_test/meshfiles

Run it once with the unpatched uxarray and once with the patched one (PYTHONPATH chooses, NUMBA_CACHE_DIR differs).
"""

import sys
import time

import numpy as np
from numba import njit

import uxarray as ux
from uxarray.grid.geometry import pole_point_inside_polygon as p


@njit
def loop(conn, n, x, y, z):
    s = 0
    for i in range(len(conn)):
        s += p(1, conn[i][: n[i]], x, y, z) + p(-1, conn[i][: n[i]], x, y, z)
    return s


for f in ("icon/R02B04/icon_grid_0010_R02B04_G.nc", "ugrid/outCSne30/outCSne30.ug", "mpas/QU/480/grid.nc"):
    g = ux.open_grid(sys.argv[1] + "/" + f)
    g.normalize_cartesian_coordinates()
    a = [
        np.ascontiguousarray(v.values)
        for v in (g.face_node_connectivity, g.n_nodes_per_face, g.node_x, g.node_y, g.node_z)
    ]
    loop(*a)
    t = []
    for _ in range(30):
        t0 = time.process_time()
        loop(*a)
        t.append(time.process_time() - t0)
    print(f, "min %.0f ns per call" % (min(t) / 2 / len(a[0]) * 1e9))
