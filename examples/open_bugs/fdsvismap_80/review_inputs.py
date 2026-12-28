"""The second agent's extra inputs: cells from which each sign is visible, with the same sign just off the wall as reference.

PYTHONPATH=<copy of fdsvismap> python review_inputs.py
"""

import numpy as np
from fdsvismap import VisMap


def b(xs, ys, walls, sign, al, ext=0.0, **k):
    v = VisMap()
    v.set_grid((np.arange(len(xs)) + 0.5) * float(xs[1] - xs[0]), (np.arange(len(ys)) + 0.5) * float(ys[1] - ys[0]))
    v.all_x_coords = np.asarray(xs)
    v.all_y_coords = np.asarray(ys)  # keep dtype
    v.set_uniform_extco(ext)
    for w in walls:
        v.add_visual_obstruction(*w)
    v.add_sign(0, *sign, c=3, alpha=al)
    v.compute_all(**k)
    return v


n = lambda v: int(v.get_sign_vismap(0, 0).sum())
c = np.arange(0.25, 10, 0.5)
# float32 grid faces, with offsets
for off in (0, 100):
    for s in (0.1, 0.2):
        C = (off + (np.arange(20) + 0.5) * s).astype(np.float32)
        ok = bl = t = 0
        for lo in range(6, 13):
            for al in (0, 90, 180, 270):
                a, z = off + lo * s, off + (lo + 1) * s
                f = z if al in (0, 90) else a
                st = 0.1 * s * (1 if al in (0, 90) else -1)
                al_ = off + 9.3 * s
                h = al in (0, 180)
                w = (off, off + 20 * s, a, z) if h else (a, z, off, off + 20 * s)
                g = b(C, C, [w], (al_, f) if h else (f, al_), al)
                q = b(C, C, [w], (al_, f + st) if h else (f + st, al_), al)
                g, q = [x.all_sign_non_concealed_cells_array_dict[0] for x in (g, q)]
                t += 1
                ok += np.array_equal(g, q)
                bl += not g.any()
        print("float32 faces offset", off, "cell", s, ":", ok, "of", t, "blind", bl)
W = (0, 10, 4.5, 5)
print(
    "inner corner facing N",
    n(b(c, c, [W, (4.5, 5, 5, 10)], (5, 5), 0)),
    "ref just off",
    n(b(c, c, [W, (4.5, 5, 5, 10)], (5.05, 5.05), 0)),
)
print(
    "inner corner facing E",
    n(b(c, c, [W, (4.5, 5, 5, 10)], (5, 5), 90)),
    "ref",
    n(b(c, c, [W, (4.5, 5, 5, 10)], (5.05, 5.05), 90)),
)
for al in (45, 315, 20, 200, 90):
    print("oblique", al, n(b(c, c, [W], (5.2, 5), al)), "ref", n(b(c, c, [W], (5.2, 5.05), al)))
print("omni face", n(b(c, c, [W], (5.2, 5), None)), "ref", n(b(c, c, [W], (5.2, 5.05), None)))
print("between two walls", n(b(c, c, [W, (0, 10, 5, 5.5)], (5.2, 5), 0)))
print(
    "wall end, x tie", n(b(c, c, [(0, 5, 4.5, 5)], (5, 4.8), 90)), "ref", n(b(c, c, [(0, 5, 4.5, 5)], (5.05, 4.8), 90))
)
for al in (0, 90, 180, 270):
    for q, w in dict(SW=(3, 5, 3, 5), SE=(5, 7, 3, 5), NW=(3, 5, 5, 7), NE=(5, 7, 5, 7)).items():
        d = {0: (0, 0.05), 90: (0.05, 0), 180: (0, -0.05), 270: (-0.05, 0)}[al]
        print(
            "outer corner",
            q,
            al,
            n(b(c, c, [w], (5, 5), al)),
            "refs",
            [n(b(c, c, [w], (5 + d[0] + e * d[1], 5 + d[1] + e * d[0]), al)) for e in (-1, 1)],
        )
cy = np.arange(0.125, 10, 0.25)
print(
    "0.5x0.25 cells",
    n(b(c, cy, [(0, 10, 4.75, 5)], (5.2, 5), 0)),
    "ref",
    n(b(c, cy, [(0, 10, 4.75, 5)], (5.2, 5.02), 0)),
)
print(
    "domain edge wall",
    n(b(c, c, [(0, 10, 0, 0.5)], (5.2, 0.5), 0)),
    "ref",
    n(b(c, c, [(0, 10, 0, 0.5)], (5.2, 0.55), 0)),
)
print("sign on outer boundary, wall behind it", n(b(c, c, [(0, 10, 9.5, 10)], (5.2, 10), 180)))


# smoke, single dense cell in wall row vs free row
def smoke(sign, obs):
    v = VisMap()
    v.set_grid(c, c)
    v.set_uniform_extco(0.0)
    f = np.full((20, 20), 0.2)
    f[:, 9] = 0
    v.get_extco_array_at_time = lambda t: f
    v.add_visual_obstruction(*W)
    v.add_sign(0, *sign, c=3, alpha=0)
    v.compute_all(obstructions=obs)
    return v


for obs in (True, False):
    a, r = smoke((5.2, 5), obs), smoke((5.2, 5.05), obs)
    print(
        "smoke obstructions",
        obs,
        [round(x.get_visibility_to_sign(0, 5.25, 6.75, 0), 3) for x in (a, r)],
        "cells",
        n(a),
        n(r),
    )
# moving obstruction after compute
v = b(c, c, [W], (5.2, 5), 0)
v.add_visual_hole(5, 5.5, 4.5, 5)
v.compute_all()
print("hole cut behind sign", n(v))
