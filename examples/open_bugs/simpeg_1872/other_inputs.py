"""Checks that are not in the report, on 27 cells with random unit vectors. Prints; asserts nothing.

Run it from a simpeg checkout without and with patch.diff applied. The last line needs choclo installed.

The first three compare against model_type="vector", a separate code path the patch does not touch.
"""

import discretize
import numpy as np

from simpeg import maps
from simpeg.potential_fields import magnetics as mag

STRENGTH = 50000.0
mesh = discretize.TensorMesh([[10.0] * 3] * 3, "CCN")
rng = np.random.default_rng(0)
locations = np.c_[rng.uniform(-50, 50, (6, 2)), np.full(6, 20.0)]
rx = mag.receivers.Point(locations, components=["bx", "tmi", "bzz"])
survey = mag.Survey(mag.UniformBackgroundField([rx], STRENGTH, 60.0, 30.0))
unit = rng.normal(size=(27, 3))
unit /= np.linalg.norm(unit, axis=1)[:, None]
chi = rng.uniform(0, 0.1, 27)
vector_model = (chi[:, None] * unit).ravel(order="F")


def simulation(model_type="scalar", engine="geoana"):
    n = 81 if model_type == "vector" else 27
    chi_map = maps.IdentityMap(nP=n)
    return mag.Simulation3DIntegral(mesh, survey=survey, chiMap=chi_map, model_type=model_type, engine=engine)


reference = simulation("vector").dpred(vector_model)
for name, M in (("array", unit), ("list", unit.tolist()), ("flat array", unit.ravel())):
    sim = simulation()
    sim.M = M
    print(f"M as {name} matches the vector model: {np.allclose(sim.dpred(chi), reference, rtol=1e-4)}")

sim = simulation()
sim.M = np.tile(survey.source_field.b0 / STRENGTH, (27, 1))
print(f"M along the inducing field matches M not set: {np.allclose(sim.dpred(chi), simulation().dpred(chi))}")

copy = unit.copy()
sim.M = unit
held = sim.M.copy()
print(f"the array passed in is not modified: {np.array_equal(copy, unit)}")
sim.M = held
print(f"reading M and setting it back multiplies it by {np.linalg.norm(sim.M[0]) / np.linalg.norm(held[0]):.0f}")

sim = simulation("vector")
sim.M = unit
print(f"setting M with a vector model still changes nothing: {np.allclose(sim.dpred(vector_model), reference)}")

sim = simulation(engine="choclo")
sim.M = unit
same = np.allclose(sim.dpred(chi), simulation(engine="choclo").dpred(chi))
print(f"with engine='choclo' setting M has no effect (not fixed here): {same}")
