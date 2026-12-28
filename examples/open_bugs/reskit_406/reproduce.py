"""The report's example, and the same grid with values that differ from column to column.

Exit 0 if every location gets the expected value. Needs reskit importable; see check_patch.py.
"""

import os
import sys
import tempfile

import geokit as gk
import numpy as np
import pandas as pd
import xarray as xr

import reskit
from reskit.weather import Era5Source, NCSource

print("reskit from", os.path.dirname(os.path.dirname(reskit.__file__)))
lons = np.arange(-180, 180, 0.25)  # the last column is 179.75
lats = np.arange(-90, 90.01, 0.25)
time = pd.date_range("2009-01-01", periods=2, freq="h")
folder = tempfile.mkdtemp()
wrong = 0


def check(label, get, expected):
    global wrong
    try:
        value = float(np.asarray(get()).ravel()[0])
        result, ok = f"{value:.4f}, expected {expected:.4f}", abs(value - expected) < 1e-3
    except Exception as error:
        result, ok = f"{type(error).__name__}: {str(error)[:60]}", False
    wrong += not ok
    print("ok   " if ok else "FAIL ", label, result)


# 1. the report: constant value 5, whole grid
field = np.full((2, lats.size, lons.size), 5.0, dtype="float32")
path = os.path.join(folder, "constant.nc")
xr.Dataset({"ws": (("time", "lat", "lon"), field)}, coords={"time": time, "lat": lats, "lon": lons}).to_netcdf(path)
source = NCSource(path, verbose=False)
source.load("ws")
for lon in [0.0, 179.875, -179.9]:
    check(f"report, lon={lon}:", lambda: source.get("ws", (lon, 54.0), interpolation="bilinear"), 5.0)

# 2. as the workflows do it: an ERA5 file cut to the placement. The value rises by 1 per column away from the date
# line, so interpolation has one right answer: the distance to the date line in columns.
ramp = np.broadcast_to((180 - np.abs(lons)) / 0.25, field.shape).astype("float32")
path = os.path.join(folder, "era5.nc")
xr.Dataset(
    {"blh": (("time", "latitude", "longitude"), ramp)}, coords={"time": time, "latitude": lats[::-1], "longitude": lons}
).to_netcdf(path)


def read(lon):
    era5 = Era5Source(path, bounds=gk.Extent(lon - 1e-5, 54.0, lon + 1e-5, 54.1, srs=4326), verbose=False)
    era5.load("blh")
    return era5.get("blh", (lon, 54.05), interpolation="bilinear")


for lon in [170.1, 179.8, 179.875, 179.99, -179.99, -179.6, -170.1]:
    check(f"Era5Source, lon={lon}:", lambda: read(lon), (180 - abs(lon)) / 0.25)

print(f"{wrong} of 10 wrong")
sys.exit(1 if wrong else 0)
