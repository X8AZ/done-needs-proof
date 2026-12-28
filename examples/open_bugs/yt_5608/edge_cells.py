"""The outermost cells after a unit change, with the memory-unsafe binning call guarded.

create_profile puts the outer bin edges one floating-point step outside the data, so any rounding of the edges can
push the outermost cells out. new_bin_profile1d has no bounds check: an index past the last bin is a write outside
the array. Here such a call is counted and skipped instead of made. Exit 0 = nothing differs, exit 1 = something does.
"""

import sys

import unyt

import yt
import yt.data_objects.profiles as profiles
from yt.testing import fake_random_ds

yt.set_log_level("error")
FIELD = ("gas", "temperature")
real = profiles.new_bin_profile1d
outside = 0


def guarded(bins, *args):
    global outside
    if bins.min() < 0 or bins.max() >= args[2].size:
        outside += 1
    else:
        real(bins, *args)


profiles.new_bin_profile1d = guarded

cases = wrong = 0
for size in (10, 16, 20):
    ds = fake_random_ds(size, fields=("density", "temperature"), units=("g/cm**3", "K"))
    ad = ds.all_data()
    for n_bins in (4, 5, 8):
        expected = yt.create_profile(ad, ("index", "x"), FIELD, n_bins=n_bins, weight_field=None)
        for unit in ("km", "m", "pc", "kpc", "inch", "mm", "AU", "um", "ft"):
            profile = yt.create_profile(ad, ("index", "x"), [], n_bins=n_bins, weight_field=None)
            profile.set_x_unit(unit)
            profile.add_fields([FIELD])
            cases += 1
            wrong += bool((profile[FIELD] != expected[FIELD]).any())

print(f"unyt {unyt.__version__}: {cases} unit changes, {wrong} with wrong totals, "
      f"{outside} would have written outside the array")
print("yt from", yt.__file__)
sys.exit(1 if wrong else 0)
