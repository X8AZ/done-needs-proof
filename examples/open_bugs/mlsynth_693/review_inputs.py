"""The second agent's inputs, none of them in reproduce.py or other_inputs.py. Exit 0 = as expected with the patch.

"ok"/"FAIL" lines are judged against the GEOXConfig form or a sister estimator; "note" lines are only recorded.
"""

import copy
import pickle
import sys
import tempfile
import types
import warnings
from collections import OrderedDict
from pathlib import Path

import numpy as np
import pandas as pd

warnings.simplefilter("ignore")
import mlsynth
from mlsynth import GEOX, PANGEO, load_spec, save_spec
from mlsynth.config_models import GEOXConfig

rng = np.random.default_rng(7)
F = np.cumsum(rng.normal(size=60))
df = pd.DataFrame([{"unit": f"u{j}", "t": t, "y": 100 + 10 * j + 5 * F[t] + rng.normal(0, 3),
                    "state": f"s{j // 2}", "pop": 10.0 * (j + 1), "post": int(t >= 52)}
                   for j in range(8) for t in range(60)])
cfg = dict(df=df, outcome="y", unitid="unit", time="t", treatment_size=2,
           durations=[8], effect_sizes=[0.05, 0.10], n_backtests=3, n_draws=30, seed=0)
adjacency = pd.DataFrame(0.0, index=[f"u{j}" for j in range(8)], columns=[f"u{j}" for j in range(8)])
adjacency.loc["u2", "u6"] = adjacency.loc["u6", "u2"] = 1.0  # the pair chosen without it
results = []


def outcome(call):
    try:
        return call()
    except Exception as error:
        return f"{type(error).__name__}: {str(error).splitlines()[0][:90]}"


def judge(name, good, got):
    results.append(bool(good))
    print(f"{'ok  ' if good else 'FAIL'} {name}: {got}")


def same(name, base=cfg, make=dict, **extra):
    """The dict form must give what the GEOXConfig form gives: design and table, or the same error."""
    given = make({**base, **extra})

    def run(build):
        result = GEOX(build()).fit()
        return list(result.selected_units), result.power.to_json()

    want = outcome(lambda: run(lambda: GEOXConfig(**{**base, **extra})))
    got = outcome(lambda: run(lambda: given))
    show = got if isinstance(got, str) else got[0]
    judge(name, got == want, show)


def error_class(call):
    return outcome(call).split(":")[0] if isinstance(outcome(call), str) else "accepted"


def from_yaml():
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp, "geox.yaml")
        spec = {k: v for k, v in cfg.items() if k != "df"}
        save_spec(spec, path, estimator="GEOX")
        got = load_spec(path, df=df, adjacency=adjacency).fit()
        want = GEOX(GEOXConfig(**cfg, adjacency=adjacency)).fit()
        return got.selected_units == want.selected_units and got.power.equals(want.power)


same("several region sizes and durations", treatment_size=[1, 2, 3], durations=[6, 8])
same("clusters, a size band and a forbidden market", cluster_col="state", size_col="pop", max_size=75.0,
     not_to_be_treated=["u2"])
same("a forced market", to_be_treated=["u1"])
same("adjacency table", adjacency=adjacency)
same("a panel with a post period (realized readout)", post_col="post")
same("rows out of order", base={**cfg, "df": df.sample(frac=1, random_state=3)})
same("integer market names", base={**cfg, "df": df.assign(unit=df.unit.str[1:].astype(int))}, to_be_treated=[3])
same("two worker processes", n_jobs=2)
same("sum scale, DTW ranking, cost", how="sum", dtw=0.5, cpic=2.0)
same("augsynth with ridge and iid conformal", engine="augsynth", augment="ridge", conformal_type="iid", ns=100)
same("numbers given as text and as numpy scalars", treatment_size=np.int64(2), n_backtests="3", alpha=np.float64(0.1))
same("OrderedDict", make=OrderedDict)
same("design that cannot be met: the same error as a GEOXConfig", to_be_treated=["u0", "u1"], cluster_col="state")

result = outcome(from_yaml)
judge("YAML file, adjacency attached by load_spec", result is True, result)
for name, bad in (("df is None", {**cfg, "df": None}),
                  ("df is a list of rows", {**cfg, "df": df.to_dict("records")}),
                  ("a field of another estimator (treat)", {**cfg, "treat": "post"}),
                  ("sdid with conformal inference", {**cfg, "inference": "conformal"})):
    got = error_class(lambda: GEOX(bad))
    judge(f"{name}, when built", got == "MlsynthConfigError", got)
twice = {**cfg, "df": pd.concat([df, df.iloc[:1]])}
got = error_class(lambda: GEOX(twice))
judge("a market-period given twice, when built", got == "MlsynthDataError", got)


def cause():
    try:
        GEOX({**cfg, "alpha": "high"})
    except Exception as error:
        return type(error.__cause__).__name__
    return "accepted"


got = cause()
judge("pydantic's error kept as the cause", got == "ValidationError", got)


def twice_same():
    model = GEOX(dict(cfg))
    first, second = model.fit(), model.fit()
    third = pickle.loads(pickle.dumps(copy.deepcopy(model))).fit()
    return first.power.equals(second.power) and first.power.equals(third.power)


got = outcome(twice_same)
judge("fit twice, and after a deep copy and pickle", got is True, got)


def subclass():
    class Mine(GEOX):
        def __init__(self, config):
            super().__init__({**config, "seed": 5})
    return Mine(cfg).fit().power.equals(GEOX(GEOXConfig(**{**cfg, "seed": 5})).fit().power)


got = outcome(subclass)
judge("a subclass that passes a dict on", got is True, got)

print("note a dict with a key that is not text: GEOX", error_class(lambda: GEOX({**cfg, 1: 2})),
      "| PANGEO", error_class(lambda: PANGEO({1: 2})))
print("note a read-only mapping, when built:", error_class(lambda: GEOX(types.MappingProxyType(cfg))),
      "| fit:", outcome(lambda: GEOX(types.MappingProxyType(cfg)).fit()))
print(f"checks failed: {results.count(False)} of {len(results)}")
print("mlsynth from", Path(mlsynth.__file__).resolve().parent.parent)
sys.exit(0 if all(results) else 1)
