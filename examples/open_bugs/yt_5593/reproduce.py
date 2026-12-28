"""yt-project/yt issue 5593: a weighted ParticleProfile counts its weights once per field and has no spread.

The example from the report: 2000 made-up particles, one profile with one field and one with two, both weighted by
mass, compared with numpy histograms of the same particles. No download.
Run with any Python that has yt installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
"""

import sys

import numpy as np
import yt
from yt.testing import fake_particle_ds

yt.set_log_level("error")
ad = fake_particle_ds(npart=2000).all_data()
px, py, m, vx, vy = (("all", f"particle_{s}") for s in ("position_x", "position_y", "mass", "velocity_x", "velocity_y"))
kw = {"weight_field": m, "deposition": "ngp", "logs": {px: False, py: False}}
one = yt.create_profile(ad, [px, py], [vx], **kw)
two = yt.create_profile(ad, [px, py], [vx, vy], **kw)

w, f, bins = ad[m].d, ad[vy].d, [two.x_bins.d, two.y_bins.d]
H, Hf, Hff = (np.histogram2d(ad[px].d, ad[py].d, bins=bins, weights=w * f**k)[0] for k in (0, 1, 2))
mean = np.divide(Hf, H, out=np.zeros_like(H), where=H > 0)
std = np.sqrt(np.maximum(np.divide(Hff, H, out=np.zeros_like(H), where=H > 0) - mean**2, 0))

bad = 0


def check(ok, text):
    global bad
    bad += not ok
    print("ok  " if ok else "FAIL", text)


total = w.sum()
for n, p in ((1, one), (2, two)):
    got = float(p.weight.sum())
    check(np.isclose(got, total), f"total weight with {n} field(s): {got:.2f} g, the particles weigh {total:.2f} g")
off = np.abs(two[vy].d - mean).max()
check(off < 1e-9, f"weighted mean of the second field: largest error {off:.4f} cm/s")
got = float(two.standard_deviation[vy].max())
check(
    np.allclose(two.standard_deviation[vy].d, std, atol=1e-6),
    f"standard deviation of the second field: largest {got:.4f} cm/s, numpy gives {std.max():.4f} cm/s",
)

print("yt from", yt.__file__)
sys.exit(1 if bad else 0)
