"""carla-recourse/CARLA issue 208: samplers.sample_true_m2 cannot be used as a sampling_handle.

    python reproduce.py PATH_TO_A_CARLA_CHECKOUT

Exit 0 = the bug is gone, exit 1 = the bug is there. Runs CARLA's own Sampler, samplers and CausalModel. Only the
package __init__ files are skipped, because they import TensorFlow 1.14 and PyTorch, which nothing here uses.
"""

import sys
import types
from pathlib import Path

import numpy as np
import pandas as pd

root = Path(sys.argv[1]).resolve()
for name in ("carla", "carla.data", "carla.recourse_methods.catalog.causal_recourse"):
    parts = name.split(".")
    for i in range(1, len(parts) + 1):
        package = types.ModuleType(".".join(parts[:i]))
        package.__path__ = [str(root.joinpath(*parts[:i]))]
        sys.modules.setdefault(package.__name__, package)

from carla.data.causal_model import CausalModel  # noqa: E402
from carla.recourse_methods.catalog.causal_recourse import samplers  # noqa: E402
from carla.recourse_methods.catalog.causal_recourse.sampler import Sampler  # noqa: E402

N = 200_000


class ZeroNoise:
    def sample(self, count):
        return np.zeros(count)


class ToySCM:
    """The report's model: x1 -> x2, x2 = 2 * x1 + noise, with the noise switched off."""

    structural_equations_np = {"x1": lambda noise: noise, "x2": lambda noise, x1: 2 * x1 + noise}
    noise_distributions = {"u2": ZeroNoise()}
    get_non_descendents = staticmethod(lambda node: set() if node == "x1" else {"x1"})
    get_topological_ordering = staticmethod(lambda: iter(["x1", "x2"]))
    get_parents = staticmethod(lambda node: [] if node == "x1" else ["x1"])


# CARLA's own model: x2 = -x1 + u2, x3 = 0.05 * x1 + 0.25 * x2 + u3, u2 and u3 standard normal
scm = CausalModel("sanity-3-lin")
factual = pd.Series({"x1": 0.5, "x2": 1.0, "x3": 3.0})


def sample(handle, action, factual=factual, scm=scm, n=N):
    np.random.seed(0)
    return Sampler(scm).sample(n, factual, action, handle)


def near(values, mean, var):
    """mean and variance within 5 standard errors"""
    return abs(values.mean() - mean) < 5 * (var / N) ** 0.5 and abs(values.var() - var) < 5 * var * (2 / N) ** 0.5


def report_example():
    got = sample(samplers.sample_true_m2, {"x1": 2.0}, pd.Series({"x1": 1.0, "x2": 3.0}), ToySCM(), 1)
    return got.to_dict("records") == [{"x1": 2.0, "x2": 4.0}], got.to_dict("records")


def set_x1():
    got = sample(samplers.sample_true_m2, {"x1": 2.0})
    good = (got.x1 == 2).all() and near(got.x2, -2, 1) and near(got.x3, 0.1 - 0.5, 1 + 0.25**2)
    return good, f"mean x2 {got.x2.mean():.2f}, mean x3 {got.x3.mean():.2f}"


def set_x2():
    got = sample(samplers.sample_true_m2, {"x2": 2.0})
    good = (got.x1 == 0.5).all() and (got.x2 == 2).all() and near(got.x3, 0.025 + 0.5, 1)
    return good, f"mean x3 {got.x3.mean():.2f}"


def noise_is_new():
    other = pd.Series({"x1": 0.5, "x2": -7.0, "x3": 9.0})
    good = sample(samplers.sample_true_m2, {"x1": 2.0}).equals(sample(samplers.sample_true_m2, {"x1": 2.0}, other))
    return good, "same draws for two factuals that differ in x2 and x3"


def m0_unchanged():
    got = sample(samplers.sample_true_m0, {"x1": 2.0}, n=1).iloc[0]
    # abduction: u2 = 1 + 0.5 = 1.5, u3 = 3 - 0.025 - 0.25 = 2.725
    return np.allclose(got, [2.0, -0.5, 0.1 - 0.125 + 2.725]), [round(float(v), 3) for v in got]


def direct_call():
    frame = pd.DataFrame({"x1": [2.0], "x2": [np.nan]})
    got = samplers.sample_true_m2("x2", ToySCM(), frame)
    return got.tolist() == [4.0], got.tolist()


ok = True
for label, check in (
    ("report: x1 set to 2, no noise", report_example),
    ("sanity-3-lin, x1 set to 2: means and variances of x2 and x3", set_x1),
    ("sanity-3-lin, x2 set to 2: x1 kept, mean and variance of x3", set_x2),
    ("sample_true_m2 does not use the factual's own noise", noise_is_new),
    ("sample_true_m0 through Sampler.sample", m0_unchanged),
    ("sample_true_m2 called directly with three arguments", direct_call),
):
    try:
        good, seen = check()
    except TypeError as error:
        good, seen = False, f"TypeError: {error}"
    ok &= bool(good)
    print(f"{'ok  ' if good else 'FAIL'} {label}: {seen}")
sys.exit(0 if ok else 1)
