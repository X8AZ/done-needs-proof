"""Compare the patched RA range with the old one, (min, max), for every tract and patch of the LSST sky map.

Needs lsdb_rubin with patch.diff applied; check_patch.py runs it on such a copy.
"""

import numpy as np
import skymap_convert

from lsdb_rubin.tract_patch_search import _get_ra_range

skymap = skymap_convert.ConvertedSkymapReader(preset="lsst_skymap")
for name, corners in (("tracts", skymap.tracts), ("patches", skymap.patches)):
    ra = np.asarray(corners)[..., 0].reshape(-1, 4)
    old = np.stack([ra.min(axis=1), ra.max(axis=1)], axis=1)
    new = np.array([_get_ra_range(row) for row in ra])
    old_span, new_span = old[:, 1] - old[:, 0], (new[:, 1] - new[:, 0]) % 360
    changed, wide = (old != new).any(axis=1), old_span > 180
    print(f"{name}: {len(ra)}, corners over 180 apart: {wide.sum()}, range changed: {changed.sum()}, "
          f"changed but not over 180 apart: {(changed & ~wide).sum()}")
    swapped = np.isclose(old[:, ::-1], new, rtol=0, atol=1e-9).all(axis=1)
    print(f"{name}: changed, and the same as swapping the old pair to (max, min): {(changed & swapped).sum()}")
    for i in np.flatnonzero(changed & (new_span > 180)):
        print(f"  still over 180 wide: tract {i // 100} patch {i % 100}, corners {np.sort(ra[i]).round(2).tolist()}, "
              f"range {old[i].round(2).tolist()} -> {new[i].round(2).tolist()}")
    print(f"{name}: widest new range among the other changed: {new_span[changed & (new_span < 180)].max():.2f} degrees")
