"""Inputs tried by the reviewer, a second agent that did not write the patch. Synthetic data, no download.

Part 1: a field added after a unit change must equal the same field with no unit change, bit for bit (values, weights,
used bins, standard deviation). Exit 0 = all equal, exit 1 = some differ.
Part 2: uses that worked before the patch and give other numbers after it. Printed, not part of the exit code.
Part 3: ProfilePlot.set_unit, then set_xlim() with no limits: a neighbouring fault the patch leaves alone. Printed.
A binning call that would write outside its result arrays is counted and skipped.
    uv run --no-project --python 3.13 --with yt==4.4.4 --with unyt==3.1.0 python check_patch.py review_inputs.py
"""

import copy
import sys

import numpy as np
import unyt

import yt
import yt.data_objects.profiles as profiles
from yt.testing import fake_amr_ds, fake_random_ds

yt.set_log_level("error")
T, D, M = ("gas", "temperature"), ("gas", "density"), ("gas", "mass")
X, Y, Z = (("index", ax) for ax in "xyz")
PX, PY, PZ = (("all", f"particle_position_{ax}") for ax in "xyz")
PM, PV = ("all", "particle_mass"), ("all", "particle_velocity_x")
outside = 0
keep = []  # a data object holds only a weak reference to its dataset, so the datasets are kept here


def guard(name, ndim):
    real = getattr(profiles, name)

    def call(*args):
        global outside
        shape = args[ndim + 2].shape
        if any(i.min() < 0 or i.max() >= n for i, n in zip(args[:ndim], shape)):
            outside += 1
        else:
            real(*args)

    setattr(profiles, name, call)


for n in (1, 2, 3):
    guard(f"new_bin_profile{n}d", n)


def make(size=16, **kwargs):
    keep.append(fake_random_ds(size, fields=("density", "temperature"), units=("g/cm**3", "K"), particles=200, **kwargs))
    return keep[-1]


def units(**change):
    def apply(profile):
        for ax, unit in change.items():
            getattr(profile, f"set_{ax}_unit")(unit)
        return profile

    return apply


def back_and_forth(profile):
    for unit in ("km", "pc", "cm"):
        profile.set_x_unit(unit)


def direct(profile):
    profile.x_bins.convert_to_units("km")


def profile_plot(profile):
    yt.ProfilePlot.from_profiles(profile).set_unit(X, "km")


def phase_plot(profile):
    yt.PhasePlot.from_profile(profile).set_unit(X, "km").set_unit(Y, "pc")


ds = make()
ad = ds.all_data()
keep.append(fake_amr_ds(fields=[D, T], units=["g/cm**3", "K"]))
amr = keep[-1].all_data()
big = make(length_unit=3.1e24)
mks = make(length_unit=3.1e24, unit_system="mks").all_data()
sphere = ds.sphere([0.5] * 3, (0.4, "code_length"))
edges = ds.arr(np.linspace(0, 1, 6), "cm")

cases = [  # label, data, bin fields, fields present before the change, field added after it, change, options
    ("cm to km, to pc, back to cm", ad, [X], [], T, back_and_forth, {"n_bins": 7, "weight_field": None}),
    ("x_bins converted by the caller", ad, [X], [], T, direct, {"n_bins": 7, "weight_field": None}),
    ("log density bins, Msun/kpc**3", ad, [D], [], T, units(x="Msun/kpc**3"), {"n_bins": 9, "weight_field": M}),
    ("override_bins", ad, [X], [], T, units(x="km"), {"override_bins": {X: edges}, "weight_field": M}),
    ("extrema that leave cells out", ad, [X], [], T, units(x="pc"), {"extrema": {X: (0.2, 0.7)}, "weight_field": None}),
    ("sphere, radius bins", sphere, [("index", "radius")], [], T, units(x="AU"), {"n_bins": 6, "weight_field": M}),
    ("eight grids, 3D", make(nprocs=8).all_data(), [X, Y, Z], [], T, units(x="km", z="ft"), {"n_bins": 4, "weight_field": M}),
    ("refined grids, 2D", amr, [X, Y], [], T, units(x="km", y="ft"), {"n_bins": 4, "weight_field": None}),
    ("code_length, 3.1e24 cm box", big.all_data(), [X], [], T, units(x="code_length"), {"n_bins": 6, "weight_field": None}),
    ("mks unit system, 2D", mks, [D, X], [], T, units(x="Msun/kpc**3", y="kpc"), {"n_bins": 6, "weight_field": M}),
    ("weighted cloud-in-cell particles", ad, [PX, PY], [], PV, units(x="km", y="pc"), {"n_bins": 6, "weight_field": PM, "deposition": "cic"}),
    ("particles, 1D", ad, [PX], [], PM, units(x="km"), {"n_bins": 6, "weight_field": None}),
    ("particles, 3D", ad, [PX, PY, PZ], [], PM, units(y="km"), {"n_bins": 6, "weight_field": None}),
    ("ProfilePlot.set_unit", ad, [X], [D], T, profile_plot, {"n_bins": 5, "weight_field": M}),
    ("PhasePlot.set_unit", ad, [X, Y], [D], T, phase_plot, {"n_bins": 5, "weight_field": M}),
]
wrong = 0


