"""simpeg/simpeg issue 1875: the target misfit is three times too large for magnetic amplitude data.

Run with any Python that has simpeg installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
The set-up is the report's: 100 stations, one amplitude per station, noise with a standard deviation of 5 nT.
"""

import contextlib
import io
import sys

import discretize
import numpy as np

import simpeg
from simpeg import directives, maps
from simpeg.potential_fields import magnetics

mesh = discretize.TensorMesh([[(10.0, 10)], [(10.0, 10)], [(10.0, 5)]], "CCN")
x = np.linspace(-45, 45, 10)
stations = discretize.utils.ndgrid(x, x, np.r_[5.0])
true_model = np.where(np.linalg.norm(mesh.cell_centers + [0, 0, 25], axis=1) < 16, 0.05, 1e-4)
STD = 5.0


def make_survey(components):
    rx = magnetics.receivers.Point(stations, components=components)
    return magnetics.Survey(magnetics.UniformBackgroundField([rx], 50000.0, 90.0, 0.0))


def make_misfit(components, amplitude):
    sim = magnetics.Simulation3DIntegral(
        mesh, survey=make_survey(components), chiMap=maps.IdentityMap(mesh), is_amplitude_data=amplitude
    )
    clean = sim.dpred(true_model)
    noise = np.random.default_rng(0).normal(0, STD, clean.size)
    # one number per station, so the data need a one-component survey
    data = simpeg.Data(make_survey("tmi"), clean + noise, standard_deviation=STD)
    return simpeg.data_misfit.L2DataMisfit(data, sim)


def targets(misfit):
    """The default target of every directive that counts the data."""
    return {
        "TargetMisfit": directives.TargetMisfit(dmisfit=misfit).target,
        "MultiTargetMisfits": directives.MultiTargetMisfits(dmisfit=misfit).phi_d_star[0],
        "UpdateIRLS": directives.UpdateIRLS(dmisfit=misfit).misfit_from_chi_factor(1.0),
        "PairedBetaSchedule": directives.PairedBetaSchedule(dmisfit=misfit).target[0],
        "MovingAndMultiTargetStopping": directives.MovingAndMultiTargetStopping(dmisfit=misfit).target[0],
    }


def invert(misfit):
    """The report's inversion: cool beta until TargetMisfit stops it. Returns the final data misfit."""
    problem = simpeg.inverse_problem.BaseInvProblem(
        misfit,
        simpeg.regularization.WeightedLeastSquares(mesh),
        simpeg.optimization.InexactGaussNewton(maxIter=40),
        beta=4e4,
    )
    cooling = directives.BetaSchedule(coolingFactor=1.5, coolingRate=1)
    with contextlib.redirect_stdout(io.StringIO()):
        simpeg.inversion.BaseInversion(problem, [cooling, directives.TargetMisfit()]).run(np.full(mesh.nC, 1e-3))
    return problem.phi_d


def main():
    ok = True
    for name, components, amplitude in (
        ("total field (always worked)", "tmi", False),
        ("amplitude", ["bx", "by", "bz"], True),
    ):
        misfit = make_misfit(components, amplitude)
        for directive, target in targets(misfit).items():
            good = target == misfit.nD
            ok &= good
            print(f"{'ok  ' if good else 'FAIL'} {name}: {misfit.nD} data, {directive} target {target:.0f}")
        final = invert(misfit)
        good = final < misfit.nD
        ok &= good
        print(
            f"{'ok  ' if good else 'FAIL'} {name}: {misfit.nD} data, inversion stopped at a data misfit of {final:.0f}"
        )

    print("simpeg from", simpeg.__file__, file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
