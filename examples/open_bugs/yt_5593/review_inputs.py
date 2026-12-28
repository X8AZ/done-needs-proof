"""Inputs added by the second agent for yt-project/yt issue 5593. Exit 0 = all as expected, exit 1 = not.

None of them is in the report or in other_inputs.py. The reference is numpy.histogram2d, or yt's own Profile2D, which
does the same job as "ngp". Needs h5py as well:
    uv run --no-project --python 3.13 --with yt==4.4.4 --with unyt==3.1.0 --with h5py python check_patch.py review_inputs.py
"""

import os
import sys
import tempfile
from collections import Counter

import h5py
import numpy as np
import yt
from yt.data_objects.profiles import ParticleProfile, Profile2D, ProfileFieldAccumulator
from yt.testing import fake_random_ds

yt.set_log_level("error")
np.seterr(all="ignore")
rng = np.random.default_rng(55930)
X, Y, Z, VX, VY, M = (("all", f"particle_{s}") for s in ("position_x", "position_y", "position_z", "velocity_x", "velocity_y", "mass"))
FULL = {X: (0.0, 1.0), Y: (0.0, 1.0)}
LINEAR = {X: False, Y: False}
bad = Counter()
keep_alive = []  # yt objects hold only a weak reference to their dataset


def dataset(n=3000, unit_system="cgs", **fields):
    data = {f: rng.random(n) for f in (X, Y, Z, M)}
    data.update({VX: rng.normal(size=n), VY: 5 + rng.normal(size=n)})
    data.update({("all", f"particle_{k}"): v for k, v in fields.items()})
    keep_alive.append(yt.load_particles(data, bbox=np.array([[0.0, 1.0]] * 3), unit_system=unit_system))
    return keep_alive[-1]


def make(source, fields, **kw):
    kw = {"n_bins": 6, "extrema": FULL, "logs": LINEAR, "weight_field": M, "deposition": "ngp"} | kw
    return yt.create_profile(source, [X, Y], fields, **kw)


def numpy_profile(source, field, p):
    """Weight, mean and standard deviation of each bin, the deviations taken from the bin's own mean."""
    x, y, w, v = (source[f].to(u).d for f, u in ((X, p.x_bins.units), (Y, p.y_bins.units), (M, p.weight.units), (field, p[field].units)))
    bins = [p.x_bins.d, p.y_bins.d]
    keep = (x > bins[0][0]) & (x < bins[0][-1]) & (y > bins[1][0]) & (y < bins[1][-1])
    x, y, w, v = (a[keep] for a in (x, y, w, v))
    weight = np.histogram2d(x, y, bins, weights=w)[0]
    mean = np.divide(np.histogram2d(x, y, bins, weights=w * v)[0], weight, out=np.zeros_like(weight), where=weight != 0)
    dev = v - mean[np.digitize(x, bins[0]) - 1, np.digitize(y, bins[1]) - 1]
    var = np.divide(np.histogram2d(x, y, bins, weights=w * dev**2)[0], weight, out=np.zeros_like(weight), where=weight != 0)
    return weight, mean, np.sqrt(var)


def check(label, pairs):
    """pairs: (name, got, expected, scale). Passes if every difference is below 1e-7 of the scale; NaN only where expected."""
    wrong = []
    for name, got, expected, scale in pairs:
        got, expected = np.asarray(got, "f8"), np.asarray(expected, "f8")
        if not np.allclose(got, expected, rtol=0, atol=1e-7 * scale, equal_nan=True):
            wrong += [name] * (name not in wrong)
    bad.update(["wrong" if wrong else "right"])
    print(f"FAIL {label}: wrong in {', '.join(wrong)}" if wrong else f"ok   {label}")


def against_numpy(source, fields, p):
    for f in fields:
        w, mean, std = numpy_profile(source, f, p)
        name = f[1].removeprefix("particle_")
        scale = max(np.abs(mean).max(), std.max())
        yield "weight", p.weight, w, w.max()
        yield name + " mean", p[f], mean, scale
        yield name + " spread", p.standard_deviation[f], std, scale


ad = dataset().all_data()

# 1 to 3: which bins and which particles
p = make(ad, [VX, VY], extrema={X: (0.2, 0.55), Y: (0.4, 0.9)})
check("1  most particles outside the bins", against_numpy(ad, [VX, VY], p))

p = make(ad, [VX, VY], extrema={X: (1e-3, 1.0), Y: (1e-3, 1.0)}, logs={X: True, Y: True})
check("2  logarithmic bins", against_numpy(ad, [VX, VY], p))

few = dataset(n=5).all_data()
p = make(few, [VX, VY], n_bins=40)
check("3  at most one particle per bin, so no spread", against_numpy(few, [VX, VY], p))

# 4 to 7: which fields
p, q = make(ad, [VX, VY]), make(ad, [VY, VX])
check(
    "4  the order of the fields does not matter",
    [("mean", p[f], q[f], 1) for f in (VX, VY)]
    + [("spread", p.standard_deviation[f], q.standard_deviation[f], 1) for f in (VX, VY)]
    + list(against_numpy(ad, [VX, VY], p)),
)

