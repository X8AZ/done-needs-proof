"""yt-project/yt issue 5608: a field added to a profile after set_x_unit() lands in the wrong bins, or in none.

Fills each kind of profile twice, once untouched and once after changing the unit of an axis, and compares the
binned totals. Changing a display unit must not change them. Synthetic data, no download.
Run with any Python that has yt installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import yt
from yt.testing import fake_random_ds

yt.set_log_level("error")
GAS, MASS = ("gas", "temperature"), ("all", "particle_mass")
X, Y, Z = ("index", "x"), ("index", "y"), ("index", "z")
PX, PY = ("all", "particle_position_x"), ("all", "particle_position_y")

ds = fake_random_ds(16, fields=("density", "temperature"), units=("g/cm**3", "K"), particles=100)
ad = ds.all_data()

bad = 0
for label, axes, field, setter in (
    ("1D, set_x_unit", [X], GAS, "set_x_unit"),
    ("2D, set_y_unit", [X, Y], GAS, "set_y_unit"),
    ("3D, set_z_unit", [X, Y, Z], GAS, "set_z_unit"),
    ("2D particles, set_x_unit", [PX, PY], MASS, "set_x_unit"),
):
    total = {}
    for unit in (None, "km"):
        profile = yt.create_profile(ad, axes, [], n_bins=4, weight_field=None)
        if unit:
            getattr(profile, setter)(unit)
        profile.add_fields([field])
        total[unit] = float(profile[field].sum())
    ok = total["km"] == total[None]
    bad += not ok
    print(f"{'ok  ' if ok else 'FAIL'} {label}: total {total[None]:.2f} with no unit change, {total['km']:.2f} after 'km'")

print("yt from", yt.__file__)
sys.exit(1 if bad else 0)
