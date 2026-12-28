"""SCIInstitute/UncertainSCI issue 127: building a PCE from fewer samples than basis functions raises LinAlgError.

Run with any Python that has UncertainSCI installed. Exit 0 = the bug is gone, exit 1 = the bug is there.
The first case is the report's script. The others check the leave-one-out error against its definition.
"""

import sys

import numpy as np

import UncertainSCI
import UncertainSCI.distributions as distributions
import UncertainSCI.pce as pce
from UncertainSCI.utils.linalg import lstsq_loocv_error


def report():
    """3 samples, 3 parameters, order 4: 35 basis functions."""
    samples = np.array([[0.1, 0.4, 0.7], [0.2, 0.5, 0.8], [0.3, 0.6, 0.9]])
    output = np.array([[1.0, 4.0], [2.0, 5.0], [3.0, 6.0]])
    d = [
        distributions.BetaDistribution(alpha=1.0, beta=1.0, bounds=np.array((par.min(), par.max())))
        for par in samples.T
    ]
    p = pce.PolynomialChaosExpansion(distribution=d, order=4, plabels=["param1", "param2", "param3"])
    p.set_samples(samples)
    p.build(model_output=output)
    return np.allclose(p.pce_eval(samples), output)


def refit(A, b, w):
    """Leave each sample out, refit with numpy's least squares, predict the sample left out."""
    total = 0.0
    for m in range(len(A)):
        keep = np.arange(len(A)) != m
        total = total + w[m] * (b[m] - A[m] @ np.linalg.lstsq(A[keep], b[keep], rcond=None)[0]) ** 2
    return np.sqrt(total / len(A))


def matches_refit(M, N):
    rng = np.random.default_rng(0)
    A, b, w = rng.normal(size=(M, N)), rng.normal(size=(M, 2)), rng.random(M)
    return np.allclose(lstsq_loocv_error(A, b, w), refit(A, b, w), rtol=1e-8)


def main():
    cases = [("the report's script builds and reproduces its 3 samples", report)]
    for M, N in ((40, 20), (21, 20), (20, 20), (19, 20), (3, 35)):
        cases.append((f"leave-one-out error, {M} samples, {N} unknowns", lambda M=M, N=N: matches_refit(M, N)))

    ok = True
    for name, case in cases:
        try:
            good, why = case(), ""
        except np.linalg.LinAlgError as err:
            good, why = False, f": LinAlgError: {err}"
        ok &= bool(good)
        print(f"{'ok  ' if good else 'FAIL'} {name}{why}")

    print("UncertainSCI from", UncertainSCI.__file__, file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