p = make(ad, [M, X, VY])
check("5  the weight and a bin axis are profiled themselves", against_numpy(ad, [M, X, VY], p))

p = make(ad, [VX])
p.add_fields([VY])
p.add_fields([Z, M])
check("6  fields added to one profile in three calls", against_numpy(ad, [VX, VY, Z, M], p))

v = rng.normal(size=3000)
v[7] = np.nan
hole = dataset(velocity_y=v).all_data()
p, h = make(hole, [VX, VY]), Profile2D(hole, X, 6, 0, 1, False, Y, 6, 0, 1, False, weight_field=M)
h.add_fields([VX, VY])
check(
    "7  one NaN in the second field stays in its own bin and field",
    list(against_numpy(hole, [VX], p)) + [("mean", p[VY], h[VY], 1), ("spread", p.standard_deviation[VY], h.standard_deviation[VY], 1)],
)

# 8 and 9: sizes and units
big = dataset(mass=2e33 * rng.random(3000) * 1e12, velocity_x=1e30 * rng.normal(size=3000)).all_data()
p = make(big, [VX, VY])
check("8  weights of 1e45 and values of 1e30", against_numpy(big, [VX, VY], p))

mks = dataset(unit_system="mks").all_data()
p = make(mks, [VX, VY], units={VY: "km/hr"})
w, mean, std = numpy_profile(mks, VY, p)
check(
    "9  another unit system, and a unit asked for by the caller",
    [("weight", p.weight.to("g"), np.histogram2d(mks[X].d, mks[Y].d, [p.x_bins.d, p.y_bins.d], weights=mks[M].to("g").d)[0], 100)]
    + [("mean", p[VY], mean, mean.max()), ("spread", p.standard_deviation[VY].to("km/hr"), std, mean.max())],
)

# 10 to 12: options of create_profile, and weights of both signs, against Profile2D
for number, label, source, kw in (
    (10, "running mean along the first axis", ad, {"accumulation": [True, False]}),
    (11, "fractional", ad, {"fractional": True}),
    (12, "weights of both signs", dataset(mass=rng.normal(loc=0.3, size=3000)).all_data(), {}),
):
    p = make(source, [VX, VY], **kw)
    h = Profile2D(source, X, 6, 0, 1, False, Y, 6, 0, 1, False, weight_field=M)
    h.add_fields([VX, VY])
    pairs = [("spread", p.standard_deviation[f], np.nan_to_num(h.standard_deviation[f].d), 100) for f in (VX, VY)]
    if "accumulation" in kw:
        total = np.cumsum(h.weight.d, 0)
        pairs += [("mean", p[f], np.cumsum(h.weight.d * h[f].d, 0) / total, 100) for f in (VX, VY)]
    elif "fractional" in kw:
        pairs += [("mean", p[f], h[f].d / h[f].d.sum(), 100) for f in (VX, VY)] + [("weight", p.weight, h.weight, 100)]
    else:
        pairs += [("mean", p[f], h[f], 1e3) for f in (VX, VY)] + [("weight", p.weight, h.weight, 100)]
    check(f"{number} {label}", pairs)

# 13 to 15: where profiles go next
with tempfile.TemporaryDirectory() as tmp:
    p = make(ad, [VX, VY])
    loaded = yt.load(p.save_as_dataset(os.path.join(tmp, "profile")))
    w, mean, std = numpy_profile(ad, VY, p)
    check(
        "13 saved to a file and loaded again",
        [
            ("weight", loaded.data["data", "weight"], w, w.max()),
            ("mean", loaded.data["data", VY[1]], mean, 10),
            ("spread", loaded.data["standard_deviation", VY[1]], std, 10),
        ],
    )

both = yt.ParticlePhasePlot(ad, X, Y, [VX, VY], weight_field=M, x_bins=16, y_bins=16)
alone = yt.ParticlePhasePlot(ad, X, Y, [VY], weight_field=M, x_bins=16, y_bins=16)
check("14 ParticlePhasePlot with two fields, against one alone", [("second field", both.profile[VY], alone.profile[VY], 10)])

ball = ad.ds.sphere([0.5] * 3, (0.3, "code_length"))
p = make(ball, [VX, VY])
check("15 a sphere as the data source", against_numpy(ball, [VX, VY], p))


# 16: a made-up snapshot in three files, which yt reads as three chunks (or, under MPI, hands out to the processes)
def snapshot(folder, files=3, n=1000):
    header = dict.fromkeys(("Time", "Redshift", "Omega0", "OmegaLambda"), 0.0)
    header |= dict.fromkeys((f"Flag_{s}" for s in ("Cooling", "Sfr", "Feedback", "StellarAge", "Metals")), 0)
    count = np.array([0, n, 0, 0, 0, 0])
    header |= {"NumPart_ThisFile": count, "NumPart_Total": files * count, "NumPart_Total_HighWord": 0 * count}
    header |= {"MassTable": np.zeros(6), "NumFilesPerSnapshot": files, "BoxSize": 1.0, "HubbleParam": 1.0}
    for i in range(files):
        with h5py.File(os.path.join(folder, f"snap_000.{i}.hdf5"), "w") as f:
            f.create_group("Header").attrs.update(header)
            f["PartType1/Coordinates"] = rng.random((n, 3))
            f["PartType1/Velocities"] = rng.normal(size=(n, 3)) + [0, 5, 0]
            f["PartType1/Masses"] = rng.random(n)
            f["PartType1/ParticleIDs"] = np.arange(n) + i * n
    return os.path.join(folder, "snap_000.0.hdf5")


