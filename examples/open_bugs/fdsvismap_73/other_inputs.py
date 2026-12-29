"""Random scenes with drifting smoke, a wall and three signs, asked at every fourth cell centre in x and y.

Counts how often `get_visibility_to_sign(...) >= get_distance_to_sign(...)` differs from `sign_is_visible(...)`, and
hashes the values that the patch should not change. Exit 1 if there is any disagreement.
The smoke is made up; it replaces the FDS frames and is a function of the time and the place.
"""

import hashlib
import sys

import numpy as np
from fdsvismap import VisMap

X, Y = np.arange(0.1, 20.0, 0.2), np.arange(0.1, 10.0, 0.2)
SIGNS = {"omni": (5.03, 5.07, None), "east": (2.03, 3.07, 90), "south": (12.03, 9.07, 180)}
POINTS = np.arange(0.0, 500.0, 50.0)


def scene(seed, min_vis, t_max=None):
    rng = np.random.default_rng(seed)
    vis = VisMap()
    vis.set_grid(X, Y)
    vis.set_uniform_extco(0.0, time_points=POINTS)
    x0, y0, width, peak, speed = rng.uniform([0, 0, 2, 0.3, 0], [20, 10, 8, 2, 0.05])
    gx, gy = np.meshgrid(X, Y, indexing="ij")
    vis.get_extco_array_at_time = lambda t: (
        peak * min(t / 300, 1) * np.exp(-((gx - x0 - speed * t) ** 2 + (gy - y0) ** 2) / width**2)
    )
    vis._uniform_extco = None  # so that the range check applies, as for FDS data
    vis.set_visibility_bounds(min_vis, 30.0)
    vis.add_visual_obstruction(8.0, 8.4, 2.0, 6.0)
    for sign_id, (x, y, alpha) in SIGNS.items():
        vis.add_sign(sign_id, x, y, c=3, alpha=alpha)
    vis.compute_all(t_max=t_max)
    return vis


def values(vis, times):
    return [vis.get_visibility_to_sign(t, x, y, s) for t in times for s in SIGNS for x in X[::4] for y in Y[::4]]


def disagreements(vis, times):
    v = np.array(values(vis, times))
    d = np.array([vis.get_distance_to_sign(x, y, s) for _ in times for s in SIGNS for x in X[::4] for y in Y[::4]])
    m = np.array([vis.sign_is_visible(t, x, y, s) for t in times for s in SIGNS for x in X[::4] for y in Y[::4]])
    return int(((v >= d) != m).sum()), len(v)


def digest(numbers):
    return hashlib.sha256(np.array(numbers, dtype=float).tobytes()).hexdigest()[:16]


total = 0
for label, times, min_vis, t_max in (
    ("between the time points", (70, 130, 220, 330, 420), 0.0, None),
    ("between the time points, maps only up to 200 s", (30, 70, 130, 190), 0.0, 200),
    ("at the time points, min_vis = 8 m", (0, 100, 300, 450), 8.0, None),
    ("between the time points, min_vis = 8 m", (70, 220, 420), 8.0, None),
    ("at the time points, min_vis = 0", (0, 100, 300, 450), 0.0, None),
):
    counts = [disagreements(scene(seed, min_vis, t_max), times) for seed in range(3)]
    wrong, asked = (sum(c) for c in zip(*counts))
    total += wrong
    print(f"{'FAIL' if wrong else 'ok  '} {label}: {wrong} of {asked} answers disagree")

same = [v for seed in range(3) for v in values(scene(seed, 0.0), (0, 100, 300, 450))]
print(f"values at the time points, min_vis = 0: {digest(same)}")
late = [v for seed in range(3) for v in values(scene(seed, 0.0), (480, 500))]
print(f"values past the last time point (480 s and 500 s), min_vis = 0: {digest(late)}")
sys.exit(1 if total else 0)
