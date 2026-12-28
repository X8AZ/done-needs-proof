"""alpharaw #139: filter_hills removes the wrong hills. Exit 1 while the bug is there, 0 once it is fixed."""

import sys
from pathlib import Path

import alpharaw
import numpy as np
from alpharaw.feature.hills import filter_hills

peak = np.exp(-0.5 * ((np.arange(50) - 25) / 6.0) ** 2) * 1e6 + 1e3  # peak-shaped: keep
flat = np.full(50, 1e5)  # not peak-shaped: remove
short = np.full(5, 1e4)  # too short to be checked
high_start = peak.copy()  # its first two points are as high as the top: a wide enough smoothing window hides them
high_start[:2] = peak.max()


def kept(hills, **options):
    """Which hills are left, by their place in the list."""
    ptrs = np.r_[0, np.cumsum([len(h) for h in hills])].astype(np.int64)
    data = np.arange(ptrs[-1])
    out, out_ptrs = filter_hills(data, ptrs, np.concatenate(hills), hill_check_large=40, **options)
    return [int(np.searchsorted(ptrs, out[s], side="right")) - 1 for s in out_ptrs[:-1]]


cases = [
    ("the report's example (hill 5 is flat)", [short, short, peak, short, short, flat], {}, [0, 1, 2, 3, 4]),
    ("window=1, hill 0 starts high", [high_start], {"window": 1}, []),
    ("window=3, hill 0 starts high", [high_start], {"window": 3}, [0]),
]
bad = 0
for name, hills, options, expected in cases:
    got = kept(hills, **options)
    bad += got != expected
    print(f"{'ok  ' if got == expected else 'FAIL'} {name}: kept {got}, expected {expected}")
print(f"alpharaw from {Path(alpharaw.__file__).parents[1]}")
sys.exit(bool(bad))
