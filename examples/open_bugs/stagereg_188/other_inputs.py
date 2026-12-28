"""More inputs for the residual scale, against numpy.average in float64 (no stagereg or JAX code in the expected value).

Random squared residuals split into 1 to 4 batches; weights absent, equal, fractional or with zeros; targets of shape
(n,), (n, 1) and (n, 3); weights of shape (n,), (n, 1) and, for three outputs, (n, 3). Prints one line per kind.
"""

import sys
from collections import Counter

import jax.numpy as jnp
import numpy as np
import stagereg
from stagereg.core import Batch
from stagereg.jax.supervised_staged import _mean_squared_residual

rng = np.random.default_rng(188)
wrong, total = Counter(), Counter()
for kind in ("absent", "equal", "fractional", "with zeros", "absent in some batches"):
    for shape in ((), (1,), (3,)):
        for weight_shape in ((), (1,), (3,)) if shape == (3,) else ((), (1,)):
            for _ in range(10):
                batches, residuals, weights = [], [], []
                for b in range(int(rng.integers(1, 5))):
                    n = int(rng.integers(2, 40))
                    r = (rng.lognormal(0, 2, (n, *shape)) * 1e-3).astype(np.float32)
                    w = {
                        "absent": lambda s: np.ones(s),
                        "equal": lambda s: np.full(s, 0.37),
                        "fractional": lambda s: rng.uniform(0.1, 5, s),
                        "with zeros": lambda s: np.r_[1.0, rng.integers(0, 2, n - 1)].reshape(n, *[1] * (len(s) - 1)) * np.ones(s),
                        "absent in some batches": lambda s: rng.uniform(0.1, 5, s) if b % 2 else np.ones(s),
                    }[kind]((n, *weight_shape)).astype(np.float32)
                    none = kind == "absent" or (kind == "absent in some batches" and b % 2 == 0)
                    batches.append(Batch(inputs=None, targets=jnp.asarray(r), sample_weight=None if none else jnp.asarray(w)))
                    residuals.append(r.reshape(n, -1))
                    weights.append(np.broadcast_to(w.reshape(n, -1), residuals[-1].shape))
                want = np.average(np.concatenate(residuals).astype(float), weights=np.concatenate(weights).astype(float))
                got = _mean_squared_residual(lambda *, split, epoch: batches)
                total[kind] += 1
                wrong[kind] += abs(got / want - 1) > 1e-5
for kind, n in total.items():
    print(f"weights {kind}: {wrong[kind]} of {n} wrong")


def outcome(r, w):
    try:
        return f"{_mean_squared_residual(lambda *, split, epoch: [Batch(inputs=None, targets=jnp.asarray(r), sample_weight=jnp.asarray(w))]):.6g}"
    except ValueError as e:
        return f"ValueError: {e}"


print("all weights zero ->", outcome([[1.0], [4.0]], [0.0, 0.0]))
print("two rows, three weights ->", outcome([[1.0], [4.0]], [1.0, 1.0, 1.0]))
print("nan in a zero-weight row ->", outcome([[1.0], [np.nan]], [1.0, 0.0]))
print("integer weights ->", outcome([[1.0], [4.0]], [3, 1]))
print("boolean weights ->", outcome([[1.0], [4.0]], [True, False]))
print("stagereg from", stagereg.__file__)
sys.exit(1 if sum(wrong.values()) else 0)
