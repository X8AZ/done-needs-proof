"""The report's example: GEOX given a plain dict, then the same settings as a GEOXConfig.

Exit 0 if both choose the same markets, 1 if not.
"""

import sys
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
import mlsynth
from mlsynth import GEOX
from mlsynth.config_models import GEOXConfig

rng = np.random.default_rng(0)
J, T = 8, 60
F = np.cumsum(rng.normal(size=T))
Y = (np.array([100., 110., 120., 130., 140., 150., 160., 170.])[None, :]
     + 5 * F[:, None] + rng.normal(0, 3, (T, J)))
units = [f"u{j}" for j in range(J)]
df = pd.DataFrame([{"unit": units[j], "t": t, "y": float(Y[t, j])}
                   for j in range(J) for t in range(T)])
cfg = dict(df=df, outcome="y", unitid="unit", time="t", treatment_size=2,
           durations=[8], effect_sizes=[0.05, 0.10], n_backtests=3, seed=0)


def chosen(config):
    try:
        return list(GEOX(config).fit().selected_units)
    except Exception as error:
        return f"{type(error).__name__}: {error}"


as_config = chosen(GEOXConfig(**cfg))
as_dict = chosen(cfg)
print("GEOX(GEOXConfig(**cfg)).fit():", as_config)
print("GEOX(cfg).fit():", as_dict)
print("mlsynth from", Path(mlsynth.__file__).resolve().parent.parent)
sys.exit(0 if as_dict == as_config == ["u1", "u4"] else 1)
