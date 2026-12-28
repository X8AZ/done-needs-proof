"""Inputs that are not in the report for yt-project/yt issue 5593. Exit 0 = all as expected, exit 1 = not.

part 1  both deposition methods with 1, 2 and 4 fields, against a slow particle-by-particle sum written for this check
part 2  the same particles handed over in 3 pieces, first as 3 chunks and then as 3 simulated MPI ranks
part 3  unusual weights, against yt's own Profile2D, which does the same job for "ngp"
part 4  how small a spread can be before round-off hides it (a limit of the patch, printed and not judged)
"""

import sys

import numpy as np
import yt
from yt.data_objects.profiles import ParticleProfile, Profile2D, ProfileFieldAccumulator

yt.set_log_level("error")
np.seterr(all="ignore")
rng = np.random.default_rng(5593)
N, BINS = 3000, 6
X, Y, Z, VX, VY, VZ, M = (
    ("all", f"particle_{s}")
    for s in ("position_x", "position_y", "position_z", "velocity_x", "velocity_y", "velocity_z", "mass")
)
bad = 0


def dataset(**fields):
    data = {f: rng.random(N) for f in (X, Y, Z, M)}
    data.update({VX: rng.normal(size=N), VY: 5 + rng.normal(size=N), VZ: rng.random(N)})
    data.update({("all", f"particle_{k}"): v for k, v in fields.items()})
    return yt.load_particles(data, bbox=np.array([[0.0, 1.0]] * 3))


def empty(cls, ad, **kw):
    return cls(ad, X, BINS, 0, 1, False, Y, BINS, 0, 1, False, weight_field=M, **kw)


def slow(ad, field, deposition):
    """Weight, mean and standard deviation in each bin, one particle at a time."""
    cells = [[[] for _ in range(BINS)] for _ in range(BINS)]
    for x, y, w, v in zip(ad[X].d * BINS, ad[Y].d * BINS, ad[M].d, ad[field].d, strict=True):
        if deposition == "ngp":
            parts = [(int(x), int(y), 1.0)]
        else:
            i, j = int(np.floor(x - 0.5)), int(np.floor(y - 0.5))
            tx, ty = x - 0.5 - i, y - 0.5 - j
            parts = [(i, j, (1 - tx) * (1 - ty)), (i + 1, j, tx * (1 - ty)), (i, j + 1, (1 - tx) * ty), (i + 1, j + 1, tx * ty)]
        for i, j, share in parts:
            if 0 <= i < BINS and 0 <= j < BINS:
                cells[i][j].append((w * share, v))
    out = np.zeros((3, BINS, BINS))
    for i in range(BINS):
        for j in range(BINS):
            w, v = np.array(cells[i][j]).T
            mean = (w * v).sum() / w.sum()
            out[:, i, j] = w.sum(), mean, np.sqrt((w * (v - mean) ** 2).sum() / w.sum())
    return out


def worst(profile, field, expected):
    got = (profile.weight, profile[field], profile.standard_deviation[field])
    return [float(np.abs(np.asarray(g) - np.asarray(e)).max()) for g, e in zip(got, expected, strict=True)]


def report(label, errors):
    global bad
    ok = max(errors) < 1e-9
    bad += not ok
    print("ok  " if ok else "FAIL", f"{label}: largest error in weight {errors[0]:.3f}, mean {errors[1]:.3f}, spread {errors[2]:.3f}")


ds = dataset()
ad = ds.all_data()
for deposition in ("ngp", "cic"):
    for fields in ([VX], [VX, VY], [VX, VY, VZ, Z]):
        p = empty(ParticleProfile, ad, deposition=deposition)
        p.add_fields(fields)
        errors = [worst(p, f, slow(ad, f, deposition)) for f in fields]
        report(f"part 1, {deposition}, {len(fields)} field(s)", np.max(errors, axis=0))


class Ranks:
    """Stands in for MPI: hands back everything it has been given so far, as if from other ranks."""

    rank = 0

    def __init__(self):
        self.stores = []

    def par_combine_object(self, store, *args, **kwargs):
        self.stores.append(store[0])
        return dict(enumerate(self.stores))


pieces = [ds.region([0.5, 0.5, (lo + hi) / 2], [0, 0, lo], [1, 1, hi]) for lo, hi in ((0, 0.3), (0.3, 0.6), (0.6, 1))]
fields = [VX, VY]
for deposition in ("ngp", "cic"):
    expected = {f: slow(ad, f, deposition) for f in fields}
    for how in ("chunks", "ranks"):
        p = empty(ParticleProfile, ad, deposition=deposition)
        p.field_info.update({f: ds.field_info[f] for f in fields})
        store = ProfileFieldAccumulator(len(fields), p.size)
        if how == "ranks":
            p.comm = Ranks()
        for piece in pieces:
            p._bin_chunk(piece, fields, store)
            if how == "ranks":
                p._finalize_storage(fields, store)
                store = ProfileFieldAccumulator(len(fields), p.size)
        if how == "chunks":
            p._finalize_storage(fields, store)
        for n, f in enumerate(fields, 1):
            report(f"part 2, {deposition}, 3 {how}, field {n} of 2", worst(p, f, expected[f]))

for label, weights in (
    ("negative weights", -rng.random(N)),
    ("half the weights zero", rng.integers(0, 2, N).astype("float64")),
):
    q = dataset(mass=weights).all_data()
    p, h = empty(ParticleProfile, q), empty(Profile2D, q)
    p.add_fields([VX, VY])
    h.add_fields([VX, VY])
    errors = [worst(p, f, (h.weight, h[f], h.standard_deviation[f])) for f in (VX, VY)]
    report(f"part 3, {label}", np.max(errors, axis=0))

for mean in (1e2, 1e4, 1e6, 1e8):
    q = dataset(velocity_x=np.full(N, 1.1 * mean), velocity_y=mean + rng.normal(size=N)).all_data()
    p, h = empty(ParticleProfile, q), empty(Profile2D, q)
    p.add_fields([VX, VY])
    h.add_fields([VX, VY])
    same = float(p.standard_deviation[VX].max()) / mean
    off = float(np.abs(p.standard_deviation[VY] - h.standard_deviation[VY]).max())
    print(f"part 4, mean {mean:.0e}: spread of equal values {same:.0e} of the mean, error in a true spread of 1: {off:.0e}")

print("yt from", yt.__file__)
sys.exit(1 if bad else 0)
