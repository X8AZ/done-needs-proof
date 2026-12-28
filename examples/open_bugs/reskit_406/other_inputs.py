"""Random column values read near the date line, for each source, whole or cut to the placements.

Bilinear values are compared with a separate calculation, nearest values with the closest column(s); cubic values are
only checked to be finite. Exit 0 if all are right. Run with: python check_patch.py other_inputs.py
"""

import os, tempfile, warnings, numpy as np, pandas as pd, xarray as xr, geokit as gk

warnings.simplefilter("ignore")
import reskit as rk
from reskit.weather import NCSource, Era5Source, MerraSource, Era5ZarrSource

print("reskit from", os.path.dirname(os.path.dirname(rk.__file__)))
tmp = tempfile.mkdtemp()
T = pd.date_range("2009-01-01", periods=3, freq="h")


def mk(kind, step, latstep, lon0, n=None, desc=False):
    n = n or round(360 / step)
    lon = lon0 + step * np.arange(n)
    lat = np.arange(40, 60 + 1e-9, latstep)
    if desc:
        lat = lat[::-1]
    # piecewise linear in cell units: random column values
    rng = np.random.default_rng(1)
    col = rng.random((3, lat.size, round(360 / step))) * 10
    k = np.round((lon + 180) / step).astype(int) % round(360 / step)
    return lon, lat, col, col[:, :, k].astype("float32")


def expect(col, lat, step, lo, la, desc):
    c = col.astype("float32")[:, ::-1] if desc else col.astype("float32")
    L = np.sort(lat)
    n = c.shape[2]
    x = ((lo + 180) / step) % n
    i = int(np.floor(x))
    f = x - i
    y = (la - L[0]) / (L[1] - L[0])
    j = int(np.floor(y))
    g = y - j
    g_ = lambda jj, ii: c[:, jj, ii % n]
    return (
        (1 - f) * (1 - g) * g_(j, i)
        + f * (1 - g) * g_(j, i + 1)
        + (1 - f) * g * g_(j + 1, i)
        + f * g * g_(j + 1, i + 1)
    )


sets = [
    [179.875],
    [179.6],
    [180.0],
    [-180.0],
    [-179.9],
    [-179.99],
    [-179.71, -176.1],
    [179.99, 179.76],
    [-179.99, 179.99],
    [0.1],
    [-0.1, 0.1],
    [179.3, 178.2],
    [-179.99, 0.3, 179.99],
    [90.1, -90.1],
    [-180.0, 180.0],
]
bad = tot = silent = 0
for name, cls, step, ls, lon0, extra, desc in [
    ("nc", NCSource, 0.25, 0.25, -180, 0, False),
    ("nc1441", NCSource, 0.25, 0.25, -180, 1, False),
    ("era5", Era5Source, 0.25, 0.25, -180, 0, True),
    ("merra", MerraSource, 0.625, 0.5, -180, 0, False),
    ("zarr180", Era5ZarrSource, 0.25, 0.25, -180, 0, True),
    ("zarr360", Era5ZarrSource, 0.25, 0.25, 0, 0, True),
]:
    n = round(360 / step) + extra
    lon, lat, col, v = mk(name, step, ls, lon0, n, desc)
    ln, la = ("latitude", "longitude") if name[:2] in ("er", "za") else ("lat", "lon")
    ds = xr.Dataset({"blh": (("time", ln, la), v)}, coords={"time": T, ln: lat, la: lon})
    if cls is Era5ZarrSource:
        src = os.path.join(tmp, name + ".zarr")
        ds.to_zarr(src, encoding={"blh": {"chunks": (3, 20, 60)}})
    else:
        src = os.path.join(tmp, name + ".nc")
        ds.to_netcdf(src)
    for S in sets:
        locs = gk.LocationSet([(l, 50.13) for l in S])
        for bounded in (False, True) if cls is not NCSource else (False,):
            kw = {}
            if bounded:
                kw["bounds"] = gk.Extent(min(S) - 1e-5, 50.12, max(S) + 1e-5, 50.14, srs=4326)
            for mode in ("near", "bilinear", "cubic"):
                tot += 1
                try:
                    s = cls(src, verbose=False, **kw)
                    s.load("blh")
                    out = s.get("blh", locs, interpolation=mode, force_as_data_frame=True).values
                    if mode == "bilinear":
                        e = np.stack([expect(col, lat, step, l, 50.13, desc) for l in S], 1)
                        ok = np.allclose(out, e, atol=1e-4)
                    elif mode == "near":
                        e = []
                        L = np.sort(lat)
                        c = col[:, ::-1] if desc else col
                        j = int(np.argmin(abs(L - 50.13)))
                        ok = all(
                            min(
                                abs(out[:, q] - c[:, j, int(k) % c.shape[2]]).max()
                                for k in ({np.floor((l + 180) / step + 0.5), np.ceil((l + 180) / step - 0.5)})
                            )
                            < 1e-4
                            for q, l in enumerate(S)
                        )
                    else:
                        ok = np.isfinite(out).all()
                    msg = "" if ok else "WRONG VALUE"
                except Exception as ex:
                    ok = False
                    msg = type(ex).__name__ + " " + str(ex)[:90]
                if not ok:
                    bad += 1
                    silent += msg == "WRONG VALUE"
                    print("FAIL", name, S, "bounded" if bounded else "full", mode, msg)
print(
    f"{bad} of {tot} reads wrong: {bad - silent} stopped with an error, {silent} gave a wrong value and are silently wrong"
)
raise SystemExit(bad > 0)
