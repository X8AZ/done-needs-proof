"""Second check of the fix: inputs the first report did not try. Run on lsdb_rubin with and without patch.diff.

Prints a line per input and judges nothing, so the two outputs can be compared (review_inputs.txt has both).
"""

import importlib
from types import SimpleNamespace

import lsdb
import nested_pandas as npd
import numpy as np
import pandas as pd
import skymap_convert

import lsdb_rubin
from lsdb_rubin.tract_patch_search import TractPatchSearch

skymap = skymap_convert.ConvertedSkymapReader(preset="lsst_skymap")
columns = SimpleNamespace(ra_column="ra", dec_column="dec")
module = importlib.import_module("lsdb_rubin.tract_patch_search")  # the package has a function of that name
rng = np.random.default_rng(103)
lsdb.catalog.Catalog.tract_patch_search = lsdb_rubin.tract_patch_search


def unit(ra, dec):
    ra, dec = np.radians(ra), np.radians(dec)
    return np.stack([np.cos(dec) * np.cos(ra), np.cos(dec) * np.sin(ra), np.sin(dec)], axis=-1)


def inside(corners, n=200):
    """Random points inside the shape itself, whose edges are great circles."""
    v = unit(*np.asarray(corners, dtype=float).T)
    p = rng.dirichlet(np.ones(4), n) @ v
    p /= np.linalg.norm(p, axis=1)[:, None]
    ra, dec = np.degrees(np.arctan2(p[:, 1], p[:, 0])) % 360, np.degrees(np.arcsin(p[:, 2]))
    # the box stops at the corners' dec, the edges between them bulge a little past it: not this bug, so left out
    low, high = np.min(corners, axis=0)[1], np.max(corners, axis=0)[1]
    keep = (dec > low) & (dec < high)
    return ra[keep], dec[keep]


def count(shapes, reader=skymap):
    found = total = 0
    for corners, tract, patch in shapes:
        ra, dec = inside(corners)
        frame = npd.NestedFrame({"id": range(len(ra)), "ra": ra, "dec": dec})
        found += len(TractPatchSearch(reader, tract, patch).search_points(frame, columns))
        total += len(ra)
    return f"{found} of {total} ({100 * found / total:.2f}%)"


tracts, patches = np.asarray(skymap.tracts), np.asarray(skymap.patches)
caps = (0, len(tracts) - 1)
print("1. random points inside each of the 120 tracts across RA=0, found:",
      count([(tracts[t], t, None) for t in np.flatnonzero(np.ptp(tracts[..., 0], axis=1) > 180)]))
wide = np.argwhere(np.ptp(patches[..., 0], axis=2) > 180)
print("2. random points inside each of the 1220 patches across RA=0, found:",
      count([(patches[t, p], t, p) for t, p in wide if t not in caps]))
print("3. the 10 wide patches of the pole tracts, without patch 44, found:",
      count([(patches[t, p], t, p) for t, p in wide if t in caps and p != 44]))
print("4. patch 44 of tract 0, of tract 18937, found:",
      *(count([(patches[t, 44], t, 44)]) for t in caps))
print("5. the pole tracts whole: tract 0, tract 18937, points of a ring found, of 360:",
      *(len(TractPatchSearch(skymap, t).search_points(
          npd.NestedFrame({"id": range(360), "ra": np.arange(360.0), "dec": np.full(360, dec)}), columns))
        for t, dec in ((0, -89.7), (caps[1], 89.7))))


class Reader:
    """A sky map with one shape."""

    def __init__(self, corners):
        self.corners = corners

    def get_tract_vertices(self, tract):
        return self.corners


def box(west, east, south=-1.0, north=1.0):
    return [[west, south], [east, south], [east, north], [west, north]]


def ids(corners, ras):
    frame = npd.NestedFrame({"id": range(len(ras)), "ra": ras, "dec": np.zeros(len(ras))})
    return TractPatchSearch(Reader(corners), 0).search_points(frame, columns)["ra"].tolist()


probe = [0.0, 0.5, 90.0, 179.0, 181.0, 358.5, 359.5]
print("6. corners at 358 and exactly 0:", ids(box(358.0, 0.0), probe))
print("7. corners at 358 and exactly 360:", ids(box(358.0, 360.0), probe))
print("8. corners at exactly 0 and 1:", ids(box(0.0, 1.0), probe))
print("9. negative RA, corners at -1 and 1:", ids(box(-1.0, 1.0), probe))
print("10. RA past 360, corners at 359 and 361:", ids(box(359.0, 361.0), probe))
print("11. a corner at -1e-14, which wraps to 360.0, and 1:", ids(box(-1e-14, 1.0), probe))
print("12. exactly 180 wide, corners at 0 and 180:", ids(box(0.0, 180.0), probe))
print("13. exactly 180 wide, corners at 270 and 90:", ids(box(270.0, 90.0), probe))

# 14. The same search with whole partitions only (fine=False): is every partition that holds a point of the tract kept?
for tract, patch in ((1236, None), (1236, 54), (int(wide[-20][0]), int(wide[-20][1]))):
    ra, dec = inside(tracts[tract] if patch is None else patches[tract, patch])
    far = np.linspace(20, 340, 200)
    points = pd.DataFrame({"id": range(len(ra) + 200), "ra": [*ra, *far], "dec": [*dec, *np.full(200, dec.mean())]})
    catalog = lsdb.from_dataframe(points, lowest_order=5, highest_order=7)
    for fine in (False, True):
        got = catalog.tract_patch_search(skymap_reader=skymap, tract=tract, patch=patch, fine=fine).compute()["id"]
        print(f"14. tract {tract} patch {patch} fine={fine}: own points {(got < len(ra)).sum()} of {len(ra)}, "
              f"far points {(got >= len(ra)).sum()} of 200")

# 15. Every patch of the 120 tracts across RA=0, wide or not: does its RA box meet the box of its own tract? Near the poles
#     some do not, because the tract corners in this sky map cover less than its patches. The tracts three places further
#     along the same ring do not cross RA=0, so they show how many to expect.
if hasattr(module, "_get_ra_range"):

    def centre_and_width(corners):
        start, end = module._get_ra_range(corners[:, 0])
        return start + (end - start) % 360 / 2, (end - start) % 360

    def patches_apart(some_tracts):
        apart = 0
        for t in some_tracts:
            centre, width = centre_and_width(tracts[t])
            for corners in patches[t]:
                c, w = centre_and_width(corners)
                apart += abs((c - centre + 180) % 360 - 180) > (w + width) / 2
        return apart

    crossing = np.flatnonzero(np.ptp(tracts[..., 0], axis=1) > 180)
    assert np.allclose(tracts[crossing][..., 1], tracts[crossing + 3][..., 1])  # same ring
    assert not set(crossing) & set(crossing + 3)
    print("15. patches whose box misses the box of their own tract: in the 120 tracts across RA=0, in 120 of the same rings "
          "that are not:", patches_apart(crossing), patches_apart(crossing + 3))
