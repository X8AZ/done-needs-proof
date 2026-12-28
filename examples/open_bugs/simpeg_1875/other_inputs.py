"""More inputs for simpeg issue 1875, beyond the report's. Prints what each one gives; it does not judge.

Run it on simpeg without and with patch.diff applied (first in PYTHONPATH) and compare.
"""

import contextlib
import io

import numpy as np

import simpeg
from simpeg import directives
from reproduce import make_misfit, mesh

amplitude = make_misfit(["bx", "by", "bz"], True)
total = make_misfit("tmi", False)


def quiet(function):
    with contextlib.redirect_stdout(io.StringIO()):
        return function()


both = amplitude + 0.5 * total
print("1 joint, amplitude + 0.5 * total field, TargetMisfit:", directives.TargetMisfit(dmisfit=both).target)
print("2 joint, MultiTargetMisfits:", directives.MultiTargetMisfits(dmisfit=both).phi_d_star)
print("3 joint, PairedBetaSchedule:", directives.PairedBetaSchedule(dmisfit=both).target)
print("4 the workaround chifact=1/3:", round(directives.TargetMisfit(dmisfit=amplitude, chifact=1 / 3).target, 1))
print("5 the workaround phi_d_star=100:", directives.TargetMisfit(dmisfit=amplitude, phi_d_star=100).target)
print("6 the workaround target=100:", directives.TargetMisfit(dmisfit=amplitude, target=100).target)


def irls():
    reg = simpeg.regularization.Sparse(mesh, norms=[1, 2, 2, 2])
    opt = simpeg.optimization.ProjectedGNCG(maxIter=40, lower=0.0)
    problem = simpeg.inverse_problem.BaseInvProblem(amplitude, reg, opt, beta=4e4)
    directive = directives.UpdateIRLS(max_irls_iterations=15, cooling_factor=1.5)
    simpeg.inversion.BaseInversion(problem, [directive]).run(np.full(mesh.nC, 1e-3))
    return problem.phi_d


print("7 sparse inversion with UpdateIRLS, 100 amplitudes, final data misfit:", round(quiet(irls)))


def saved_curves():
    problem = simpeg.inverse_problem.BaseInvProblem(
        amplitude, simpeg.regularization.WeightedLeastSquares(mesh), simpeg.optimization.InexactGaussNewton(maxIter=1)
    )
    save = directives.SaveOutputEveryIteration(on_disk=False)
    simpeg.inversion.BaseInversion(problem, [save]).run(np.full(mesh.nC, 1e-3))
    save.plot_tikhonov_curves()


try:
    quiet(saved_curves)
    print("8 SaveOutputEveryIteration.plot_tikhonov_curves: runs")
except AttributeError as error:
    print("8 SaveOutputEveryIteration.plot_tikhonov_curves: AttributeError:", error)
