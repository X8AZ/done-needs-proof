"""zap #19: the reviewing agent's inputs, none of them in reproduce.py. Run it with: check_patch.py review_inputs.py

A section that holds nothing of the region must come out like the same data without the AO mode, a rule that does
not depend on the slice arithmetic. A section that starts inside must be blank in the region's slices only.
"""

import logging
import os
import sys
import tempfile

import numpy as np
from astropy.io import fits

import zap
from zap.zap import NOTCH_FILTER_RANGES

logging.disable(logging.CRITICAL)
NL, STEP = 700, 1.25
wrong = total = 0
tmp = tempfile.TemporaryDirectory()


def path(name):
    return os.path.join(tmp.name, name)


def write(name, start, mode="WFM-AO-N", nl=NL, crpix=1.0, seed=3, nans=()):
    data = np.random.default_rng(seed).normal(5.0, 1.0, (nl, 12, 12)).astype(np.float32)
    data[list(nans)] = np.nan
    hdul = fits.HDUList([fits.PrimaryHDU(), fits.ImageHDU(data, name="DATA")])
    hdul[0].header["INSTRUME"] = "MUSE"
    hdul[0].header["HIERARCH ESO INS MODE"] = mode
    hdul[1].header.update(CTYPE1="RA---TAN", CTYPE2="DEC--TAN", CTYPE3="AWAV", CUNIT1="deg", CUNIT2="deg",
                          CUNIT3="Angstrom", CRPIX1=1.0, CRPIX2=1.0, CRPIX3=crpix, CRVAL1=10.0, CRVAL2=-20.0,
                          CRVAL3=start, CD1_1=-5.5e-05, CD2_2=5.5e-05, CD3_3=STEP)
    hdul.writeto(path(name), overwrite=True)
    return path(name)


def run(cube, **kwargs):
    zap.process(cube, outcubefits=path("out.fits"), overwrite=True, **{"ncpu": 1, **kwargs})
    return fits.getdata(path("out.fits"), 1).copy()


def region(start, mode="WFM-AO-N", nl=NL, crpix=1.0):
    low, high = NOTCH_FILTER_RANGES[mode]
    wave = start + STEP * (np.arange(nl) + 1 - crpix)
    return np.flatnonzero((wave > low - STEP) & (wave <= high)).tolist()


def blank(cube):
    return np.flatnonzero(np.isnan(cube).all(axis=(1, 2))).tolist()


def report(ok, text):
    global wrong, total
    total += 1
    wrong += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {text}")


def past(name, start, mode="WFM-AO-N", crpix=1.0, nans=(), **kwargs):
    got = run(write("ao.fits", start, mode, crpix=crpix, nans=nans), **kwargs)
    want = run(write("noao.fits", start, "WFM-NOAO-N", crpix=crpix, nans=nans), **kwargs)
    keep = np.setdiff1d(np.arange(NL), blank(got) + blank(want))
    off = int((np.nanmax(np.abs(got[keep] - want[keep]), axis=(1, 2)) > 0.01).sum())
    lost = len(set(blank(got)) - set(blank(want)))
    same = "same bytes" if got.tobytes() == want.tobytes() else "not the same bytes"
    report(not lost and not off, f"past, {name}: {lost} slices lost, {off} others off by more than 0.01, {same}")


def inside(name, start, mode="WFM-AO-N", **kwargs):
    got, want = blank(run(write("ao.fits", start, mode), **kwargs)), region(start, mode)
    report(got == want, f"starts inside, {name}: {len(got)} slices blank, {len(want)} expected")


mask = np.zeros((12, 12), int)
mask[4:7, 4:7] = 1
fits.writeto(path("mask.fits"), mask)
masked = {"mask": path("mask.fits"), "cfwidthSP": 50}

past("NFM-AO-N 7000 A", 7000.0, "NFM-AO-N")
past("WFM-AO-E 6500 A", 6500.0, "WFM-AO-E")
past("6500 A, reference pixel 100", 6500.0 + 99 * STEP, crpix=100.0)
past("less than one slice after it, 5966.5 A", 5966.5)
past("one to two slices after it, 5967.3 A", 5967.3)
past("6500 A, three processes", 6500.0, ncpu=3)
past("6500 A, mask and two filter widths", 6500.0, **masked)
past("6500 A, ten all-NaN slices", 6500.0, nans=range(600, 610))
past("6500 A, SVD from another cube", 6500.0, extSVD=zap.SVDoutput(write("sky.fits", 6500.0, seed=9), ncpu=1))

inside("WFM-AO-E 5900 A", 5900.0, "WFM-AO-E")
inside("NFM-AO-N 6000 A", 6000.0, "NFM-AO-N")
inside("on its last wavelength, 5966 A", 5966.0)
inside("5900 A, three processes", 5900.0, ncpu=3)
inside("5900 A, mask and two filter widths", 5900.0, **masked)
inside("5900 A, SVD from another cube", 5900.0, extSVD=zap.SVDoutput(write("sky.fits", 5900.0, seed=9), ncpu=1))

run(write("ao.fits", 5900.0), skycubefits=path("sky_out.fits"))
got = blank(fits.getdata(path("sky_out.fits")))
report(got == region(5900.0), f"starts inside, 5900 A, sky cube: {len(got)} slices blank, 53 expected")
zobj = zap.process(write("ao.fits", 5900.0), interactive=True, ncpu=1)
zobj.reprocess(nevals=5)
got = blank(zobj.cleancube)
report(got == region(5900.0), f"starts inside, 5900 A, reprocess: {len(got)} slices blank, 53 expected")
got = run(write("ao.fits", 5900.0), cftype="none")
want = run(write("noao.fits", 5900.0, "WFM-NOAO-N", nans=region(5900.0)), cftype="none")
report(got.tobytes() == want.tobytes(), "starts inside, 5900 A, cftype=none: same bytes as no AO with those slices NaN")
zap.contsubfits(write("ao.fits", 5900.0), outfits=path("cont.fits"), ncpu=1)
got = np.flatnonzero((fits.getdata(path("cont.fits")) == 0).all(axis=(1, 2))).tolist()
report(got == region(5900.0)[:-1], f"starts inside, 5900 A, contsubfits: {len(got)} slices of zero continuum, "
       "52 expected (as for a full cube, the region's last slice is filtered with what follows)")

# Not graded: no slice of these cubes is outside the region, so there is nothing to clean.
for nl in (30, 60):
    try:
        text = f"runs, {len(blank(run(write('ao.fits', 5850.0, nl=nl))))} slices blank"
    except ValueError as error:
        text = f"ValueError: {str(error).splitlines()[0]}"
    print(f"info whole cube inside, 5850 A, {nl} slices: {text}")

print(f"{wrong} of {total} wrong")
print("zap from", os.path.dirname(zap.__file__))
tmp.cleanup()
sys.exit(1 if wrong else 0)
