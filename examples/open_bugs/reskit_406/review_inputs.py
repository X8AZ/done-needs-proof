"""Extra reads tried by a reviewer: other grids, and bounds written in other ways. Run: python check_patch.py review_inputs.py

The value is the distance to the 180 degree meridian, so every bilinear read has one right answer.
Reads that must be refused (outside a regional grid) count as right when they raise ResError.
"""

import os, tempfile, warnings, geokit as gk, numpy as np, pandas as pd, xarray as xr

warnings.simplefilter("ignore")
import reskit
from reskit.util import ResError
from reskit.weather import Era5Source, Era5ZarrSource, MerraSource, NCSource

print("reskit from", os.path.dirname(os.path.dirname(reskit.__file__)))
TIME = pd.date_range("2009-01-01", periods=2, freq="h")
LAT = np.arange(48, 60, 0.5)
G180, G360 = np.arange(-180, 180, 0.25), np.arange(0, 360, 0.25)
folder, wrong, total = tempfile.mkdtemp(), 0, 0


def distance(lon):
    return 180 - np.abs((np.asarray(lon) + 180) % 360 - 180)


def read(cls, grid, lons, bounds=None, wave=False):
    y, x = ("latitude", "longitude") if cls in (Era5Source, Era5ZarrSource) else ("lat", "lon")
    lat = LAT[::-1] if y == "latitude" else LAT
    column = 100 * np.sin(np.radians(grid)) if wave else distance(grid)
    values = np.broadcast_to(column, (2, lat.size, len(grid))).astype("float32")
    data = xr.Dataset({"blh": (("time", y, x), values)}, coords={"time": TIME, y: lat, x: grid})
    options = {} if bounds is None else {"bounds": gk.Extent(bounds[0], 54.0, bounds[1], 54.2, srs=4326)}
    if cls is not Era5ZarrSource:
        path = os.path.join(folder, f"{total}.nc")
        data.to_netcdf(path)
        data = path
    source = cls(data, verbose=False, **options)
    source.load("blh")
    if source.data["blh"].shape[2] != len(source.lons):
        raise ValueError(f"{source.data['blh'].shape[2]} columns read for {len(source.lons)} longitudes")
    locations = gk.LocationSet([(lon, 54.1) for lon in lons])
    return source.get("blh", locations, interpolation="bilinear", force_as_data_frame=True).values[0]


def check(label, expected, *args, **options):
    global wrong, total
    total += 1
    try:
        got = read(*args, **options)
        ok = expected is not ResError and np.allclose(got, expected, atol=2e-3)
        got = np.round(got, 3)[:4]
    except Exception as error:
        ok, got = expected is type(error), f"{type(error).__name__}: {str(error)[:70]}"
    wrong += not ok
    print("ok   " if ok else "FAIL ", label, got)


for lons in ([179.9, -179.9, 0.1], [-0.1, 0.1, -90.1]):
    check(f"0 to 360 netCDF, whole {lons}", distance(lons), NCSource, G360, lons)
check("0 to 360 netCDF at Greenwich", 100 * np.sin(np.radians([-0.1, 0.1])), NCSource, G360, [-0.1, 0.1], wave=True)
check("cell-centred columns, -179.875 to 179.875", [0.375, 0.375], NCSource, G180 + 0.125, [179.625, -179.625])
check("cell-centred, on the line", [0.125, 0.125], NCSource, G180 + 0.125, [180.0, -180.0])
check("MERRA", [0.4, 0.2], MerraSource, np.arange(-180, 180, 0.625), [179.6, -179.8])
check("0.1 degree float32", [0.03, 0.03], NCSource, np.arange(-1800, 1800).astype("f4") / 10, [179.97, -179.97])
check("2.5 degrees", [179.0, 1.0], NCSource, np.arange(0, 360, 2.5), [-1.0, 179.0])
check("3000 locations round the globe", distance(np.linspace(-180, 180, 3000)), NCSource, G180, np.linspace(-180, 180, 3000))
check("regional 170 to 190", [0.1, 0.1], NCSource, np.arange(170, 190, 0.25), [-179.9, 179.9])
check("regional -20 to 40", [169.9], NCSource, np.arange(-20, 40, 0.25), [10.1])
check("regional -20 to 40, outside", ResError, NCSource, np.arange(-20, 40, 0.25), [41.0])
check("regional 100 to 179.75, outside", ResError, NCSource, np.arange(100, 180, 0.25), [179.9])
check("two columns missing: not global", ResError, NCSource, G180[:-2], [179.8])
for cls, grid, name in (
    (Era5Source, G180, "netCDF -180"),
    (Era5ZarrSource, G180, "Zarr -180"),
    (Era5ZarrSource, G360, "Zarr 0"),
):
    for bounds, lons in (
        ((181, 183), [-178.1]),
        ((182, 185), [-176.9]),
        ((179.9, 180.6), [179.95, -179.5]),
        ((-181, -179), [179.5, -179.5]),
        ((-180, 180), [-179.9, 0.1, 179.9]),
        ((-1, 1), [-0.4, 0.3]),
        ((359, 361), [0.3, -0.3]),
        ((-10, -5), [-7.1]),
        ((170, 180), [179.95]),
    ):
        check(f"{name}, bounds {bounds}", distance(lons), cls, grid, lons, bounds)
print(f"{wrong} of {total} wrong")
raise SystemExit(wrong > 0)
