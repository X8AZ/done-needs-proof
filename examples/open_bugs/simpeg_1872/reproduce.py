"""simpeg/simpeg issue 1872: unit vectors given to Simulation3DIntegral.M lose the strength of the inducing field.

Run with any Python that has simpeg installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
One 10 m cube seen from 100 m away, compared with the field of a point dipole (they agree within 0.1%).
"""

import sys

import discretize
import numpy as np

import simpeg
from simpeg import maps
from simpeg.potential_fields import magnetics

STRENGTH, SUSCEPTIBILITY = 50000.0, 0.05  # nT, SI
mesh = discretize.TensorMesh([[10.0], [10.0], [10.0]], "CCC")
location = np.array([60.0, 0.0, 80.0])
rx = magnetics.receivers.Point(location[np.newaxis], components=["bx", "bz"])
survey = magnetics.Survey(magnetics.UniformBackgroundField([rx], STRENGTH, 90.0, 0.0))


def dipole(direction):
    r = np.linalg.norm(location)
    r_hat = location / r
    moment = SUSCEPTIBILITY * STRENGTH * mesh.cell_volumes[0]
    return (moment * (3 * (direction @ r_hat) * r_hat - direction) / (4 * np.pi * r**3))[[0, 2]]


def simulate(direction, store):
    sim = magnetics.Simulation3DIntegral(
        mesh, survey=survey, chiMap=maps.IdentityMap(mesh), store_sensitivities=store, engine="geoana"
    )
    if direction is not None:
        sim.M = direction[np.newaxis]
    return sim.dpred(np.array([SUSCEPTIBILITY]))


down, east = np.array([0.0, 0.0, -1.0]), np.array([1.0, 0.0, 0.0])
ok = True
for store in ("ram", "forward_only"):
    for name, expected_direction, M in (
        ("M not set (always worked)", down, None),
        ("M = unit vector down", down, down),
        ("M = unit vector east", east, east),
    ):
        want, got = dipole(expected_direction), simulate(M, store)
        good = np.allclose(got, want, rtol=1e-3)
        ok &= good
        numbers = " ".join(f"{v:.3g}" for v in got), " ".join(f"{v:.3g}" for v in want)
        print(f"{'ok  ' if good else 'FAIL'} {store}, {name}: bx bz = {numbers[0]} nT, dipole {numbers[1]} nT")

print("simpeg from", simpeg.__file__, file=sys.stderr)
sys.exit(0 if ok else 1)
