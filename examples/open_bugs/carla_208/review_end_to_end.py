"""How good are the actions CausalRecourse picks with each sampler? Needs CARLA's full environment and patch.diff.

    PYTHONPATH=PATH_TO_A_PATCHED_CARLA_CHECKOUT python review_end_to_end.py

For ten factuals it prints how often each chosen action gives class 1 over 2000 fresh samples from the same sampler, and
how many of the rows CausalRecourse returns are class 1. The recorded output is in review_end_to_end.txt.
"""

import warnings

warnings.filterwarnings("ignore")

import numpy as np  # noqa: E402
import torch  # noqa: E402

from carla.data.causal_model import CausalModel  # noqa: E402
from carla.models.catalog import MLModelCatalog  # noqa: E402
from carla.models.negative_instances import predict_negative_instances  # noqa: E402
from carla.recourse_methods.catalog.causal_recourse import CausalRecourse, samplers  # noqa: E402
from carla.recourse_methods.catalog.causal_recourse.sampler import Sampler  # noqa: E402

COLUMNS = ["x1", "x2", "x3"]

np.random.seed(0)
torch.manual_seed(0)
scm = CausalModel("sanity-3-lin")
data = scm.generate_dataset(1000)
model = MLModelCatalog(data, model_type="linear", load_online=False, backend="pytorch")
model.train(learning_rate=0.01, epochs=5, batch_size=16, force_train=True)
factuals = predict_negative_instances(model, data.df)[:10]


def class_1(frame):
    return np.asarray(model.predict(frame[COLUMNS])).reshape(-1) > 0.5


for handle in (samplers.sample_true_m0, samplers.sample_true_m2):
    for seed in (1, 2):
        np.random.seed(seed)
        method = CausalRecourse(model, {"scm": scm, "sampler_handle": handle})
        search, actions = method.compute_optimal_action_set, []

        def record(*args):
            found = search(*args)
            actions.append(found[0])
            return found

        method.compute_optimal_action_set = record
        returned = method.get_counterfactuals(factuals)
        shares = [
            round(float(class_1(Sampler(scm).sample(2000, factual, action, handle)).mean()), 2)
            for (_, factual), action in zip(factuals.iterrows(), actions)
        ]
        print(f"{handle.__name__}, seed {seed}: class 1 over 2000 fresh samples, per action: {shares}")
        print(f"{handle.__name__}, seed {seed}: returned rows that are class 1: {class_1(returned).sum()} of 10")
