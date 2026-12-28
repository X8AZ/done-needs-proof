"""Inputs tried by the reviewing agent, none of them in the report or in other_inputs.py. All at weak coupling.

Each prints the largest relative difference between the default (convolution) method and a reference that does not use
the cutoff's default: the "eigen" method, the bath's own power spectrum, or the same strength written in the operator.
An input is wrong if it differs by more than 3% or raises. Exit 0 if none is wrong, 1 if any is.
"""

import sys
import warnings
from pathlib import Path

import numpy as np

warnings.simplefilter("ignore")
import qutip as qt  # noqa: E402

A = 1e-6
H, X = 0.5 * qt.sigmaz(), qt.sigmax()


def ohmic(alpha, T=0.5, wc=5.0, s=1.0):
    return qt.OhmicEnvironment(T=T, alpha=alpha, wc=wc, s=s)


def bose(w, T):  # S(w) of J(w) = w exp(-w / 5), written by hand
    w = np.where(w == 0, 1e-9, w)
    return 2 * w * np.exp(-np.abs(w) / 5) / (1 - np.exp(-np.clip(w / T, -500, 500)))


def jump(env, method="convolution", H=H, X=X, **jc):
    options = {"ULME_creation": method, "use_lamb_shift": False}
    if jc:
        options["JC_options"] = jc
    return qt.UL_transform(H, (X, env), options=options)[1][0](0).full()


def against_eigen(env, H=H, X=X, **jc):
    return jump(env, "convolution", H, X, **jc), jump(env, "eigen", H, X)


def steady_two_baths():
    """Heat flow through two coupled qubits between a hot and a cold bath."""
    I2 = qt.qeye(2)
    H2 = (H & I2) + 0.8 * (I2 & H) + 0.2 * (X & X)

    def flow(method):
        def part(op, T):
            options = {"ULME_creation": method, "use_lamb_shift": False}
            return qt.UL_transform(H2, (op, ohmic(A, T)), options=options)[1][0](0)

        hot, cold = part(X & I2, 1.0), part(I2 & X, 0.2)
        rho = qt.steadystate(H2, [hot, cold])
        gain = hot * rho * hot.dag() - (hot.dag() * hot * rho + rho * hot.dag() * hot) / 2
        return np.array([(H2 * gain).tr()])

    return flow("convolution"), flow("eigen")


def evolve(H, strength_in_bath, times, **options):
    pair = (X, ohmic(A)) if strength_in_bath else (A**0.5 * X, ohmic(1.0))
    return qt.ulmesolve(H, qt.basis(2, 0), times, pair, e_ops=[qt.sigmaz()], options=options).expect[0]


def decay():
    times = np.linspace(0, 1 / A, 6)
    exact = evolve(H, True, times, ULME_creation="eigen", use_lamb_shift=False)
    return evolve(H, True, times, use_lamb_shift=False), exact


def driven_jump():
    drive = qt.QobjEvo([H, [0.3 * X, lambda t: np.cos(0.7 * t)]])
    in_bath, in_operator = (
        np.array([qt.UL_transform(drive, pair)[1][0](t).full() for t in (0.0, 1.3)])
        for pair in ((X, ohmic(A)), (A**0.5 * X, ohmic(1.0)))
    )
    return in_bath, in_operator


def lamb_shift():
    def shift(pair):
        return (qt.UL_transform(H, pair)[0](0) - H).full()

    return shift((X, ohmic(A))), shift((A**0.5 * X, ohmic(1.0)))


def spectrum_back():
    g = ohmic(A).jump_correlator_function()
    back = qt.BosonicEnvironment.from_jump_correlator(g)
    w = np.linspace(0.5, 4, 8)
    return back.power_spectrum(w), ohmic(A).power_spectrum(w)


def small_units():
    """The report's qubit with every energy a thousand times smaller, at strength 1."""
    return against_eigen(ohmic(1.0, T=0.5e-3, wc=5e-3), 1e-3 * H)


from_J = qt.BosonicEnvironment.from_spectral_density
from_S = qt.BosonicEnvironment.from_power_spectrum
ladder = qt.Qobj(np.diag([0.0, 1.0, 2.5]))
ladder_x = qt.Qobj([[0, 1, 0.5], [1, 0, 1], [0.5, 1, 0]])
INPUTS = {
    "Drude-Lorentz, range set by hand": lambda: against_eigen(
        qt.DrudeLorentzEnvironment(T=0.5, lam=0.1 * A, gamma=1.0), wMax=2000.0),
    "power spectrum given as a function": lambda: against_eigen(from_S(lambda w: A * bose(w, 0.5), T=0.5)),
    "peaked power spectrum": lambda: against_eigen(from_S(lambda w: A * np.exp(-2 * (w - 1) ** 2), T=1.0)),
    "spectral density given as a function": lambda: against_eigen(
        from_J(lambda w: A * w * np.exp(-w / 5), T=0.5)),
    "very narrow cavity": lambda: against_eigen(
        qt.UnderDampedEnvironment(T=0.0, lam=A**0.5, w0=1.2, gamma=1e-3)),
    "nearly zero temperature": lambda: against_eigen(ohmic(A, T=1e-3)),
    "strongly sub-Ohmic, T=0": lambda: against_eigen(ohmic(A, T=0.0, s=0.1)),
    "small energy units, strength 1": small_units,
    "three levels": lambda: against_eigen(ohmic(A), ladder, ladder_x),
    "only rtol given": lambda: against_eigen(ohmic(A), rtol=1e-4),
    "heat flow between two baths": steady_two_baths,
    "decay with ulmesolve": decay,
    "driven qubit": driven_jump,
    "Lamb shift": lamb_shift,
    "spectrum rebuilt from the correlator": spectrum_back,
}
wrong = 0
for name, run in INPUTS.items():
    try:
        got, want = run()
        error = np.abs(got - want).max() / np.abs(want).max()
        shown, bad = f"{error:.2%}", not error <= 0.03
    except Exception as problem:
        shown, bad = f"{type(problem).__name__}: {problem}", True
    wrong += bad
    print(f"{'WRONG' if bad else 'ok':6}{name:38}{shown}", flush=True)
print(f"inputs: {len(INPUTS)}, wrong: {wrong}")

# Not judged: two settings that are wrong both before and after the patch, for reasons of their own.
# At T > 0 a sub-Ohmic bath has an infinite power spectrum at frequency 0. conv_tol is absolute too, but is off by default.
print(f"not judged, theory {1 / (1 + np.exp(2)):.4f}:")
SETTINGS = [(f"sub-Ohmic s={s}, T=0.5, strength {a:g}", ohmic(a, s=s), {}) for s in (0.7, 0.9) for a in (1.0, A, 1e-8)]
SETTINGS += [(f"conv_tol=1e-4, strength {a:g}", ohmic(a), {"conv_tol": 1e-4}) for a in (1.0, 1e-8)]
for name, env, options in SETTINGS:
    try:
        H_eff, c_ops = qt.UL_transform(H, (X, env), options={"use_lamb_shift": False, **options})
        shown = f"{qt.expect(qt.fock_dm(2, 0), qt.steadystate(H_eff(0), [c(0) for c in c_ops])):.4f}"
    except Exception as problem:
        shown = f"{type(problem).__name__}: {problem}"
    print(f"      {name:40}{shown}")
print("qutip from", Path(qt.__file__).resolve().parent.parent)
sys.exit(1 if wrong else 0)
