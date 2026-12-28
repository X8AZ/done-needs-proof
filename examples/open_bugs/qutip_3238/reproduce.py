"""The report's example: the coupling strength alpha, given to the bath or moved into the coupling operator.

Both describe the same physics. Exit 0 if both give the same steady state to 1e-6 at every alpha, 1 if not.
"""

import sys
import warnings
from pathlib import Path

import numpy as np

warnings.simplefilter("ignore")
import qutip as qt  # noqa: E402

T = 0.5
H, X = 0.5 * qt.sigmaz(), qt.sigmax()


def excited_population(op, strength):
    env = qt.OhmicEnvironment(T=T, alpha=strength, wc=5.0, s=1.0)
    H_eff, c_ops = qt.UL_transform(H, (op, env))
    rho = qt.steadystate(H_eff(0), [c(0) for c in c_ops])
    return qt.expect(qt.fock_dm(2, 0), rho)


print(f"theory: {1 / (1 + np.exp(1 / T)):.5f}")
ok = True
for alpha in (1.0, 1e-3, 1e-7, 1e-10):
    in_operator = excited_population(np.sqrt(alpha) * X, 1.0)
    try:
        in_bath = excited_population(X, alpha)
        shown = f"{in_bath:.5f}"
        ok &= abs(in_bath - in_operator) < 1e-6
    except IndexError as error:
        shown, ok = f"IndexError: {error}", False
    print(f"alpha {alpha:g}: in the operator {in_operator:.5f}, in the bath {shown}")
print("qutip from", Path(qt.__file__).resolve().parent.parent)
sys.exit(0 if ok else 1)
