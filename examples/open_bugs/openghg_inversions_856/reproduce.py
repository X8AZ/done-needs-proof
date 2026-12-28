"""openghg_inversions issue 856: registering the same coordinates twice fails when one of them holds a missing value.

Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import numpy as np
import pandas as pd
import xarray as xr

import openghg_inversions
from openghg_inversions.models.coords import CoordRegistry, add_model_data, registered_model

ok = True


def check(name, got, want):
    global ok
    ok &= got == want
    print(f"{'ok  ' if got == want else 'FAIL'} {name}: {got}")


def register_both(first, second):
    """Register one set of coordinates after the other and say what the second call did."""
    registry = CoordRegistry()
    registry.add(first, model_dims=("state",))
    try:
        registry.add(second, model_dims=("state",))
    except ValueError as error:
        return "refused, " + str(error).rsplit(": ", 1)[1].rstrip(".")
    return "accepted"


def score(values, dims="state"):
    return xr.Coordinates({"state": ["west", "east"], "quality_score": (dims, values)})


nan = np.nan

# 1. The same coordinates twice. The first line is the issue's example, the second its control.
check("same twice, 0.9 and nan", register_both(score([0.9, nan]), score([0.9, nan])), "accepted")
check("same twice, 0.9 and 0.8", register_both(score([0.9, 0.8]), score([0.9, 0.8])), "accepted")
times = np.array(["2020-01-01", "NaT"], dtype="datetime64[ns]")
check("same twice, a date and NaT", register_both(score(times), score(times.copy())), "accepted")
names = np.array(["MHD", None], dtype=object)
check("same twice, a name and None", register_both(score(names), score(names.copy())), "accepted")
names = np.array(["MHD", nan], dtype=object)
check("same twice, a name and nan", register_both(score(names), score(names.copy())), "accepted")
check("same twice, one nan for all states", register_both(score(nan, ()), score(nan, ())), "accepted")

# 2. The way a model does it: two arrays with the same coordinates.
array = xr.DataArray([1.0, 2.0], dims="state", coords=score([0.9, nan]))
with registered_model():
    add_model_data(array, "prior_mean")
    try:
        add_model_data(array, "sensitivity")
        got = "accepted"
    except ValueError as error:
        got = "refused, " + str(error).rsplit(": ", 1)[1].rstrip(".")
check("two arrays in one model, 0.9 and nan", got, "accepted")

# 3. Coordinates that really differ must still be refused.
differ = "refused, values differ"
check("0.9 nan, then nan 0.9", register_both(score([0.9, nan]), score([nan, 0.9])), differ)
check("0.9 nan, then 0.8 nan", register_both(score([0.9, nan]), score([0.8, nan])), differ)
check("0.9 nan, then 0.9 0.8", register_both(score([0.9, nan]), score([0.9, 0.8])), differ)
check("0.9 0.8, then 0.9 nan", register_both(score([0.9, 0.8]), score([0.9, nan])), differ)
check("one nan, then nan for each state", register_both(score(nan, ()), score([nan, nan])), "refused, shape mismatch")
longer = xr.Coordinates({"state": ["west", "east", "north"], "quality_score": ("state", [0.9, nan, nan])})
check("two states, then three", register_both(score([0.9, nan]), longer), "refused, length mismatch")

print("openghg_inversions from", openghg_inversions.__file__, "with pandas", pd.__version__, file=sys.stderr)
sys.exit(0 if ok else 1)
