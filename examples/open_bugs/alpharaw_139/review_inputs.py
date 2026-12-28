"""Inputs added by the reviewer, who did not write the fix. Exit 1 while any is wrong, 0 when none is.

Run it as check_patch.py's argument. With an mzML file named after it, it also runs the feature finder on that file's
MS1 spectra; review_real_file.txt is the output for BSA1.mzML.
"""

import sys
from pathlib import Path

import alpharaw
import numpy as np
from alpharaw.feature.hills import filter_hills
from alpharaw.utils import pjit

pjit.set_progress_callback(None)


def peak(n):
    return 1e6 * np.exp(-0.5 * ((np.arange(n) - n / 2) / (n / 8)) ** 2) + 1e3


def flat(n):
    return np.full(n, 1e5)


def kept(hills, ptr_type=np.int64, int_type=np.float64, **options):
    ptrs = np.cumsum([0] + [len(h) for h in hills]).astype(ptr_type)
    data = np.arange(ptrs[-1])
    out, out_ptrs = filter_hills(data, ptrs, np.concatenate(hills).astype(int_type), **options)
    assert out_ptrs[-1] == len(out)
    return [int(np.searchsorted(ptrs, out[s], side="right")) - 1 for s in out_ptrs[:-1]]


late_start = peak(60)
late_start[:4] = late_start.max()  # four high points: window 3 still sees them, window 8 smooths them away
S = flat(5)
cases = [
    ("1 no large hill at all", [S, S, S], {}, [0, 1, 2]),
    ("2 every hill large and peak-shaped", [peak(50), peak(60)], {}, [0, 1]),
    ("3 every hill large and flat: nothing left", [flat(50), flat(60)], {}, []),
    ("4 flat hills first, in the middle and last", [flat(50), S, peak(50), flat(45), S, S, flat(70)], {}, [1, 2, 4, 5]),
    ("5 length 39 is not checked, length 40 is", [S, S, flat(39), flat(40)], {}, [0, 1, 2]),
    ("6 hill_check_large=20", [S, S, flat(20), peak(20)], {"hill_check_large": 20}, [0, 1, 3]),
    ("7 int32 bounds, float32 intensities", [S, flat(50), S, peak(50)], {"ptr_type": np.int32, "int_type": np.float32}, [0, 2, 3]),
    ("8 window=0", [S, peak(50), flat(50)], {"window": 0}, [0, 1]),
    ("9 window=8, four high points at the start", [S, late_start], {"window": 8}, [0, 1]),
    ("10 window wider than the hill: all smoothed flat", [S, peak(50)], {"window": 500}, [0, 1]),
    ("11 2,000 hills, every third one flat", [S, peak(45), flat(45)] * 667, {}, [i for i in range(2001) if i % 3 < 2]),
]
bad = 0
for name, hills, options, expected in cases:
    got = kept(hills, **options)
    bad += got != expected
    show = f"kept {got}, expected {expected}" if len(expected) < 20 else f"kept {len(got)} hills, expected {len(expected)}"
    print(f"{'ok  ' if got == expected else 'FAIL'} {name}: {show}")

pjit.set_threads(1)
one = kept(cases[-1][1])
pjit.set_threads(0)
print(f"{'ok  ' if one == cases[-1][3] else 'FAIL'} 12 the same 2,000 hills on one thread")
bad += one != cases[-1][3]

if len(sys.argv) > 1:
    from alpharaw.feature import finding
    from alpharaw.mzml import MzMLReader

    raw = MzMLReader()
    raw.import_raw(sys.argv[1])
    ms1 = raw.spectrum_df[raw.spectrum_df.ms_level == 1].reset_index(drop=True)  # find() uses every spectrum it is given
    rows = [np.arange(a, b) for a, b in zip(ms1.peak_start_idx, ms1.peak_stop_idx)]
    peak_df = raw.peak_df.iloc[np.concatenate(rows)].reset_index(drop=True)
    ms1["peak_stop_idx"] = np.cumsum([len(r) for r in rows])
    ms1["spec_idx"] = np.arange(len(ms1))
    print(f"real file: {len(ms1)} MS1 spectra of {len(raw.spectrum_df)}, {len(peak_df)} peaks")
    original = finding.filter_hills

    def spy(data, ptrs, intensity, hill_check_large, window):
        """Compare with a plain re-statement of the rule in the docstrings."""

        def smoothed(y):
            for how in (np.median, np.mean):
                for i in range(len(y)):
                    y[i] = how(y[max(0, i - window) : i + window + 1])
            return y

        flat_ones = set()
        for i, (a, b) in enumerate(zip(ptrs[:-1], ptrs[1:])):
            if b - a >= hill_check_large:
                y = intensity[data[a:b]]
                s = smoothed(y.copy())
                if not (y.max() / s[0] > 2 and y.max() / s[-1] > 2):
                    flat_ones.add(i)
        out = original(data, ptrs, intensity, hill_check_large=hill_check_large, window=window)
        first = {int(data[a]): i for i, a in enumerate(ptrs[:-1])}
        gone = set(range(len(ptrs) - 1)) - {first[int(out[0][a])] for a in out[1][:-1]}
        large = int((np.diff(ptrs) >= hill_check_large).sum())
        spy.line = f"{len(ptrs) - 1} hills, {large} large, {len(flat_ones)} should go, {len(gone)} went, {len(gone & flat_ones)} in common"
        spy.wrong = gone != flat_ones
        return out

    finding.filter_hills = spy
    for smoothing in (1, 0, 2, 3, 5):
        found = finding.find(ms1, peak_df, hill_smoothing=smoothing)
        bad += spy.wrong
        print(f"real file, hill_smoothing={smoothing}: {spy.line}; {len(found)} features")

print(f"alpharaw from {Path(alpharaw.__file__).parents[1]}")
sys.exit(bool(bad))
