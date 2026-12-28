"""Second agent's inputs: kl_divergence and Js().compute_distance before and after patch.diff, then the window chosen.

Same environment as check_patch.py. Each version runs in its own process. "nan windows" counts the windows of ts1 whose
distance to ts2 is not finite, which the tool can never select.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent

ONE_VERSION = r"""
import json, warnings
import numpy as np
from similarity_ts.metrics.js import Js
from similarity_ts.metrics.kl import Kl
from similarity_ts.metrics.metric_config import MetricConfig
from similarity_ts.similarity_ts import SimilarityTs
from similarity_ts.similarity_ts_config import SimilarityTsConfig

warnings.simplefilter("ignore")
rng = np.random.default_rng(1)
col = lambda values: np.asarray(values, dtype=float).reshape(-1, 1)
square, sine = col(np.tile([0, 1], 100)), col(np.sin(np.linspace(0, 20, 200)))
spread = col(np.linspace(-1, 1, 50) + 0.0123)
near = lambda n, distance: col([0] * (n - 1) + [distance])
flat = np.where(rng.random((200, 2)) < 0.9, 0.5, 0.5 + 1e-5 * rng.random((200, 2)))
pairs = {
    "on/off square wave against a sine": (square, sine),
    "sensor rounded to 0.1, three columns": (rng.normal(size=(300, 3)).round(1), rng.normal(size=(200, 3)).round(1)),
    "integer counts": (rng.poisson(3, (500, 1)), rng.poisson(4, (400, 1))),
    "float32 rounded to 0.01": tuple(rng.normal(size=(n, 1)).round(2).astype("f4") for n in (300, 200)),
    "constant against another constant": (np.full((50, 2), 3.0), np.full((40, 2), 4.0)),
    "series against itself": (sine, sine),
    "every sample twice, against itself": (np.repeat(sine, 2, 0), np.repeat(sine, 2, 0)),
    "square wave and sine in units of 1e-9": (square * 1e-9, sine * 1e-9),
    "square wave and sine in units of 1e9": (square * 1e9, sine * 1e9),
    "nearly flat, two columns": (flat, spread.repeat(2, 1)),
    "the same rows shuffled": (rng.permutation(flat), spread.repeat(2, 1)),
    "two equal, one at half the discount": (near(3, 1e-6), spread),
    "two equal, one exactly at the discount": (near(3, 2e-6), spread),
    "two equal, one a rounding step above it": (near(3, 2e-6 * (1 + 2.3e-16)), spread),
    "two equal, one at twice the discount": (near(3, 4e-6), spread),
    "one sample in x": (sine[:1], sine),
}
out = {}
for name, (x, y) in pairs.items():
    try:
        out[name] = f"kl {Kl.kl_divergence(x, y):.4f}, js {Js().compute_distance(x, y):.4f}"
    except ZeroDivisionError:
        out[name] = "ZeroDivisionError"

# First half nearly flat, second half a wave; ts2 is a nearly flat series, so a flat window is the right choice.
ts1 = np.full((400, 1), 0.5)
ts1[:200:50, 0] += [1e-5, 2e-5, 3e-5, 4e-5]
ts1[200:, 0] += 0.3 * np.sin(np.arange(200) / 9) + rng.normal(0, 0.02, 200)
ts2 = np.full((100, 1), 0.50001)
ts2[::30, 0] += [1e-5, 3e-5, 6e-5, 1e-4]
for metric in ("kl", "js"):
    distance = {"kl": Kl(), "js": Js()}[metric].compute_distance
    config = SimilarityTsConfig(MetricConfig([metric]), stride=10, window_selection_metric=metric)
    try:
        tool = SimilarityTs(ts1, [ts2], config)
    except AssertionError as error:
        out[f"window chosen by {metric}"] = f"the tool stops: {error}"
        continue
    chosen = tool.ts1_ts2_associated_windows["ts2_0"]["most_similar_ts1_sample"]
    start = [10 * i for i, w in enumerate(tool.ts1_windows) if np.array_equal(w, chosen)][0]
    bad = sum(not np.isfinite(distance(w, ts2)) for w in tool.ts1_windows)
    out[f"window chosen by {metric}"] = f"starts at {start}, spread {np.ptp(chosen):.5f}, nan windows {bad} of {len(tool.ts1_windows)}"
print(json.dumps(out))
"""

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(Path(importlib.util.find_spec("similarity_ts").origin).parent, Path(tmp, "src", "similarity_ts"))
    env = {**os.environ, "PYTHONPATH": str(Path(tmp, "src")), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}
    results = []
    for patched in (False, True):
        if patched:
            subprocess.run(["git", "apply", "--include=src/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, "-c", ONE_VERSION], cwd=tmp, env=env, capture_output=True, text=True)
        if run.returncode:
            sys.exit(run.stderr)
        results.append(json.loads(run.stdout))

for name, before in results[0].items():
    after = results[1][name]
    print(f"{name}: " + (f"unchanged, {after}" if after == before else f"{before} -> {after}"))
