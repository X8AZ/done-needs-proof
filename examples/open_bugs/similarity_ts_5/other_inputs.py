"""Compare kl_divergence before and after patch.diff on 6,000 random inputs, then run the whole tool on flat data.

Same environment as check_patch.py. The two versions are imported side by side as sts_before and sts_after.
"""

import importlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import warnings
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("similarity_ts").origin).parent
warnings.simplefilter("ignore")


def discounted(distances):
    """The amount the old code takes off every non-zero distance, and which non-zero distances it leaves <= 0."""
    zeros = (distances == 0).sum()
    amount = 1e-6 * zeros / max(len(distances) - zeros, 1)
    return (distances != 0) & (distances <= amount)


def kind(x, y):
    before, after = old(x, y), new(x, y)
    if not np.isfinite(after):
        return "not finite after"
    if not np.isfinite(before):
        return "not finite before, finite after"
    if before == after:
        return "same value"
    r = cKDTree(x).query(x, k=2, eps=0.01)[0][:, 1]
    s = cKDTree(y).query(x, k=1, eps=0.01)[0]
    if discounted(r).any() and (discounted(r) == discounted(s)).all():
        return "changed, was negative / negative"
    return "changed, other reason"


# The whole tool, choosing the window by kl: a load of 0.5, a hair higher in every 50th reading.
WHOLE_TOOL = """
import numpy as np
from similarity_ts.metrics.metric_config import MetricConfig
from similarity_ts.similarity_ts import SimilarityTs
from similarity_ts.similarity_ts_config import SimilarityTsConfig
ts1 = np.full((200, 1), 0.5)
ts1[::50, 0] += [0.00001, 0.00002, 0.00003, 0.00004]
ts2 = np.linspace(0, 1, 100).reshape(1, -1, 1)
config = SimilarityTsConfig(MetricConfig(["kl"]), window_selection_metric="kl")
for _, name, result in SimilarityTs(ts1, ts2, config).get_metric_computer():
    print(f"{name} {result['Multivariate']:.6f}")
"""

with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}
    shutil.copytree(installed, Path(tmp, "sts_before"))
    shutil.copytree(installed, Path(tmp, "src", "similarity_ts"))
    subprocess.run(["git", "apply", "--include=src/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
    shutil.move(Path(tmp, "src", "similarity_ts"), Path(tmp, "sts_after"))
    sys.path.insert(0, tmp)
    old = importlib.import_module("sts_before.metrics.kl").Kl.kl_divergence
    new = importlib.import_module("sts_after.metrics.kl").Kl.kl_divergence

    rng = np.random.default_rng(0)
    for group in ("no duplicates", "rounded to a grid", "mostly flat"):
        tally, sizes = Counter(), [0.0]
        for _ in range(2000):
            n, m, d = rng.integers(3, 200), rng.integers(3, 200), rng.integers(1, 4)
            scale = 10.0 ** rng.integers(-8, 4)
            x, y = rng.random((n, d)), rng.random((m, d))
            if group == "rounded to a grid":
                x, y = x.round(1), y.round(1)
            if group == "mostly flat":
                x, y = np.where(rng.random((n, 1)) < 0.95, 0.5, x), np.where(rng.random((m, 1)) < 0.95, 0.5, y)
            x, y = x * scale, y * scale
            tally[kind(x, y)] += 1
            if np.isfinite(old(x, y)):
                sizes.append(abs(new(x, y) - old(x, y)))
        print(f"{group}: " + ", ".join(f"{v} {k}" for k, v in sorted(tally.items())))
        print(f"{group}, largest change of a finite value: {max(sizes):.4f}")

    for label in ("before", "after"):
        shutil.copytree(Path(tmp, f"sts_{label}"), Path(tmp, label, "similarity_ts"))
        run = subprocess.run(
            [sys.executable, "-c", WHOLE_TOOL], env={**env, "PYTHONPATH": str(Path(tmp, label))}, capture_output=True, text=True
        )
        print(f"whole tool {label}: {run.stdout.strip() or run.stderr.strip().splitlines()[-1]}")
