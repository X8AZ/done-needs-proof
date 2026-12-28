"""Bad dicts, a specification file, and what must not change. Exit 0 = as expected."""

import sys
import tempfile
import warnings
from pathlib import Path

import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
import mlsynth
from mlsynth import GEOX, load_spec, save_spec
from mlsynth.config_models import GEOXConfig

rng = np.random.default_rng(1)
F = np.cumsum(rng.normal(size=60))
df = pd.DataFrame([{"unit": f"u{j}", "t": t, "y": 100 + 10 * j + 5 * F[t] + rng.normal(0, 3)}
                   for j in range(8) for t in range(60)])
cfg = dict(df=df, outcome="y", unitid="unit", time="t", treatment_size=2,
           durations=[8], effect_sizes=[0.05, 0.10], n_backtests=3, seed=0)
ok = True


def check(name, call, expected):
    global ok
    try:
        got = call()
    except Exception as error:
        got = type(error).__name__
    ok &= got == expected
    print(f"{'ok  ' if got == expected else 'FAIL'} {name}: {got}")


def built(config):
    GEOX(config)
    return "accepted"


def same_design(**extra):
    a, b = GEOX({**cfg, **extra}).fit(), GEOX(GEOXConfig(**cfg, **extra)).fit()
    return a.selected_units == b.selected_units and a.power.equals(b.power)


def from_file():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "geox.json")
        save_spec(cfg, path, estimator="GEOX")
        return load_spec(path, df=df).fit().selected_units == GEOX(GEOXConfig(**cfg)).fit().selected_units


def left_alone():
    given = dict(cfg)
    GEOX(given).fit()
    return given.keys() == cfg.keys() and all(given[k] is cfg[k] for k in cfg)


check("misspelled field, when built", lambda: built({**cfg, "treatment_sizes": 2}), "MlsynthConfigError")
check("required field missing, when built",
      lambda: built({k: v for k, v in cfg.items() if k != "treatment_size"}), "MlsynthConfigError")
check("wrong type, when built", lambda: built({**cfg, "alpha": "high"}), "MlsynthConfigError")
check("value out of range, when built", lambda: built({**cfg, "alpha": 2.0}), "MlsynthConfigError")
check("column not in the panel, when built", lambda: built({**cfg, "outcome": "z"}), "MlsynthDataError")
check("empty dict, when built", lambda: built({}), "MlsynthConfigError")
check("dict and config give the same design, default engine", same_design, True)
check("dict and config give the same design, engine augsynth",
      lambda: same_design(engine="augsynth", inference="conformal"), True)
check("save_spec, load_spec, fit", from_file, True)
check("the caller's dict is left as it was", left_alone, True)
config = GEOXConfig(**cfg)
check("a GEOXConfig is kept as the same object", lambda: GEOX(config).config is config, True)
print("mlsynth from", Path(mlsynth.__file__).resolve().parent.parent)
sys.exit(0 if ok else 1)
