"""Inputs tried by the reviewing agent for CARLA issue 208, through CARLA's own Sampler and CausalModel.

    python review_inputs.py PATH_TO_A_CARLA_CHECKOUT

Needs the same light packages as check_patch.py. Exit 0 = every input is right. Output: review_inputs.txt.
"""

import inspect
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
from carla.data.load_scm import distributions as dist  # noqa: E402
from carla.data.load_scm import load_scm  # noqa: E402
from carla.recourse_methods.catalog.causal_recourse.sampler import Sampler  # noqa: E402
from carla.recourse_methods.catalog.causal_recourse.samplers import sample_true_m0, sample_true_m2  # noqa: E402

N = 100_000


def model(name, equations, noise):
    """a causal model CARLA does not ship, registered the way sanity-3-lin is"""
    load_scm.scm_dict[name] = lambda: (equations, equations, noise, [*equations, *noise], [], [])
    return CausalModel(name)


sanity = CausalModel("sanity-3-lin")
factual = pd.Series({"x1": 0.5, "x2": 1.0, "x3": 3.0})


def run(n, action, scm=sanity, fact=factual, handle=sample_true_m2):
    np.random.seed(3)
    return Sampler(scm).sample(n, fact, action, handle)


def near(values, mean, var):
    """mean within 5 standard errors, variance within 5 percent"""
    return abs(values.mean() - mean) < 5 * (var / N) ** 0.5 and abs(values.var() - var) < 0.05 * var


def means(frame):
    return [round(float(v), 1) for v in frame.mean()]


def one_sample():
    got = run(1, {"x1": 2.0})
    return got.shape == (1, 3) and got.notna().all().all(), got.shape


def two_actions():
    got = run(N, {"x1": 2.0, "x2": -1.0})
    return (got.x2 == -1).all() and near(got.x3, 0.1 - 0.25, 1), means(got)


def last_node():
    got = run(5, {"x3": 9.0})
    return (got == [0.5, 1, 9]).all().all(), means(got)


def every_node():
    got = run(5, {"x1": 1.0, "x2": 2.0, "x3": 3.0})
    return (got == [1, 2, 3]).all().all(), means(got)


def extra_label():
    got = run(5, {"x2": 0.0}, fact=pd.Series({"x3": 3.0, "label": 0.0, "x1": 0.5, "x2": 1.0}))
    return list(got) == ["x1", "x2", "x3"] and (got.x1 == 0.5).all(), list(got)


def dict_factual():
    return run(5, {"x1": 1.0}, fact=dict(factual)).equals(run(5, {"x1": 1.0})), "same as a Series"


def diamond():
    equations = {
        "x1": lambda n_samples: n_samples,
        "x2": lambda n_samples, x1: 3 * x1 + n_samples,
        "x3": lambda n_samples, x1: -x1 + n_samples,
        "x4": lambda n_samples, x2, x3: x2 * x3 + n_samples,
    }
    noise = {"u1": dist.Normal(0, 1), "u2": dist.Normal(0, 0.25), "u3": dist.Normal(0, 1), "u4": dist.Uniform(0, 2)}
    got = run(N, {"x1": 2.0}, model("diamond", equations, noise), pd.Series(1.0, index=list(equations)))
    # x4 = x2 * x3 + u4: mean 6 * -2 + 1, variance 6**2 * 1 + 2**2 * 0.25 + 0.25 * 1 + 1/3
    return near(got.x2, 6, 0.25) and near(got.x3, -2, 1) and near(got.x4, -11, 37.25 + 1 / 3), means(got)


def other_noise():
    equations = {"x1": lambda n_samples: n_samples}
    equations.update({f"x{i}": lambda n_samples, x1: x1 + n_samples for i in range(2, 6)})
    noise = {
        "u1": dist.Normal(0, 1),
        "u2": dist.Bernoulli(0.3),
        "u3": dist.Poisson(4),
        "u4": dist.Gamma(2, 3),
        "u5": dist.MixtureOfGaussians([0.5, 0.5], [-2, 1], [1.5, 1]),
    }
    scm, fact = model("other", equations, noise), pd.Series(1.0, index=list(equations))
    got = run(N, {"x1": 10.0}, scm, fact)
    good = near(got.x2, 10.3, 0.21) and near(got.x3, 14, 4) and near(got.x4, 16, 18) and near(got.x5, 9.5, 3.5)
    return good and run(1, {"x1": 10.0}, scm, fact).shape == (1, 5), means(got)


def second_root():
    equations = {
        "x1": lambda n_samples: n_samples,
        "x2": lambda n_samples: n_samples,
        "x3": lambda n_samples, x1, x2: x1 - x2 + n_samples,
    }
    scm = model("collider", equations, {f"u{i}": dist.Normal(0, 1) for i in (1, 2, 3)})
    got = run(N, {"x1": 1.0}, scm, pd.Series({"x1": 7.0, "x2": 5.0, "x3": 0.0}))
    return (got.x2 == 5).all() and near(got.x3, -4, 1), means(got)


def by_keyword():
    frame = pd.DataFrame({"x1": [2.0, 3.0], "x2": [np.nan] * 2}, index=[40, 7])
    np.random.seed(0)
    three = sample_true_m2("x2", sanity, frame)
    np.random.seed(0)
    named = sample_true_m2(node="x2", scm=sanity, samples_df=frame, factual_instance=factual)
    return three.equals(named) and list(named.index) == [40, 7], "same as three arguments, index kept"


def reports_adapter():
    got = run(5, {"x1": 1.0}, handle=lambda node, scm, frame, _: sample_true_m2(node, scm, frame))
    np.random.seed(3)
    x2 = -1.0 + sanity.noise_distributions["u2"].sample(5)
    return np.allclose(got.x2, x2), "a wrapper that drops the fourth argument still works"


def same_parameters():
    names = [list(inspect.signature(f).parameters) for f in (sample_true_m0, sample_true_m2)]
    return names[0] == names[1], names[1]


bad = 0
for check in (
    one_sample,
    two_actions,
    last_node,
    every_node,
    extra_label,
    dict_factual,
    diamond,
    other_noise,
    second_root,
    by_keyword,
    reports_adapter,
    same_parameters,
):
    try:
        good, seen = check()
    except TypeError as error:
        good, seen = False, f"TypeError: {error}"
    bad += not good
    print(f"{'ok  ' if good else 'FAIL'} {check.__name__}: {seen}")
print(f"{bad} of 12 wrong")
sys.exit(bool(bad))
