"""The second agent's inputs for simpeg issue 1875: cases that the report and other_inputs.py do not have.

Prints what each one gives; it does not judge. Run it with simpeg without and with patch.diff first in PYTHONPATH:
    PYTHONPATH=COPY_OF_SIMPEG python review_inputs.py 2>/dev/null
The results of both runs are in result.json under "review".
"""

import contextlib
import io
import warnings

import discretize
import numpy as np

import simpeg
from reproduce import STD, invert, make_misfit, make_survey, mesh, stations, targets, true_model
from simpeg import directives, maps
from simpeg.data_misfit import L2DataMisfit
from simpeg.electromagnetics import frequency_domain as fdem
from simpeg.electromagnetics import viscous_remanent_magnetization as vrm
from simpeg.meta import MetaSimulation
from simpeg.potential_fields import gravity, magnetics

warnings.filterwarnings("ignore")
XYZ = ["bx", "by", "bz"]
start = np.full(mesh.nC, 1e-3)


def show(name, function):
    try:
        with contextlib.redirect_stdout(io.StringIO()):
            value = function()
    except Exception as error:
        value = f"{type(error).__name__}: {str(error)[:90]}"
    print(f"{name}: {value}")


def five(misfit):
    """The five default targets, as one number if they agree."""
    found = sorted({float(v) for v in targets(misfit).values()})
    return f"{misfit.nD} data, targets {found}"


def misfit_of(sim, data_survey=None, dobs=None, std=STD):
    survey = sim.survey if data_survey is None else data_survey
    dobs = np.ones(survey.nD) if dobs is None else dobs
    return L2DataMisfit(simpeg.Data(survey, dobs, standard_deviation=std), sim)


def amplitude_sim(survey, **kwargs):
    kwargs.setdefault("chiMap", maps.IdentityMap(mesh))
    return magnetics.Simulation3DIntegral(mesh, survey=survey, is_amplitude_data=True, **kwargs)


def amplitude_with_noise(seed, sim=None, model=true_model):
    sim = sim or amplitude_sim(make_survey(XYZ))
    clean = sim.dpred(model)
    noise = np.random.default_rng(seed).normal(0, STD, clean.size)
    return misfit_of(sim, make_survey("tmi"), clean + noise)


# --- amplitude data in other shapes ---------------------------------------------------------------------------------


def split_receivers():
    field = magnetics.UniformBackgroundField(
        [magnetics.receivers.Point(part, components=XYZ) for part in (stations[:30], stations[30:])], 50000.0, 90.0, 0.0
    )
    return five(misfit_of(amplitude_sim(magnetics.Survey(field)), make_survey("tmi")))


def one_station():
    def survey(components):
        rx = magnetics.receivers.Point(stations[:1], components=components)
        return magnetics.Survey(magnetics.UniformBackgroundField([rx], 50000.0, 90.0, 0.0))

    return five(misfit_of(amplitude_sim(survey(XYZ)), survey("tmi")))


def vector_model():
    sim = amplitude_sim(make_survey(XYZ), chiMap=maps.IdentityMap(nP=3 * mesh.nC), model_type="vector")
    return five(misfit_of(sim, make_survey("tmi")))


def gravity_survey_for_the_data():
    rx = gravity.receivers.Point(stations, components="gz")
    survey = gravity.Survey(gravity.SourceField([rx]))
    return five(misfit_of(amplitude_sim(make_survey(XYZ)), survey))


show("1 amplitude, two receiver groups", split_receivers)
show("2 amplitude, one station", one_station)
show("3 amplitude of a magnetization vector model", vector_model)
show("4 amplitude data held in a gravity survey", gravity_survey_for_the_data)

# --- whole inversions -----------------------------------------------------------------------------------------------


def ten_seeds():
    finals = [round(float(invert(amplitude_with_noise(seed)))) for seed in range(1, 11)]
    return f"100 data each, final data misfits {finals}"


def model_error():
    """Distance from the true model, relative to the true model's size, for seeds 1 to 10."""
    errors = []
    for seed in range(1, 11):
        misfit = amplitude_with_noise(seed)
        invert(misfit)
        errors.append(
            round(float(np.linalg.norm(misfit.simulation.model - true_model) / np.linalg.norm(true_model)), 3)
        )
    return errors


def not_stored():
    sim = amplitude_sim(make_survey(XYZ), store_sensitivities="forward_only", engine="choclo")
    return round(float(invert(amplitude_with_noise(0, sim))))


def joint(directive_list, dmisfit):
    reg = simpeg.regularization.WeightedLeastSquares(mesh)
    problem = simpeg.inverse_problem.BaseInvProblem(
        dmisfit, reg, simpeg.optimization.InexactGaussNewton(maxIter=40), beta=4e4
    )
    simpeg.inversion.BaseInversion(problem, directive_list).run(start)
    return problem


def joint_multi_target():
    amplitude, total = make_misfit(XYZ, True), make_misfit("tmi", False)
    stop = directives.MultiTargetMisfits()
    problem = joint([directives.BetaSchedule(coolingFactor=1.5, coolingRate=1), stop], amplitude + total)
    each = [round(float(m(problem.model))) for m in (amplitude, total)]
    return f"targets {stop.DMtarget}, final data misfits {each}, {problem.opt.iter} iterations"


