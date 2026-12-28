"""The reviewer's inputs: register coordinates more than once, with the code as installed and with patch.diff.

Run it in the same environment as check_patch.py. Exit 0 = every answer with the patch is the expected one.
"""

import importlib.util
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import cftime
import numpy as np
import pandas as pd
import xarray as xr

from openghg_inversions.models import coords as old_module

warnings.simplefilter("ignore")
with tempfile.TemporaryDirectory() as tmp:
    target = Path(tmp, "openghg_inversions", "models", "coords.py")
    target.parent.mkdir(parents=True)
    shutil.copy(old_module.__file__, target)
    patch = Path(__file__).resolve().with_name("patch.diff")
    subprocess.run(["git", "apply", "--include=openghg_inversions/*", str(patch)], cwd=tmp, check=True)
    spec = importlib.util.spec_from_file_location("patched_coords", target)
    new_module = importlib.util.module_from_spec(spec)
    sys.modules["patched_coords"] = new_module
    spec.loader.exec_module(new_module)

nan = np.nan


def objects(*items):
    array = np.empty(len(items), dtype=object)
    array[:] = items
    return array


def aux(values, dims="n"):
    return xr.Coordinates({"score": (dims, values)})


def stacked(sites, times):
    index = pd.MultiIndex.from_arrays([sites, pd.to_datetime(times)], names=["site", "time"])
    return xr.Coordinates.from_pandas_multiindex(index, "n")


def register(module, all_coords, dims):
    registry = module.CoordRegistry()
    try:
        for coords in all_coords:
            registry.add(coords, model_dims=dims)
    except ValueError:
        return "refused"
    return "accepted"


def in_model(module, function, *arrays):
    """Put arrays in one model through the project's own functions; function gets the module, an array and its number."""
    try:
        with module.registered_model():
            for number, array in enumerate(arrays):
                function(module, array, number)
    except ValueError:
        return "refused"
    return "accepted"


def as_data(module, array, number):
    module.add_model_data(array, f"data_{number}")


def as_component(module, array, number):
    module.add_component_data(array, f"component_{number}", "flux")


def from_netcdf(array):
    with tempfile.TemporaryDirectory() as folder:
        array.to_netcdf(Path(folder, "a.nc"))
        return xr.load_dataarray(Path(folder, "a.nc"))


table = xr.DataArray([[1, nan], [nan, 2], [3, 4]], dims=("n", "m")).rename("score")
lazy = xr.DataArray(np.ones((3, 2)), dims=("n", "m"), coords={"score": table}).chunk(2)
records = np.array([(1, 2.0), (3, 4.0)], dtype=[("a", "i4"), ("b", "f8")])
text = np.dtypes.StringDType(na_object=nan)
noleap = cftime.DatetimeNoLeap
sites = ["MHD", "MHD", "TAC"]
Int64 = pd.Int64Dtype()
heights = xr.DataArray(
    [1.0, 2.0, 3.0],
    dims="nmeasure",
    coords={"height": ("nmeasure", [10, nan, 30]), "time": ("nmeasure", np.array(["2020", "NaT", "2021"], "M8[ns]"))},
    name="heights",
)
flux = xr.DataArray(np.ones((2, 2)), dims=("nmeasure", "state"), coords={"score": ("state", [1, nan])})
big = np.random.default_rng(0).random((200, 300))
big[big < 0.1] = nan
big_changed = big.copy()
big_changed[np.isfinite(big).nonzero()[0][0], np.isfinite(big).nonzero()[1][0]] = 5

