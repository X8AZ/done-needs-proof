"""Second check of squidpy #1400: 17 inputs that neither the report nor the first author's scripts tried.

Usage: python -W ignore check_patch.py review_inputs.py, in the environment NOTE.md names. Output: review_inputs.txt.
"""

import numpy as np
import pandas as pd
import squidpy as sq
from anndata import AnnData


def data(xy, labels):
    obs = {"c": pd.Categorical(np.asarray(labels).astype(int).astype(str))}
    return AnnData(np.zeros((len(xy), 1)), obs=obs, obsm={"spatial": np.asarray(xy)})


def show(name, adata, modes="FG", **kw):
    kw = {"n_simulations": 99, "rng": 0, "copy": True, "max_dist": 10, "n_steps": 11, **kw}
    for mode in modes:
        try:
            res = sq.gr.ripley(adata, cluster_key="c", mode=mode, **kw)
        except ValueError as e:
            print(f"{name} | {mode} | ValueError: {e}", flush=True)
            continue
        obs = res[f"{mode}_stat"].pivot(index="bins", columns="c", values="stats").to_numpy()[1:]
        sims = res["sims_stat"].pivot(index="bins", columns="simulations", values="stats").to_numpy()[1:]
        outside = (obs < sims.min(1)[:, None]) | (obs > sims.max(1)[:, None])
        gap = np.abs(obs - sims.mean(1)[:, None]).max(0).round(3)
        # bins where the cluster and every simulation have reached 1, yet the p-value is 0
        flat = ((obs == 1) & (sims == 1).all(1)[:, None] & (res["pvalues"].T[1:] == 0)).sum(0)
        print(
            f"{name} | {mode} | per cluster: bins outside {outside.sum(0).tolist()} of {len(obs)}, "
            f"largest gap to the simulated mean {gap.tolist()}, bins with p = 0 where every curve is 1 {flat.tolist()}",
            flush=True,
        )


def rng(seed):
    return np.random.default_rng([seed, 77])


def square(seed, n):
    return rng(seed).uniform(0, 100, (n, 2))


half = np.arange(1000) % 2
A = data(square(1, 1000), half)
DEFAULTS = {"max_dist": None, "n_steps": 50}  # with n_neigh=2 and n_observations=1000

print(f"squidpy from {sq.__path__[0]}")
show("1 n_neigh=5", A, n_neigh=5, n_observations=500)
show("2 n_neigh=20", A, n_neigh=20, n_observations=500, max_dist=25)
show("3 manhattan, n_neigh=3", A, n_neigh=3, metric="manhattan", n_observations=500)
r = rng(2)
t, q = r.uniform(0, 2 * np.pi, 1000), 50 * np.sqrt(r.uniform(0, 1, 1000))
show("4 disc-shaped tissue", data(np.c_[q * np.cos(t), q * np.sin(t)], half), n_observations=500)
sizes = np.repeat([0, 1, 2], [200, 500, 1500])
show("5 clusters of 200, 500 and 1500, n_observations=500", data(square(3, 2200), sizes), n_observations=500)
gx, gy = np.meshgrid(np.arange(32), np.arange(32))
hexagons = 3 * np.c_[(gx + 0.5 * (gy % 2)).ravel(), (gy * np.sqrt(3) / 2).ravel()]
show("6 hexagonal spots, random labels", data(hexagons, rng(4).permutation(1024) % 2), n_observations=512)
show("7 whole-pixel positions", data(rng(5).integers(0, 100, (1000, 2)), half), n_observations=500)
grid = np.stack(np.meshgrid(np.arange(20), np.arange(20)), -1).reshape(-1, 2) * 5 + 2.5
xy = np.r_[grid, square(6, 400)]
show("8 cluster 0 regular, cluster 1 random", data(xy, np.repeat([0, 1], 400)), n_observations=400)
r = rng(7)
clumps = r.uniform(5, 95, (20, 2))[r.integers(0, 20, 500)] + r.normal(0, 3, (500, 2))
xy = np.r_[clumps, r.uniform(0, 100, (500, 2))]
show("9 cluster 0 clumped, cluster 1 random", data(xy, np.repeat([0, 1], 500)), n_observations=500)
big = data(square(8, 4000), np.arange(4000) % 2)
show("10 clusters of 2000, all defaults", big, **DEFAULTS)
show("11 clusters of 2000, distances up to 5", big, max_dist=5)
show("12 clusters of 1000, all defaults", data(square(9, 4000), np.arange(4000) % 4), **DEFAULTS)
show("13 clusters of 300, all defaults", data(square(10, 600), np.arange(600) % 2), **DEFAULTS)
show("14 n_neigh=10, n_observations=5", A, n_neigh=10, n_observations=5)
show("15 n_neigh=5, n_observations=5", A, n_neigh=5, n_observations=5, max_dist=100)
show("16 a cluster of 3, n_neigh=5", data(square(1, 1000), np.arange(1000) > 2), n_neigh=5, n_observations=500)
show("17 mode L", A, modes="L", n_observations=500)