show("5 the report's inversion, ten other noise seeds", ten_seeds)
show("6 relative error of the recovered model, the same ten", model_error)
show("7 the report's inversion, sensitivities not stored (choclo)", not_stored)
show("8 joint inversion of amplitude and total field, MultiTargetMisfits", joint_multi_target)

# --- things that already counted right, or never had a survey count to use ------------------------------------------


def all_components():
    names = ["bx", "by", "bz", "bxx", "bxy", "tmi"]
    sim = magnetics.Simulation3DIntegral(mesh, survey=make_survey(names), chiMap=maps.IdentityMap(mesh))
    return five(misfit_of(sim))


def meta_simulation():
    sims = [
        magnetics.Simulation3DIntegral(mesh, survey=make_survey(c), chiMap=maps.IdentityMap(mesh)) for c in ("tmi", XYZ)
    ]
    return five(misfit_of(MetaSimulation(sims, [maps.IdentityMap(mesh)] * 2)))


def frequency_domain():
    small = discretize.TensorMesh([4, 4, 4], "CCC")
    receivers = [fdem.receivers.PointMagneticFluxDensity(np.zeros((3, 3)), "z", part) for part in ("real", "imag")]
    survey = fdem.Survey([fdem.sources.MagDipole(receivers, frequency=f) for f in (1.0, 10.0)])
    return five(misfit_of(fdem.Simulation3DMagneticFluxDensity(small, survey=survey, sigmaMap=maps.IdentityMap(small))))


def active_times():
    """The one other survey whose count can shrink: only the times inside an interval are data."""
    cube = discretize.TensorMesh([2, 2, 2], "CCN")
    wave = vrm.waveforms.StepOff()
    receiver = vrm.receivers.Point(np.zeros((3, 3)), times=np.logspace(-4, -1, 10), field_type="dbdt", orientation="z")
    survey = vrm.Survey([vrm.sources.MagDipole([receiver], np.r_[0.0, 0.0, 5.0], [0.0, 0.0, 1.0], wave)])
    survey.set_active_interval(1e-3, 1e-2)
    sim = vrm.Simulation3DLinear(cube, survey=survey, xiMap=maps.IdentityMap(cube))
    return f"{survey._nD_all} times in all, " + five(misfit_of(sim))


def linear():
    line = discretize.TensorMesh([8])
    receiver = simpeg.survey.BaseRx(np.zeros((5, 1)))
    survey = simpeg.survey.BaseSurvey([simpeg.survey.BaseSrc([receiver])])
    sim = simpeg.simulation.LinearSimulation(line, G=np.ones((5, 8)), model_map=maps.IdentityMap(nP=8), survey=survey)
    return five(misfit_of(sim))


def objective_without_a_count():
    """A home-made term in the sum with a simulation but no nD."""

    class Term(simpeg.objective_function.L2ObjectiveFunction):
        simulation = make_misfit("tmi", False).simulation

    return directives.TargetMisfit(dmisfit=make_misfit("tmi", False) + Term(nP=mesh.nC)).target


def objective_without_a_simulation():
    """A home-made term in the sum with neither."""
    term = simpeg.objective_function.L2ObjectiveFunction(nP=mesh.nC)
    return directives.TargetMisfit(dmisfit=make_misfit("tmi", False) + term).target


def nested():
    inner = simpeg.objective_function.ComboObjectiveFunction([make_misfit(XYZ, True)], [1.0], unpack_on_add=False)
    return directives.TargetMisfit(dmisfit=inner + make_misfit("tmi", False)).target


show("9 six components, not amplitude", all_components)
show("10 meta simulation, total field and three components", meta_simulation)
show("11 frequency-domain EM", frequency_domain)
show("12 LinearSimulation", linear)
show("13 a home-made term with a simulation but no nD", objective_without_a_count)
show("14 a home-made term without a simulation", objective_without_a_simulation)
show("15 a sum inside a sum", nested)

# --- the other places in simpeg/directives that read survey.nD ------------------------------------------------------


def other_readers(use):
    misfit = make_misfit(XYZ, True)
    problem = simpeg.inverse_problem.BaseInvProblem(
        misfit, simpeg.regularization.WeightedLeastSquares(mesh), simpeg.optimization.InexactGaussNewton(maxIter=1)
    )
    save = directives.SaveOutputEveryIteration(on_disk=False)
    extra = directives.PGI_AddMrefInSmooth()
    extra.chifact = 1.0
    jacobi = directives.Update_Wj()
    inversion = simpeg.inversion.BaseInversion(problem, [save])
    inversion.run(start)
    extra.inversion = jacobi.inversion = inversion
    return use(save, extra, jacobi)


def load_results(save, extra, jacobi):
    table = io.StringIO("\n".join(" ".join("1" for _ in range(9)) for _ in range(2)))
    save.load_results(table)
    return save.target_misfit


show("16 SaveOutputEveryIteration.load_results", lambda: other_readers(load_results))
show("17 PGI_AddMrefInSmooth.DMtarget, without MultiTargetMisfits", lambda: other_readers(lambda s, e, j: e.DMtarget))
show("18 Update_Wj with its default k", lambda: other_readers(lambda s, e, j: j.endIter()))
show("19 viscous magnetization, 3 stations, a window of active times", active_times)
