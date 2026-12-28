"""squidpy #1400: on random points, are Ripley's F and G inside the range of squidpy's own simulations?

The data and the call are the report's; the wording of the output and the exit code are added. Exit 1 = bug present.
"""

import sys

import numpy as np
import pandas as pd
import squidpy as sq
from anndata import AnnData

rng = np.random.default_rng(0)
xy = rng.uniform(0, 100, (2000, 2))
c = pd.Categorical(np.where(rng.random(2000) < 0.5, "a", "b"))
adata = AnnData(np.zeros((2000, 1)), obs={"c": c}, obsm={"spatial": xy})
n = int((c == "a").sum())

bad = False
for mode in "FG":
    for k in (1, 2):
        res = sq.gr.ripley(
            adata, cluster_key="c", mode=mode, n_neigh=k, n_observations=n, n_simulations=99, max_dist=6, n_steps=7,
            rng=0, copy=True,
        )  # fmt: skip
        obs = res[f"{mode}_stat"].query("c == 'a'")["stats"].to_numpy()
        sims = res["sims_stat"].groupby("bins")["stats"]
        lo, mean, hi = sims.min().to_numpy(), sims.mean().to_numpy(), sims.max().to_numpy()
        outside = int(((obs < lo) | (obs > hi)).sum())
        gap = np.abs(obs - mean).max()
        # one bin just outside is chance (99 simulations: about 2 in 100 per bin); a gap of 0.1 is not
        verdict = "FAIL" if gap > 0.1 else "ok  "
        bad |= gap > 0.1
        print(
            f"{verdict} {mode} n_neigh={k}: at r=1 observed {obs[1]:.3f}, simulated {lo[1]:.3f} to {hi[1]:.3f}; "
            f"bins outside: {outside} of 7; largest gap to the simulated mean {gap:.3f}"
        )
print(f"squidpy from {sq.__path__[0]}")
sys.exit(int(bad))