def compare(label, expected, got, field):
    global wrong
    same = (
        np.array_equal(expected[field].v, got[field].v)
        and np.array_equal(expected.used, got.used)
        and np.array_equal(np.asarray(expected.weight), np.asarray(got.weight))
    )
    if expected.standard_deviation is not None:
        same &= np.array_equal(expected.standard_deviation[field].v, got.standard_deviation[field].v)
    wrong += not same
    print(f"{'ok  ' if same else 'FAIL'} {label}: {expected[field].v.sum():.6g} without, {got[field].v.sum():.6g} with")


for label, data, axes, first, field, change, options in cases:
    expected = yt.create_profile(data, axes, field, **options)
    got = yt.create_profile(data, axes, first, **options)
    change(got)
    got.add_fields([field])
    compare(label, expected, got, field)

options = {"n_bins": 5, "weight_field": M}
got = yt.create_profile(ad, [X, Y], D, units={X: "km", Y: "inch"}, **options)
got.add_fields([T])
compare("units= given to create_profile", yt.create_profile(ad, [X, Y], T, **options), got, T)

got = copy.copy(units(x="km")(yt.create_profile(ad, [X], [], **options)))
got.add_fields([T])
compare("copy of a changed profile", yt.create_profile(ad, [X], T, **options), got, T)

plain = np.linspace(0, 1, 6)
expected, got = (profiles.Profile1D(ad, X, 5, 0, 1, False, override_bins_x=plain.copy()) for _ in range(2))
got.set_x_unit("km")
expected.add_fields([T])
got.add_fields([T])
compare("Profile1D with plain array edges", expected, got, T)

print(f"part 1, unyt {unyt.__version__}: {len(cases) + 3} inputs, {wrong} wrong, {outside} calls outside the array")

two = {"n_bins": 2, "weight_field": None}
custom = ds.arr([0, 0.25, 1], "cm")


class Custom(profiles.Profile1D):
    def __init__(self, data):
        super().__init__(data, X, 2, 0, 1, False)
        self.x_bins = custom.copy()


assigned = yt.create_profile(ad, X, [], **two)
assigned.x_bins = custom.copy()
edited = yt.create_profile(ad, X, [], **two)
edited.x_bins[1] = custom[1]
metres = make()
metres.add_field(
    ("gas", "pos"), function=lambda field, data: 1.0 * data[X], units="cm", output_units="m", sampling_type="cell", take_log=False
)
untouched, other = (
    yt.create_profile(metres.all_data(), ("gas", "pos"), [], extrema={("gas", "pos"): (-0.001, 0.011)}, **two)
    for _ in range(2)
)
other.set_x_unit("m")
for label, profile in (
    ("edge assigned at 0.25", assigned),
    ("edge edited in place to 0.25", edited),
    ("subclass sets edge 0.25", Custom(ad)),
    ("bin field in cm with output_units m, no unit change", untouched),
    ("the same after set_x_unit('m')", other),
):
    profile.add_fields([T])
    print(f"part 2, {label}: {profile[T].v.round(2).tolist()}")

changed = tried = 0
for size in (10, 16, 20):
    data = make(size).all_data()
    for n_bins in (4, 5, 8):
        expected = yt.create_profile(data, X, T, n_bins=n_bins, weight_field=None)
        for unit in ("km", "m", "pc", "kpc", "inch", "mm", "AU", "um", "ft"):
            plot = yt.ProfilePlot.from_profiles(yt.create_profile(data, X, T, n_bins=n_bins, weight_field=None))
            plot.set_unit(X, unit).set_xlim()
            tried += 1
            changed += bool((plot.profiles[0][T].v != expected[T].v).any())
print(f"part 3, set_unit then set_xlim(): {changed} of {tried} changed the totals")

print("yt from", yt.__file__)
sys.exit(1 if wrong else 0)
