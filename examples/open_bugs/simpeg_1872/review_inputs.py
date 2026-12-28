"""Second check of patch.diff: inputs that neither the report nor other_inputs.py uses. Prints; asserts nothing.

Run it from a simpeg checkout without and with patch.diff applied:  python review_inputs.py
"right" means: same data as the equivalent model_type="vector" simulation, which the patch does not touch.
"""

import tempfile

import discretize
import numpy as np

from simpeg import maps
from simpeg.potential_fields import magnetics as mag


def ratio(got, want):
    """How large got is compared with want, or 'no single factor'."""
    k = float(got @ want / (want @ want))
    return f"{k:.6g} x right" if np.allclose(got, k * want, rtol=1e-3, atol=1e-6 * abs(k * want).max()) else "no single factor"


def say(name, function):
    try:
        print(f"{name}: {function()}")
    except Exception as error:
        print(f"{name}: {type(error).__name__}: {str(error).splitlines()[0][:90]}")


def make_survey(components, strength=50000.0, inclination=60.0, declination=30.0):
    rx = mag.receivers.Point(locations, components=components)
    return mag.Survey(mag.UniformBackgroundField([rx], strength, inclination, declination))


def make(cls=mag.Simulation3DIntegral, components=("tmi",), model_type="scalar", mesh=None, active=None, survey=None, **kw):
    mesh = box if mesh is None else mesh
    n = (mesh.n_cells if active is None else int(active.sum())) * (3 if model_type == "vector" else 1)
    survey = survey or make_survey(list(components))
    if active is not None:
        kw["active_cells"] = active
    return cls(mesh, survey=survey, chiMap=maps.IdentityMap(nP=n), model_type=model_type, **kw)


def compare(M=None, vectors=None, **kw):
    """Data with M set, against the vector model; M defaults to the unit vectors themselves."""
    vectors = unit if vectors is None else vectors
    m = chi if len(vectors) == len(chi) else np.linspace(0.001, 0.05, len(vectors))
    sim = make(**kw)
    sim.M = vectors if M is None else M
    kw.pop("store_sensitivities", None), kw.pop("sensitivity_path", None), kw.pop("n_processes", None)
    want = make(model_type="vector", **kw).dpred((m[:, None] * vectors).ravel(order="F"))
    return ratio(sim.dpred(m), want)


rng = np.random.default_rng(1)
locations = np.c_[rng.uniform(-60, 60, (8, 2)), rng.uniform(15, 40, 8)]
box = discretize.TensorMesh([[10.0] * 3] * 3, "CCN")
unit = rng.normal(size=(27, 3))
unit /= np.linalg.norm(unit, axis=1)[:, None]
chi = rng.uniform(0.001, 0.1, 27)


def main():
    for c in ("tmi_x", "tmi_y", "tmi_z", "bxx", "bxy", "byz"):
        say(f"1 gradient component {c}", lambda c=c: compare(components=(c,)))
    say("2 amplitude data", lambda: compare(components=("bx", "by", "bz"), is_amplitude_data=True))

    tree = discretize.TreeMesh([[5.0] * 8] * 3, "CCN")
    tree.refine_ball([[0.0, 0.0, -10.0]], [8.0], [-1])
    active = tree.cell_centers[:, 2] < -5
    v = rng.normal(size=(int(active.sum()), 3))
    v /= np.linalg.norm(v, axis=1)[:, None]
    say("3 tree mesh with inactive cells", lambda: compare(mesh=tree, active=active, vectors=v))

    down = np.tile([0, 0, -1], (27, 1))
    say("4 whole-number M", lambda: compare(M=down, vectors=down.astype(float)))
    say("5 float32 M", lambda: compare(M=unit.astype(np.float32)))
    say("6 vectors of length 0 to 3 (mixed strengths)", lambda: compare(vectors=unit * rng.uniform(0, 3, 27)[:, None]))
    say("7 field strength given in T, not nT", lambda: compare(survey=make_survey(["tmi"], strength=5e-5)))
    say("8 field strength of 1", lambda: compare(survey=make_survey(["tmi"], strength=1.0)))
    say("9 two worker processes", lambda: compare(n_processes=2))
    with tempfile.TemporaryDirectory() as folder:
        say("10 sensitivities on disk", lambda: compare(store_sensitivities="disk", sensitivity_path=folder))

    def derivative():
        sim = make(components=("bx", "tmi"))
        sim.M = unit
        step = sim.dpred(chi + 0.01) - sim.dpred(chi)
        jvec, jtvec = sim.Jvec(chi, np.full(27, 0.01)), sim.Jtvec(chi, step)
        diag = np.allclose(sim.getJtJdiag(chi), (sim.getJ(chi) ** 2).sum(axis=0), rtol=1e-4)
        return np.allclose(step, jvec, rtol=1e-3) and np.isclose(jtvec.sum() * 0.01, step @ step, rtol=1e-3) and bool(diag)

    say("11 Jvec, Jtvec and getJtJdiag agree with the data", derivative)

    def layer():
        flat = discretize.TensorMesh([[10.0] * 3, [10.0] * 3], "CC")
        v9, m9 = unit[:9], chi[:9]
        out = []
        for model_type in ("scalar", "vector"):
            sim = mag.SimulationEquivalentSourceLayer(
                flat, 0.0, -5.0, survey=make_survey(["tmi"]), model_type=model_type, engine="geoana",
                chiMap=maps.IdentityMap(nP=9 if model_type == "scalar" else 27),
            )
            if model_type == "scalar":
                sim.M = v9
            out.append(sim.dpred(m9 if model_type == "scalar" else (m9[:, None] * v9).ravel(order="F")))
        return ratio(*out)

    say("12 equivalent source layer (a subclass)", layer)

    def workaround():
        sim = make()
        sim.M = unit * 50000.0
        return ratio(sim.dpred(chi), make(model_type="vector").dpred((chi[:, None] * unit).ravel(order="F")))

    say("13 the workaround, M already in nT", workaround)

    def before_survey():
        sim = mag.Simulation3DIntegral(box, chiMap=maps.IdentityMap(nP=27))
        sim.M = unit
        sim.survey = make_survey(["tmi"])
        return ratio(sim.dpred(chi), make(model_type="vector").dpred((chi[:, None] * unit).ravel(order="F")))

    say("14 M set before the survey", before_survey)

    def new_strength(use_M):
        sim = make()
        if use_M:
            sim.M = unit
        else:
            sim.M  # noqa: B018  (the default is worked out here, and kept)
        sim.survey = make_survey(["tmi"], strength=25000.0)
        fresh = make(survey=make_survey(["tmi"], strength=25000.0))
        if use_M:
            want = make(model_type="vector", survey=fresh.survey).dpred((chi[:, None] * unit).ravel(order="F"))
        else:
            want = fresh.dpred(chi)
        return ratio(sim.dpred(chi), want)

    say("15 M set, then a survey with half the strength", lambda: new_strength(True))
    say("16 default M read, then a survey with half the strength", lambda: new_strength(False))

    def after_data():
        sim = make()
        first = sim.dpred(chi)
        sim.M = unit
        return "ignored, no warning" if np.array_equal(first, sim.dpred(chi)) else "used"

    say("17 M set after data were computed once", after_data)

    def one_vector():
        make().M = [0.0, 0.0, -1.0]
        return "accepted"

    say("18 one vector for all 27 cells", one_vector)


if __name__ == "__main__":  # case 9 starts processes that import this file again
    main()