with tempfile.TemporaryDirectory() as tmp:
    ds = yt.load(snapshot(tmp))
    ad = ds.all_data()
    chunks = sum(1 for _ in ad.chunks([], "io"))
    box = {f: (ds.quan(0, "code_length"), ds.quan(1, "code_length")) for f in (X, Y)}
    p = make(ad, [VX, VY], extrema=box)
    check(f"16 a snapshot in three files, read in {chunks} chunks", against_numpy(ad, [VX, VY], p))


# 17 to 25: more particles, weights and fields, against Profile2D with the same bins
def against_profile2d(source, fields, weight=M, axes=(X, Y), **kw):
    kw = {"n_bins": 6, "extrema": {a: (0, 1) for a in axes}, "logs": dict.fromkeys(axes, False)} | kw
    p = yt.create_profile(source, list(axes), fields, weight_field=weight, deposition="ngp", **kw)
    (x0, x1), (y0, y1) = p.x_bins.d[[0, -1]], p.y_bins.d[[0, -1]]
    h = Profile2D(source, axes[0], 6, x0, x1, False, axes[1], 6, y0, y1, False, weight_field=weight)
    h.add_fields(fields)
    yield "weight", p.weight, h.weight, h.weight.d.max()
    for f in fields:
        scale = np.abs(h[f].d).max()
        yield "mean", p[f], h[f], scale
        yield "spread", p.standard_deviation[f], h.standard_deviation[f], scale


def heavy(pf, data):
    return data[pf.filtered_type, "particle_mass"].d > 0.5


ad = dataset().all_data()
single = dataset(mass=rng.random(3000).astype("f4"), velocity_x=rng.random(3000).astype("f4")).all_data()
yt.add_particle_filter("heavy", function=heavy, requires=["particle_mass"], filtered_type="all")
filtered, grid = dataset(), fake_random_ds(16, nprocs=8, particles=3000)
filtered.add_particle_filter("heavy")
hx, hy, hvx, hvy, hm = (("heavy", f[1]) for f in (X, Y, VX, VY, M))
for number, label, pairs in (
    (17, "weights and values in single precision", against_profile2d(single, [VX, VY])),
    (18, "whole-number weights", against_profile2d(dataset(mass=rng.integers(1, 9, 3000)).all_data(), [VX, VY])),
    (19, "every particle counted as one", against_profile2d(ad, [VX, VY], weight=("all", "particle_ones"))),
    (20, "the same field asked for twice", against_profile2d(ad, [VX, VY, VX])),
    (21, "bins chosen by yt", against_profile2d(ad, [VX, VY], extrema=None)),
    (22, "velocity against velocity", against_profile2d(ad, [M, X], axes=(VX, VY), extrema={VX: (-3, 3), VY: (0, 9)})),
    (23, "a particle filter", against_profile2d(filtered.all_data(), [hvx, hvy], weight=hm, axes=(hx, hy))),
    (24, "particles in a grid dataset", against_profile2d(grid.all_data(), [VX, VY])),
    (25, "no particle in any bin (right before the patch too)", against_profile2d(ad, [VX, VY], extrema={X: (2, 3), Y: (2, 3)})),
):
    check(f"{number} {label}", pairs)


# Not judged, the same before and after: one of two processes holds only particles of weight zero
class Ranks:
    """Stands in for MPI: hands back everything it has been given so far, as if from other ranks."""

    rank = 0

    def __init__(self):
        self.stores = []

    def par_combine_object(self, store, *args, **kwargs):
        self.stores.append(store[0])
        return dict(enumerate(self.stores))


z = rng.random(3000)
ds = dataset(position_z=z, mass=np.where(z < 0.5, 0, rng.random(3000)))
for cls in (ParticleProfile, Profile2D):
    p = cls(ds.all_data(), X, 6, 0, 1, False, Y, 6, 0, 1, False, weight_field=M)
    p.field_info[VX] = ds.field_info[VX]
    p.comm = Ranks()
    for lo, hi in ((0, 0.5), (0.5, 1)):
        store = ProfileFieldAccumulator(1, p.size)
        p._bin_chunk(ds.region([0.5, 0.5, (lo + hi) / 2], [0, 0, lo], [1, 1, hi]), [VX], store)
        p._finalize_storage([VX], store)
    print(f"not judged, one process with only zero weights: {cls.__name__} has NaN in {np.isnan(p[VX].d).sum()} of 36 bins")

print(f"{bad['right']} right, {bad['wrong']} wrong")
print("yt from", yt.__file__)
sys.exit(1 if bad["wrong"] else 0)
