"""Inputs the report does not mention: written and read back as h5ad, zarr v2 and zarr v3. No verdict, only what happens."""

import tempfile
import warnings
from pathlib import Path

import anndata as ad
import h5py
import numpy as np
import pandas as pd
import zarr

warnings.simplefilter("ignore")
nan = np.nan


def rec(*columns):
    dtype = [(name, "O") for name in "abc"[: len(columns)]]
    return np.rec.fromarrays([np.array(c, dtype=object) for c in columns], dtype=dtype)


cases = {
    "all NaN next to strings": rec([nan, nan], ["x", "é"]),
    "same, plain structured array": np.array(rec([nan, nan], ["x", "é"])),
    "floats and NaN": rec([1.5, nan]),
    "np.float32 objects": rec([np.float32(0.5), nan]),
    "NaN mixed with strings": rec(["x", nan]),
    "None": rec([None, None]),
    "pd.NA": rec([pd.NA, pd.NA]),
    "integers": rec([1, 2]),
    "the string 'nan'": rec(["nan", "x"]),
    "no rows": rec([]),
}
with tempfile.TemporaryDirectory() as tmp, h5py.File(Path(tmp, "a.h5"), "w") as h5:
    stores = {"h5ad": h5} | {f"zarr v{v}": zarr.open_group(Path(tmp, f"v{v}"), mode="w", zarr_format=v) for v in (2, 3)}
    for i, (name, value) in enumerate(cases.items()):
        for fmt, store in stores.items():
            try:
                ad.io.write_elem(store, str(i), value)
                back = ad.io.read_elem(store[str(i)])
                print(f"{name} | {fmt} | {back.tolist()} {[back.dtype[j].str for j in range(len(back.dtype))]}")
            except Exception as e:
                print(f"{name} | {fmt} | {type(e).__name__}: {e}".splitlines()[0])
print(f"anndata from {ad.__path__[0]}")
