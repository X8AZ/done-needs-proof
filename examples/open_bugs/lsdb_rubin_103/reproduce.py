"""lsdb-rubin issue 103: a tract or patch that crosses RA=0 returns the rest of the sky instead of itself.

Exit 0 = the bug is gone, exit 1 = the bug is there. Uses only the public search and the sky map that skymap-convert ships.
"""

import sys
from types import SimpleNamespace

import lsdb
import nested_pandas as npd
import numpy as np
import pandas as pd
import skymap_convert

import lsdb_rubin
from lsdb_rubin.tract_patch_search import TractPatchSearch

ok = True


def check(name, got, want):
    global ok
    ok &= got == want
    print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got}, expected {want}")


lsdb.catalog.Catalog.tract_patch_search = lsdb_rubin.tract_patch_search
skymap = skymap_convert.ConvertedSkymapReader(preset="lsst_skymap")


def ids(points, **search):
    return sorted(points.tract_patch_search(skymap_reader=skymap, **search).compute()["id"].tolist())


# 1. The report's example: tract 1236 spans RA 358.54 to 1.46
points = pd.DataFrame({"id": [0, 1, 2], "ra": [359.5, 0.5, 180.0], "dec": [-60.2] * 3})
check("issue example, ids in tract 1236", ids(lsdb.from_dataframe(points), tract=1236), [0, 1])
# the same with small partitions, so the partition filter matters too
check("the same, small partitions", ids(lsdb.from_dataframe(points, lowest_order=6), tract=1236), [0, 1])
# 2. One of its patches: 54 spans RA 359.99994 to 0.34
points["ra"] = [359.5, 0.2, 180.0]
check("ids in tract 1236, patch 54", ids(lsdb.from_dataframe(points), tract=1236, patch=54), [1])
# 3. A tract nowhere near RA=0, which always worked: 1300
(west, south), (east, north) = skymap.get_tract_vertices(1300)[0], skymap.get_tract_vertices(1300)[2]
points = pd.DataFrame({"id": [0, 1], "ra": [(west + east) / 2, 0.0], "dec": [(south + north) / 2] * 2})
check("ids in tract 1300, away from RA=0", ids(lsdb.from_dataframe(points), tract=1300), [0])

# 4. Every tract, and every patch with corners more than 180 degrees apart in RA: is the middle of its corners found, and
#    the point on the other side of the sky (RA + 180) not? The middle is computed in 3D, so RA=0 plays no part in it.
columns = SimpleNamespace(ra_column="ra", dec_column="dec")


def middle_and_opposite(corners, tract, patch=None):
    lon, lat = np.radians(corners).T
    x, y, z = np.mean([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)], axis=1)
    ra, dec = np.degrees(np.arctan2(y, x)), np.degrees(np.arctan2(z, np.hypot(x, y)))
    frame = npd.NestedFrame({"id": [0, 1], "ra": [ra % 360, (ra + 180) % 360], "dec": [dec, dec]})
    found = TractPatchSearch(skymap, tract, patch).search_points(frame, columns)["id"].tolist()
    return 0 in found, 1 in found


def sweep(name, shapes, opposite=0):
    found = np.array([middle_and_opposite(*shape) for shape in shapes])
    check(f"{name}, middle found", int(found[:, 0].sum()), len(shapes))
    check(f"{name}, opposite side found", int(found[:, 1].sum()), opposite)


tracts, patches = np.asarray(skymap.tracts), np.asarray(skymap.patches)
wide = np.ptp(tracts[..., 0], axis=1) > 180
caps = (0, len(tracts) - 1)  # the two pole tracts cover every RA, so they have no opposite side
sweep("tracts across RA=0", [(tracts[t], t) for t in np.flatnonzero(wide)])
sweep("other tracts, without the pole tracts", [(tracts[t], t) for t in np.flatnonzero(~wide) if t not in caps])
wide = np.argwhere(np.ptp(patches[..., 0], axis=2) > 180)
sweep("patches, corners over 180 apart, not at the poles", [(patches[t, p], t, p) for t, p in wide if t not in caps])
# patch 44 of each pole tract holds the pole itself, so its box spans 225 degrees, with and without the fix
sweep("the same in the two pole tracts", [(patches[t, p], t, p) for t, p in wide if t in caps], opposite=2)

print("lsdb_rubin from", lsdb_rubin.__file__, file=sys.stderr)
sys.exit(0 if ok else 1)
