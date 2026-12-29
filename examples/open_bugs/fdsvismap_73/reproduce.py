"""The report's two scenes: both accessors should give the same answer. Exit 1 if they disagree.

python reproduce.py     (with fdsvismap importable)
"""

import sys

import numpy as np
from fdsvismap import VisMap

X, Y = np.arange(0.25, 20.0, 0.5), np.arange(0.25, 10.0, 0.5)
ok = True


def compare(label, vis, time, obs):
    global ok
    d = vis.get_distance_to_sign(*obs, "S")
    v = vis.get_visibility_to_sign(time, *obs, "S")
    seen = vis.sign_is_visible(time, *obs, "S")
    same = (v >= d) == seen
    ok = ok and same
    print(
        f"{'ok  ' if same else 'FAIL'} {label}: distance {d:.2f} m, get_visibility_to_sign {v:.2f} m "
        f"(reaches the sign: {v >= d}), sign_is_visible {seen}"
    )


def smoke_from_3_s():
    vis = VisMap()
    vis.set_grid(X, Y)
    vis.set_uniform_extco(0.0, time_points=[0.0, 10.0])
    # Stand-in for FDS frames: clear air before 3 s, K = 1 /m from 3 s (c / K = 3 m).
    vis.get_extco_array_at_time = lambda t: np.full((40, 20), 0.0 if t < 3 else 1.0)
    vis.add_sign("S", 5.25, 5.25, c=3, alpha=None)
    vis.compute_all()
    return vis


# 1. Maps computed at 0 s and 10 s, asked at 4 s
vis = smoke_from_3_s()
compare("time, t = 4 s", vis, 4.0, (15.25, 5.25))

# 2. c / K = 10 m, below min_vis = 13 m
vis = VisMap()
vis.set_grid(X, Y)
vis.set_uniform_extco(0.3)
vis.set_visibility_bounds(13.0, 30.0)
vis.add_sign("S", 5.25, 5.25, c=3, alpha=None)
vis.compute_all()
compare("min_vis = 13 m", vis, 0.0, (10.25, 5.25))

# 3. Not graded: a time past the computed range, where the patch leaves the difference (see NOTE.md). A uniform
#    field is exempt from the range check, so its marker is cleared; the stand-in for the FDS frames stays.
vis = smoke_from_3_s()
vis._uniform_extco = None
for name in ("get_visibility_to_sign", "sign_is_visible"):
    try:
        answer = f"returns {getattr(vis, name)(12.0, 15.25, 5.25, 'S')}"
    except ValueError as e:
        answer = f"raises ValueError: {e}"
    print(f"note t = 12 s, maps up to 10 s: {name} {answer}")
sys.exit(0 if ok else 1)
