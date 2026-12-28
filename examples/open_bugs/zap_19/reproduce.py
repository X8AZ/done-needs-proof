"""zap #19: which slices does ZAP blank in an AO cube that does not cover the whole notch filter region?

Exit 0 if every case is right, 1 if not. Needs zap; check_patch.py runs it with and without patch.diff.
A slice belongs to the region if it holds a wavelength of NOTCH_FILTER_RANGES: laxis > low - step and laxis <= high.
"""

import logging
import os
import sys
import tempfile
import zlib

import numpy as np
from astropy.io import fits

import zap
from zap.zap import NOTCH_FILTER_RANGES, Zap

logging.disable(logging.CRITICAL)
STEP = 1.25
rng = np.random.default_rng(1)
wrong = 0


def write(path, start, nl, size, mode="WFM-AO-N"):
    prim = fits.PrimaryHDU()
    prim.header["INSTRUME"] = "MUSE"
    prim.header["HIERARCH ESO INS MODE"] = mode
    data = fits.ImageHDU(rng.normal(0.0, 1.0, (nl, size, size)).astype(np.float32), name="DATA")
    data.header.update(CTYPE1="RA---TAN", CTYPE2="DEC--TAN", CTYPE3="AWAV", CUNIT1="deg", CUNIT2="deg",
                       CUNIT3="Angstrom", CRPIX1=1.0, CRPIX2=1.0, CRPIX3=1.0, CRVAL1=10.0, CRVAL2=-20.0, CRVAL3=start,
                       CD1_1=-5.55556e-05, CD2_2=5.55556e-05, CD3_3=STEP)
    fits.HDUList([prim, data]).writeto(path, overwrite=True)


def expected(start, nl, mode="WFM-AO-N"):
    if mode not in NOTCH_FILTER_RANGES:
        return []
    low, high = NOTCH_FILTER_RANGES[mode]
    wave = start + STEP * np.arange(nl)
    return np.flatnonzero((wave > low - STEP) & (wave <= high)).tolist()


def short(slices):
    return f"{len(slices)} slices" + (f" ({slices[0]} to {slices[-1]})" if slices else "")


with tempfile.TemporaryDirectory() as tmp:
    cube, out = os.path.join(tmp, "in.fits"), os.path.join(tmp, "out.fits")

    # Full runs of zap.process: which slices are all NaN in the output file?
    for name, start, nl, mode, cftype in [
        ("starts after the region, 7000 A (the report)", 7000.0, 1600, "WFM-AO-N", "median"),
        ("starts inside the region, 5900 A (the report)", 5900.0, 1600, "WFM-AO-N", "median"),
        ("starts after the region, cftype=fit", 7000.0, 1600, "WFM-AO-N", "fit"),
        ("starts inside the region, cftype=fit", 5900.0, 1600, "WFM-AO-N", "fit"),
        ("covers the region, 4750 A", 4750.0, 1600, "WFM-AO-N", "median"),
        ("ends inside the region, 5000 A", 5000.0, 700, "WFM-AO-N", "median"),
        ("ends before the region, 3000 A", 3000.0, 1600, "WFM-AO-N", "median"),
        ("no AO, 7000 A", 7000.0, 1600, "WFM-NOAO-N", "median"),
    ]:
        write(cube, start, nl, 10, mode)
        zap.process(cube, outcubefits=out, overwrite=True, ncpu=1, cftype=cftype)
        result = fits.getdata(out, 1)
        got = np.flatnonzero(np.isnan(result).all(axis=(1, 2))).tolist()
        want = expected(start, nl, mode)
        wrong += got != want
        print(f"{'ok  ' if got == want else 'FAIL'} {name}: blank {short(got)}, expected {short(want)}")
        print(f"checksum {zlib.crc32(result.tobytes()):08x} {name}")

    # 300 random cubes, only opened: which slices are set to zero?
    bad = 0
    for i in range(300):
        mode = list(NOTCH_FILTER_RANGES)[i % 3]
        start, nl = float(rng.uniform(4500, 9000)), int(rng.integers(20, 3000))
        write(cube, start, nl, 2, mode)
        got = np.flatnonzero((Zap(cube).cube == 0).all(axis=(1, 2))).tolist()
        bad += got != expected(start, nl, mode)
    wrong += bad
    print(f"{'FAIL' if bad else 'ok  '} random cubes in the three AO modes: {bad} of 300 wrong")

print("zap from", os.path.dirname(zap.__file__))
sys.exit(1 if wrong else 0)
