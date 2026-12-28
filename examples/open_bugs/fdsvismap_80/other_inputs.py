"""More signs than the report's. Exit 1 if a sign on a wall face sees other cells than the same sign moved off the wall.

python other_inputs.py     (with fdsvismap importable)

Faces: a sign exactly on a wall face against the same sign moved a tenth of a cell into the free side, where the closest
cell is not in doubt. The two sets of cells in line of sight must be identical.
Elsewhere: signs not on a wall face. Their maps are reduced to one hash, to be compared between two versions.
"""

import hashlib
import sys

import numpy as np
from fdsvismap import VisMap


def build(n, size, walls, sign, alpha, extco=0.0):
    vis = VisMap()
    centres = (np.arange(n) + 0.5) * size
    vis.set_grid(centres, centres)
    vis.set_uniform_extco(extco)
    for wall in walls:
        vis.add_visual_obstruction(*wall)
    vis.add_sign(0, *sign, c=3, alpha=alpha)
    vis.compute_all()
    return vis


def in_sight(vis):
    return vis.all_sign_non_concealed_cells_array_dict[0]


bad = 0
for size in (0.1, 0.2, 0.25, 1 / 3, 0.5):
    same = blind = total = 0
    for low in range(6, 13):
        for thick in (1, 2):
            a, b = low * size, (low + thick) * size
            along = 9.3 * size
            for alpha, omni in ((0, 0), (90, 0), (180, 0), (270, 0), (0, 1), (90, 1), (180, 1), (270, 1)):
                step = 0.1 * size * (1 if alpha in (0, 90) else -1)
                face = b if alpha in (0, 90) else a
                horizontal = alpha in (0, 180)
                wall = (0, 20 * size, a, b) if horizontal else (a, b, 0, 20 * size)
                on = (along, face) if horizontal else (face, along)
                off = (along, face + step) if horizontal else (face + step, along)
                facing = None if omni else alpha
                got = in_sight(build(20, size, [wall], on, facing))
                want = in_sight(build(20, size, [wall], off, facing))
                total += 1
                same += np.array_equal(got, want)
                blind += not got.any()
    bad += same != total
    print(f"{'ok  ' if same == total else 'FAIL'} faces, {size:.3f} m cells: {same} of {total} like the sign moved off the wall, {blind} see nothing")

# The end of a wall and its corner: the sign faces north and lies on a cell face along both axes
for name, wall in (("wall to the left", (0, 5, 4.5, 5)), ("wall to the right", (5, 10, 4.5, 5))):
    m = build(20, 0.5, [wall], (5.0, 5.0), 0).get_sign_vismap(0, 0)
    print(f"note corner, {name}: visible from {int(m.sum())} of 400 cells")

# The project's room_fire example, rebuilt from the walls and holes in its .fds file, in clear air. Its model.out gives
# cells of 0.2 m (25 x 25 per mesh). The .fds file next to it says 50 x 50, but the stored data were not made with that.
vis = VisMap()
vis.set_grid((np.arange(100) + 0.5) * 0.2, (np.arange(50) + 0.5) * 0.2)
centres = []
for low in (0, 5, 10, 15):  # float32 cell centres mesh by mesh, as fdsreader computes them
    nodes = np.array([float(f"{low + i * 0.2:.5f}") for i in range(26)], dtype=np.float32)
    centres.extend(nodes[:-1] + np.diff(nodes) / 2)
vis.all_x_coords, vis.all_y_coords = np.array(centres), np.array(centres[:50])
vis.set_uniform_extco(0.0)
for wall in ((9.8, 10, 0, 10), (0, 9.8, 4.6, 4.8), (0, 9.8, 3, 3.2), (4.8, 5, 0, 3)):
    vis.add_visual_obstruction(*wall)
for hole in ((8, 8.8, 4.6, 4.8), (0.4, 1.2, 3, 3.2), (5.4, 6.2, 3, 3.2), (9.8, 10.2, 3.4, 4.4)):
    vis.add_visual_hole(*hole)
vis.add_visual_obstruction(8, 8.8, 4.6, 4.8)
vis.add_sign(1, 8.4, 4.8, 3, 0)
vis.add_sign(2, 9.8, 4, 3, 270)
vis.add_sign(3, 17, 10, 3, 180)
vis.compute_all()
seen = [int(vis.get_sign_vismap(i, 0).sum()) for i in (1, 2, 3)]
print(f"note room_fire rebuilt: signs 1, 2, 3 are visible from {seen} of 5000 cells")

m = build(20, 0.5, [(0, 10, 4.5, 5)], (5.0, 4.8), 0).get_sign_vismap(0, 0)
print(f"note sign inside the wall, not on its face: visible from {int(m.sum())} of 400 cells")

rng = np.random.default_rng(1)
digest = hashlib.sha256()
for i in range(200):
    size = (0.2, 0.25, 0.5)[i % 3]
    x1, y1 = rng.integers(3, 12, 2)
    wall = (x1 * size, (x1 + 4) * size, y1 * size, (y1 + 1) * size)
    if i % 4 == 0:  # on a face between two free cells
        sign = ((x1 - 2) * size, (y1 + 0.5) * size)
    else:
        sign = tuple((rng.integers(1, 19, 2) + rng.uniform(0.05, 0.45, 2) + 0.5 * rng.integers(0, 2, 2)) * size)
    v = build(20, size, [wall], sign, (None, 0, 77, 200)[i // 4 % 4], extco=0.4)
    digest.update(v.get_sign_vismap(0, 0).tobytes() + v._get_visibility_array(0, 0).tobytes())
print(f"maps of 200 signs that are not on a wall face: {digest.hexdigest()[:16]}")
sys.exit(1 if bad else 0)
