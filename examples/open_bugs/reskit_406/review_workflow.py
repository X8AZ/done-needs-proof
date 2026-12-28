"""A wind simulation on the project's own ERA5 test values, at home and with the same values turned to the date line.

The small test region is repeated round a global grid, so this is real data but not real weather at the date line.
Run with RESKit importable: python review_workflow.py PATH/reskit/data/test_cache/data/reskit-test-data/era5
"""

import sys, os, tempfile, numpy as np, pandas as pd, xarray as xr, warnings

warnings.simplefilter("ignore")
import reskit
from reskit.wind import WindWorkflowManager

F = sys.argv[1]
tmp = tempfile.mkdtemp()
names = [
    "100m_u_component_of_wind",
    "100m_v_component_of_wind",
    "100m_wind_speed.processed",
    "surface_pressure",
    "2m_temperature",
    "boundary_layer_height",
]
lon = np.arange(-180, 180, 0.25)


def build(shift):  # value of fixture column i goes to global columns; shift in columns
    d = f"{tmp}/g{shift}"
    os.makedirs(d)
    for n in names:
        ds = xr.open_dataset(f"{F}/{n}.nc").isel({}).load()
        ds = ds.isel({ds[list(ds.data_vars)[0]].dims[0]: slice(0, 48)})
        L = ds.longitude.values
        k = np.round((lon - L[0]) / 0.25).astype(int) - shift
        k = (k + 720) % 1440 - 720
        g = ds.isel(longitude=k % L.size)
        g = g.assign_coords(longitude=lon)
        # only same pattern locally: outside the fixture's own width it repeats
        g.to_netcdf(f"{d}/{n}.nc")
    return d, L, ds.latitude.values


def run(d, lo, la):
    p = pd.DataFrame(dict(lon=lo, lat=la, hub_height=140, capacity=4000, rotor_diam=136))
    m = WindWorkflowManager(p, synthetic_power_curve_cut_out=25, synthetic_power_curve_rounding=1)
    m.read(
        variables=["elevated_wind_speed", "surface_pressure", "surface_air_temperature", "boundary_layer_height"],
        source_type="ERA5",
        source=d,
        set_time_index=True,
        verbose=False,
        spatial_interpolation_mode="bilinear",
    )
    m.apply_air_density_correction_to_wind_speeds()
    m.convolute_power_curves(scaling=0.01, base=0)
    m.simulate()
    return np.asarray(m.to_xarray()["capacity_factor"].transpose("time", "location"))


d0, L, la = build(0)
mid = L[L.size // 2]
print("fixture lon", L[0], L[-1], L.size, "lat", la[0], la[-1])
off = np.array([-0.31, -0.1, 0.05, 0.13, 0.4])
lat = la.mean() + 0.03 * np.arange(5)
home = run(d0, mid + off, lat)
s = int(round((180 - mid) / 0.25))
d1, _, _ = build(s)
x = mid + off + s * 0.25
x = (x + 180) % 360 - 180
print("placements", x)
for name, sel in (("each alone", None), ("all", slice(None))):
    try:
        r = np.hstack([run(d1, [x[i]], [lat[i]]) for i in range(5)]) if sel is None else run(d1, x, lat)
        print(name, "max diff", np.nanmax(abs(r - home)), "mean cf", np.nanmean(home), "nan", np.isnan(r).sum())
    except Exception as e:
        print(name, type(e).__name__, str(e)[:300])
