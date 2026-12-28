"""CausalRecourse, the public method, with each sampler as "sampler_handle". Needs CARLA's full environment.

    PYTHONPATH=PATH_TO_A_CARLA_CHECKOUT python end_to_end.py

The recorded output, before and after the patch, is in end_to_end.txt.
"""

import warnings

warnings.filterwarnings("ignore")

import numpy as np  # noqa: E402
import torch  # noqa: E402

from carla.data.causal_model import CausalModel  # noqa: E402
from carla.models.catalog import MLModelCatalog  # noqa: E402
from carla.models.negative_instances import predict_negative_instances  # noqa: E402
from carla.recourse_methods.catalog.causal_recourse import CausalRecourse, samplers  # noqa: E402

np.random.seed(0)
torch.manual_seed(0)
scm = CausalModel("sanity-3-lin")
data = scm.generate_dataset(1000)
model = MLModelCatalog(data, model_type="linear", load_online=False, backend="pytorch")
model.train(learning_rate=0.01, epochs=5, batch_size=16, force_train=True)
factuals = predict_negative_instances(model, data.df)[:3]

for handle in (samplers.sample_true_m0, samplers.sample_true_m2):
    for seed in (1, 2):
        np.random.seed(seed)
        try:
            cfs = CausalRecourse(model, {"scm": scm, "sampler_handle": handle}).get_counterfactuals(factuals)
            moved = (cfs[["x1", "x2", "x3"]] - factuals[["x1", "x2", "x3"]]).round(2).values.tolist()
            print(f"{handle.__name__}, seed {seed}: {len(cfs)} rows, change of (x1, x2, x3): {moved}")
        except TypeError as error:
            print(f"{handle.__name__}, seed {seed}: TypeError: {error}")