cases = [
    ("stacked site and time, NaT in time", "accepted", stacked(sites, ["2020", "2021", None]), stacked(sites, ["2020", "2021", None])),
    ("stacked site and time, NaT moved", "refused", stacked(sites, ["2020", "2021", None]), stacked(sites, ["2020", None, "2021"])),
    ("two-dimensional, three times", "accepted", aux(table.data, table.dims), aux(table.data, table.dims), aux(table.data, table.dims)),
    ("two-dimensional, dimensions swapped", "refused", aux(table.data[:2], ("n", "m")), aux(table.data[:2], ("m", "n"))),
    ("lazy (dask), then loaded", "accepted", lazy.coords, lazy.compute().coords),
    ("60,000 values, a tenth missing", "accepted", aux(big, ("n", "m")), aux(big.copy(), ("n", "m"))),
    ("60,000 values, one changed", "refused", aux(big, ("n", "m")), aux(big_changed, ("n", "m"))),
    ("variable-width text with nan", "accepted", aux(np.array(["a", nan], text)), aux(np.array(["a", nan], text))),
    ("variable-width text, nan moved", "refused", aux(np.array(["a", nan], text)), aux(np.array([nan, "a"], text))),
    ("cftime date and nan", "accepted", aux(objects(noleap(2020, 1, 1), nan)), aux(objects(noleap(2020, 1, 1), nan))),
    ("cftime date changed, nan kept", "refused", aux(objects(noleap(2020, 1, 1), nan)), aux(objects(noleap(2020, 1, 2), nan))),
    ("infinity and nan", "accepted", aux([np.inf, nan]), aux([np.inf, nan])),
    ("infinity, then nan", "refused", aux([np.inf, 1.0]), aux([nan, 1.0])),
    ("infinity, then minus infinity", "refused", aux([np.inf, nan]), aux([-np.inf, nan])),
    ("shared text, then shared nan", "refused", aux("co2", ()), aux(nan, ())),
    ("records (structured array)", "accepted", aux(records), aux(records.copy())),
    ("records, one changed", "refused", aux(records), aux(records[::-1].copy())),
    ("categories with one missing", "accepted", aux(pd.Categorical(["a", None])), aux(pd.Categorical(["a", None]))),
    ("nullable integers", "accepted", aux(pd.array([1, None], Int64)), aux(pd.array([1, None], Int64))),
    ("nullable integers, one changed", "refused", aux(pd.array([1, None], Int64)), aux(pd.array([2, None], Int64))),
    ("the word nan, then nan", "refused", aux(objects("a", "nan")), aux(objects("a", nan))),
    ("all nan, then all zero", "refused", aux([nan, nan]), aux([0.0, 0.0])),
    # Accepted by design, and listed in NOTE.md for the maintainer to decide.
    ("shared None, then shared nan", "accepted", aux(None, ()), aux(nan, ())),
    ("only missing dates, then only missing numbers", "accepted", aux(np.array(["NaT"], "M8[ns]")), aux([nan])),
    ("complex, nan in one part, other part changed", "accepted", aux([complex(nan, 1)]), aux([complex(nan, 2)])),
    ("dimension labels as a plain array with nan", "accepted", {"n": np.array([0, nan])}, {"n": np.array([0, nan])}),
]

model_cases = [
    ("in a model: an array and its copy read from netCDF", "accepted", as_data, heights, from_netcdf(heights)),
    ("in a model: two parts of one component", "accepted", as_component, flux, flux.copy()),
    ("in a model: two parts, nan moved", "refused", as_component, flux, flux.assign_coords(score=("state", [nan, 1]))),
]

runs = [(name, want, lambda m, c=c: register(m, c, ("n", "m"))) for name, want, *c in cases]
runs += [(name, want, lambda m, f=f, a=a: in_model(m, f, *a)) for name, want, f, *a in model_cases]
wrong, before_wrong = 0, 0
for name, want, run in runs:
    old, new = run(old_module), run(new_module)
    wrong += new != want
    before_wrong += old != want
    print(f"{'ok  ' if new == want else 'FAIL'} {name}: {new} (before: {old})")
print(f"inputs: {len(runs)}, not as expected before: {before_wrong}, with the patch: {wrong}")
sys.exit(1 if wrong else 0)
