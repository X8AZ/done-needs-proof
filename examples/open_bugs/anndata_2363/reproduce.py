"""anndata #2363: can the result of scanpy's filter_rank_genes_groups be written when no gene passes the filter?

The data and the scanpy calls are the report's; the writing, reading back and exit code are added. Exit 1 = bug present.
"""

import sys
import tempfile
import warnings
from pathlib import Path

import anndata as ad
import numpy as np
import scanpy as sc

warnings.simplefilter("ignore")
adata = sc.datasets.blobs(n_centers=1, n_observations=10)
adata.obs["group"] = [0, 0, 0, 0, 0, 1, 1, 1, 1, 1]
adata.obs["group"] = adata.obs["group"].astype("category")
sc.tl.rank_genes_groups(adata, groupby="group")
sc.tl.filter_rank_genes_groups(adata, groupby="group")

names = adata.uns["rank_genes_groups_filtered"]["names"]
all_nan = all(isinstance(x, float) and np.isnan(x) for row in names.tolist() for x in row)
print(f"'names' has {len(names)} rows, fields {names.dtype}, all NaN: {all_nan}")

bad = not all_nan
with tempfile.TemporaryDirectory() as tmp:
    for fmt in ("h5ad", "zarr"):
        path = Path(tmp, f"test.{fmt}")
        try:
            getattr(adata, f"write_{fmt}")(path)
        except (TypeError, AttributeError) as e:
            bad = True
            print(f"FAIL {fmt}: {type(e).__name__}: {e}")
            continue
        back = getattr(ad, f"read_{fmt}")(path).uns["rank_genes_groups_filtered"]["names"]
        same = back.shape == names.shape and all(np.isnan(x) for row in back.tolist() for x in row)
        bad |= not same
        print(f"{'ok  ' if same else 'FAIL'} {fmt}: read back {len(back)} rows, fields {back.dtype}, all NaN: {same}")
print(f"anndata from {ad.__path__[0]}")
sys.exit(int(bad))
