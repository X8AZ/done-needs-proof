"""How often do random points fall outside squidpy's own simulated range, and is real structure still found?

Usage: python calibration.py [datasets]. Run it once per version of squidpy. The minimum and maximum of 99 simulations
should miss a random pattern in about 2 of 100 bins.
"""

import sys

import numpy as np
import pandas as pd
import squidpy as sq
from anndata import AnnData

DATASETS = int(sys.argv[1]) if len(sys.argv) > 1 else 40
N = 200  # points per cluster, and per simulation unless said otherwise


def random_points(rng):
    return rng.uniform(0, 100, (N, 2))


def clumped(rng):
    return np.clip(rng.uniform(0, 100, (20, 2))[rng.integers(0, 20, N)] + rng.normal(0, 3, (N, 2)), 0, 100)


def share_outside(pattern, mode, k, n_observations=N):
    out = []
    for seed in range(DATASETS):
        rng = np.random.default_rng([seed, 1400])
        xy = np.vstack([pattern(rng), random_points(rng)])
        adata = AnnData(np.zeros((2 * N, 1)), obs={"c": pd.Categorical(["a"] * N + ["b"] * N)}, obsm={"spatial": xy})
        res = sq.gr.ripley(
            adata, cluster_key="c", mode=mode, n_neigh=k, n_observations=n_observations, n_simulations=99,
            max_dist=10, n_steps=6, rng=seed, copy=True,
        )  # fmt: skip
        obs = res[f"{mode}_stat"].query("c == 'a'")["stats"].to_numpy()[1:]
        sims = res["sims_stat"].groupby("bins")["stats"]
        out.append((obs < sims.min().to_numpy()[1:]) | (obs > sims.max().to_numpy()[1:]))
    return f"{int(np.sum(out)):4d} of {np.size(out)}"


print(f"squidpy from {sq.__path__[0]}; {DATASETS} datasets, 5 bins each; bins outside the simulated range")
for mode in "FG":
    for k in (1, 2):
        print(f"{mode} n_neigh={k} random points: {share_outside(random_points, mode, k)}", flush=True)
    print(f"{mode} n_neigh=2 clumped points: {share_outside(clumped, mode, 2)}", flush=True)
print(f"F n_neigh=1 random points, n_observations=400: {share_outside(random_points, 'F', 1, 2 * N)}")
