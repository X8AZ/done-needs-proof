"""The report's script: a sign on either face of a wall, in clear air. Exit 1 if a sign is invisible from its free side.

python reproduce.py     (with fdsvismap importable)
"""

import sys

import numpy as np
from fdsvismap import VisMap

ok = True
for sign_y, alpha, obs_y in [(5.0, 0, 7.25), (4.5, 180, 2.25)]:
    vis = VisMap()
    vis.set_grid(np.arange(0.25, 10.0, 0.5), np.arange(0.25, 10.0, 0.5))  # 0.5 m cells
    vis.set_uniform_extco(0.0)  # clear air
    vis.add_visual_obstruction(0.0, 10.0, 4.5, 5.0)  # wall, one cell thick (centre y = 4.75)
    vis.add_sign("S", 5.0, sign_y, c=3, alpha=alpha)  # on the wall face, facing away from it
    vis.compute_all()
    seen = bool(vis.sign_is_visible(0, 5.25, obs_y, "S"))
    ok = ok and seen
    m = vis.get_sign_vismap("S", 0)
    print(
        f"{'ok  ' if seen else 'FAIL'} sign at y = {sign_y}, alpha = {alpha}: visible from {int(m.sum())} of "
        f"{m.size} cells; observer at (5.25, {obs_y}), 2.25 m in front: {seen}"
    )
sys.exit(0 if ok else 1)
