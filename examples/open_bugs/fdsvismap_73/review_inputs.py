"""Second-agent review: inputs the author did not try, on the smoke of a real FDS run.

The run is the first `room_fire` example of the project (180 s, 0.1 m cells), stored as plain files in its second commit
(d77370c, 2022). It is not the run in the report. `check_patch.py --fds` fetches it and sets FDS_DATA.
Exit 1 if the two accessors disagree in a graded line; lines starting with "note" are not graded.
"""

import os
import sys
import warnings

import numpy as np
from fdsvismap import VisMap

warnings.filterwarnings("ignore")
DATA = os.environ["FDS_DATA"]
rng = np.random.default_rng(73)
wrong = 0


def scene(points, min_vis=0.0, max_vis=30.0, compute=None):
    vis = VisMap()
    vis.read_fds_data(DATA, fds_slc_height=2)
    vis.add_sign(1, 8.43, 4.83, 3, 0)
    vis.add_sign("s2", 9.77, 4.03, 8, 270)
    vis.add_sign(3, 17.03, 9.97, 3, "omni")
    vis.set_visibility_bounds(min_vis, max_vis)
    vis.set_time_points(points)
    vis.compute_all(**(compute or {}))
    return vis


def check(label, vis, times, graded=True, offset=0.0):
    global wrong
    bad = asked = 0
    xs, ys = vis.all_x_coords[3::8], vis.all_y_coords[3::8]
    for t in times:
        for s in (1, "s2", 3):
            for x in xs + offset:
                for y in ys + offset:
                    near = vis.get_visibility_to_sign(t, x, y, s) >= vis.get_distance_to_sign(x, y, s)
                    bad += near != vis.sign_is_visible(t, x, y, s)
                    asked += 1
    wrong += bad if graded else 0
    print(f"{('FAIL' if bad else 'ok  ') if graded else 'note'} {label}: {bad} of {asked} answers disagree")


even = np.arange(0, 180, 50)
vis = scene(even)
check("maps every 50 s, asked at 20, 70, 130 s", vis, (20, 70, 130))
check("exactly halfway between two maps (25, 75, 125 s)", vis, (25, 75, 125))
check("before the first map (-5 s)", vis, (-5,))
check("numpy scalar and int times", vis, (np.float32(70.1), np.int64(130), 70))
check("uneven, unsorted time points with a duplicate", scene([170, 12.3, 40, 12.3, 41]), (0, 26.2, 40.4, 100, 169))
check("one time point only (90 s)", scene([90]), (0, 45, 89.9, 90))
check("min_vis = 12 m, between the maps", scene(even, 12.0), (20, 70, 130))
check("min_vis = max_vis = 20 m", scene(even, 20.0, 20.0), (0, 70, 150))
check("maps only up to 100 s of 150 s", scene(even, compute={"t_max": 100}), (30, 70, 99.9, 100))
check(
    "no view angle, no obstructions",
    scene(even, 5.0, compute={"view_angle": False, "obstructions": False}),
    (20, 70, 130),
)
check("points 0.04 m off the cell centre", vis, (20, 70, 130), graded=False, offset=0.04)

# The range edge: rounding stops at the last computed time
print("note at 150 s and 151 s (last map 150 s), sign 3 from (15, 6):", end=" ")
print(*(f"{vis.get_visibility_to_sign(t, 15.0, 6.0, 3):.2f} m" for t in (150, 151)))
# How far the rounding moves the value
jump = [
    abs(vis.get_visibility_to_sign(t, x, y, 3) - vis.get_visibility_to_sign(round(t / 50 + 1e-9) * 50, x, y, 3))
    for t in (20, 70, 130)
    for x in vis.all_x_coords[3::8]
    for y in vis.all_y_coords[3::8]
]
print(f"note largest difference from the value at the closest map: {max(jump):.2f} m")
sys.exit(1 if wrong else 0)
