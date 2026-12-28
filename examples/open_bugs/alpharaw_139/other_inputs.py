"""Two wider checks of the same fix. Exit 1 while anything is wrong, 0 when nothing is.

1. filter_hills on 300 random sets of hills, against a plain re-statement of the rule in its docstrings.
2. The whole feature finder (alpharaw.feature.finding.find) on made-up spectra: one peptide with three isotope
   peaks, one flat background trace, and two traces with a long and a short peak, which split_hills cuts in two.
   The spectra were built so that the bug hits the peptide's second isotope peak, as the report saw in real data.
"""

import sys
from pathlib import Path

import alpharaw
import numpy as np
import pandas as pd
from alpharaw.feature import finding
from alpharaw.feature.hills import filter_hills
from alpharaw.utils.pjit import set_progress_callback


def smooth(y, window, how):
    y = list(y)  # each point uses the already smoothed ones on its left, as the package does
    for i in range(len(y)):
        y[i] = how(y[max(0, i - window) : i + window + 1])
    return y


def should_keep(y, large, window):
    if len(y) < large:
        return True
    s = smooth(smooth(y, window, np.median), window, np.mean)
    return max(y) / s[0] > 2 and max(y) / s[-1] > 2


def random_hill(rng):
    n = int(rng.integers(3, 30))
    if rng.random() < 0.5:
        return rng.uniform(1e4, 1e5, n)
    width = rng.uniform(3, 15)
    top = np.exp(-0.5 * ((np.arange(n + 5) - n / 2) / width) ** 2)
    return 1e6 * top * rng.uniform(0.5, 1.0, n + 5) + 1e3


rng = np.random.default_rng(0)
wrong = {}
for trial in range(300):
    window, large = int(rng.integers(0, 6)), 15
    hills = [random_hill(rng) for _ in range(int(rng.integers(1, 12)))]
    ptrs = np.r_[0, np.cumsum([len(h) for h in hills])]
    order = rng.permutation(ptrs[-1])  # hill_data need not be in order
    intensity = np.empty(ptrs[-1])
    intensity[order] = np.concatenate(hills)
    data, out_ptrs = filter_hills(order, ptrs, intensity, hill_check_large=large, window=window)
    keep = [i for i, h in enumerate(hills) if should_keep(h, large, window)]
    want = [order[ptrs[i] : ptrs[i + 1]].tolist() for i in keep]
    got = [data[a:b].tolist() for a, b in zip(out_ptrs[:-1], out_ptrs[1:])]
    count = wrong.setdefault("window 1" if window == 1 else "other windows", [0, 0])
    count[0] += got != want
    count[1] += 1
for name in sorted(wrong):
    print(f"random hills, {name}: {wrong[name][0]} of {wrong[name][1]} wrong")
bad = sum(c[0] for c in wrong.values())


# 2. m/z -> intensity in each of 200 scans; zero means no peak in that scan
scan = np.arange(200)


def bump(centre, width, height, half):
    return np.where(abs(scan - centre) <= half, height * np.exp(-0.5 * ((scan - centre) / width) ** 2) + 1e3, 0)


peptide = [500.0 + k * 1.00286864 / 2 for k in range(3)]
traces = {m: bump(100, 9, h, half) for m, h, half in zip(peptide, (1e7, 6e6, 2e6), (32, 30, 28))}
background = 700.0
traces[background] = np.where(abs(scan - 100) <= 25, 1e5, 0.0)
for m in (800.0, 810.0):
    traces[m] = bump(50, 9, 1e6, 49) + bump(110, 4, 5e5, 10)
traces[900.0] = bump(100, 2, 1e6, 3)  # the shortest hill: remove_duplicate_hills drops it, see NOTE.md
mz = np.array(sorted(traces))
grid = np.array([traces[m] for m in mz])
noise = 1 + 1e-6 * rng.normal(size=grid.shape)  # 1 ppm: the finder sets its tolerance from this spread
peaks = [((mz * noise[:, s])[grid[:, s] > 0], grid[grid[:, s] > 0, s]) for s in scan]
stop = np.cumsum([len(m) for m, _ in peaks])
spectra = pd.DataFrame({"spec_idx": scan, "rt": scan * 0.01, "peak_stop_idx": stop})
peak_df = pd.DataFrame({"mz": np.concatenate([m for m, _ in peaks]), "intensity": np.concatenate([i for _, i in peaks])})

seen = {}
set_progress_callback(None)
original = finding.filter_hills


def spy(hill_data, hill_ptrs, *args, **kwargs):
    out = original(hill_data, hill_ptrs, *args, **kwargs)
    for key, (d, p) in {"in": (hill_data, hill_ptrs), "out": out}.items():
        seen[key] = [round(float(peak_df.mz.values[d[a]]), 1) for a in p[:-1]]
    return out


finding.filter_hills = spy
features = finding.find(spectra, peak_df)
lost = sorted(set(seen["in"]) - set(seen["out"]))
print(f"feature finder: m/z of the hills given to filter_hills: {sorted(seen['in'])}")
print(f"feature finder: m/z it removed: {lost}, expected [700.0]")
columns = [c for c in ("mz_most_abundant", "charge", "n_isotopes", "mz") if c in features]
print("feature finder: features found:", features[columns].round(1).to_dict("records"))
bad += lost != [background]
print(f"alpharaw from {Path(alpharaw.__file__).parents[1]}")
sys.exit(bool(bad))
