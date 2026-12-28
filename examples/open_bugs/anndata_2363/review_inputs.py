"""Inputs tried by the reviewer, written and read back as h5ad, zarr v2 and zarr v3. No verdict, only what happens.

The last part is scanpy's filter on made-up counts where a chosen number of genes stands out in each of two groups.
"""

import tempfile
import warnings
from decimal import Decimal
from pathlib import Path

import anndata as ad
import h5py
import numpy as np
import pandas as pd
import scanpy as sc
import zarr

warnings.simplefilter("ignore")
sc.settings.verbosity = 0
nan = np.nan


def rec(*columns, names="ab"):
    columns = [np.array(c, dtype=object) for c in columns]
    return np.rec.fromarrays(columns, dtype=[(n, "O") for n in names[: len(columns)]])


def beside(other):
    return np.rec.fromarrays([np.array([nan, nan], dtype=object), np.array(other)], names="a,b")


def two_d(second):
    out = np.empty((2, 2), dtype=[("a", "O"), ("b", second)])
    out["a"] = nan
    out["b"] = "x"
    return out


six = rec([nan] * 6, list("uvwxyz"))
view = ad.AnnData(np.zeros((3, 2)), uns={"r": rec([nan] * 3, list("xyz"))})[:2]
cases = {
    "every second row": six[::2],
    "rows reversed": six[::-1],
    "field names 'names' and 'dtype'": rec([nan, nan], ["x", "y"], names=["names", "dtype"]),
    "uns of an AnnData view": view.uns["r"],
    "one row": rec([nan]),
    "beside a float64 field": beside([1.0, 2.0]),
    "beside a U field": beside(["p", "q"]),
    "beside an S field": beside([b"p", b"q"]),
    "two dimensions": two_d("O"),
    "no dimensions": np.array((nan, "x"), dtype=[("a", "O"), ("b", "O")]),
    "field with a title": np.array([(nan, "x")], dtype=[(("Title", "a"), "O"), ("b", "O")]),
    "infinity and -0.0": rec([np.inf, -0.0]),
    "np.longdouble objects": rec([np.longdouble(1) / 3, np.longdouble(nan)]),
    "integer and NaN": rec([1, nan]),
    "True and NaN": rec([True, nan]),
    "None and NaN": rec([None, nan]),
    "pd.NaT": rec([pd.NaT, pd.NaT]),
    "Decimal('NaN')": rec([Decimal("NaN")] * 2),
    "NaN, then one string": rec([nan, nan, nan, "x"]),
    "strings": rec(["x", "é"]),
    "bytes": rec([b"x", b"y"]),
    "empty strings": rec(["", ""]),
}


def filtered(up_a, up_b, **filters):
    x = np.random.default_rng(0).poisson(1, (60, 20)).astype("f4")
    x[:30, :up_a] += 20
    x[30:, 10 : 10 + up_b] += 20
    adata = ad.AnnData(np.log1p(x))
    adata.obs["g"] = pd.Categorical(["A"] * 30 + ["B"] * 30)
    sc.tl.rank_genes_groups(adata, groupby="g")
    sc.tl.filter_rank_genes_groups(adata, groupby="g", max_out_group_fraction=1.1, **filters)
    return adata.uns["rank_genes_groups_filtered"]["names"]


for names in [filtered(3, 3), filtered(3, 0), filtered(0, 0), filtered(0, 0, min_fold_change=100)]:
    kept = [int(pd.notna(names[g]).sum()) for g in "AB"]
    cases[f"scanpy, genes kept in groups A and B: {kept[0]} and {kept[1]} of {len(names)}"] = names

written = 0
with tempfile.TemporaryDirectory() as tmp, h5py.File(Path(tmp, "a.h5"), "w") as h5:
    stores = {"h5ad": h5} | {f"zarr v{v}": zarr.open_group(Path(tmp, f"v{v}"), mode="w", zarr_format=v) for v in (2, 3)}
    for i, (name, value) in enumerate(cases.items()):
        for fmt, store in stores.items():
            try:
                ad.io.write_elem(store, str(i), value)
                back = ad.io.read_elem(store[str(i)])
                written += 1
                shown = f"{len(back)} rows" if back.size > 6 else back.tolist()
                print(f"{name} | {fmt} | {shown} {[back.dtype[j].str for j in range(len(back.dtype))]}")
            except Exception as e:
                print(f"{name} | {fmt} | {type(e).__name__}: {e}".splitlines()[0][:150])
print(f"{written} of {len(cases) * len(stores)} writes worked ({len(cases)} inputs)")
print(f"anndata from {ad.__path__[0]}")
