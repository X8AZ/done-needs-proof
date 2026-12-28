"""coffea issue 1712: preprocessing can write steps that start after the last entry, such as [15, 13].

Run with coffea installed: python reproduce.py
Exit code 1 and "WRONG" lines before the fix, exit code 0 after it. The 13 entries and step size 2 are the issue's (as
summarised in candidates.jsonl); the parquet call, the public preprocess calls and the sweep were added here.
"""

import os
import sys
import tempfile
import warnings

import awkward as ak
import numpy as np
import uproot

from coffea.dataset_tools import DataGroupSpec, preprocess
from coffea.dataset_tools.preprocess import get_parquet_form_uuid_steps, get_steps

warnings.simplefilter("ignore")
wrong = 0


def check(what, got, want):
    global wrong
    wrong += got != want
    print(f"{'ok   ' if got == want else 'WRONG'} {what}: got {got}, wanted {want}")


def steps_of(function, path, object_path, step_size):
    normed = ak.Array(
        [{"file": path, "object_path": object_path, "steps": None, "num_entries": None, "uuid": None}]
    )
    return function(normed, step_size=step_size, recalculate_steps=True)[0].steps.to_list()


def public_steps(files):
    try:
        fileset = DataGroupSpec({"data": {"files": files}})
        out, _ = preprocess(fileset, step_size=2, scheduler="sync")
    except Exception as error:
        return type(error).__name__
    return next(iter(out["data"].files.values())).steps


def covers(steps, num_entries):
    """Every step is non-empty, and together they run from 0 to num_entries without a gap."""
    edges = [0] + [stop for _, stop in steps]
    return edges[-1] == num_entries and all(
        start == edge and stop > start for (start, stop), edge in zip(steps, edges)
    )


with tempfile.TemporaryDirectory() as folder:

    def write(num_entries):
        x = np.arange(num_entries, dtype=np.int64)
        root = os.path.join(folder, f"{num_entries}.root")
        with uproot.recreate(root) as f:
            f.mktree("Events", {"x": x.dtype}).extend({"x": x})
        parquet = os.path.join(folder, f"{num_entries}.parquet")
        ak.to_parquet(ak.Array({"x": x}), parquet)
        return root, parquet

    want = [[0, 3], [3, 6], [6, 9], [9, 12], [12, 13]]
    root, parquet = write(13)
    check("get_steps, 13 entries, step 2", steps_of(get_steps, root, "Events", 2), want)
    check(
        "get_parquet_form_uuid_steps, 13 entries, step 2",
        steps_of(get_parquet_form_uuid_steps, parquet, None, 2),
        want,
    )
    check("preprocess, root file", public_steps({root: "Events"}), want)
    check("preprocess, parquet file", public_steps({parquet: None}), want)

    tried = bad_root = bad_parquet = 0
    for num_entries in range(1, 41):
        root, parquet = write(num_entries)
        for step_size in range(1, num_entries + 2):
            tried += 1
            bad_root += not covers(steps_of(get_steps, root, "Events", step_size), num_entries)
            bad_parquet += not covers(
                steps_of(get_parquet_form_uuid_steps, parquet, None, step_size), num_entries
            )
    check(f"bad step lists in {tried} size pairs, root", bad_root, 0)
    check(f"bad step lists in {tried} size pairs, parquet", bad_parquet, 0)

sys.exit(1 if wrong else 0)
