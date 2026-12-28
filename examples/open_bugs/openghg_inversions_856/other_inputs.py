"""Compare the old and the patched comparison of coordinate values on every pair of 45 kinds of values.

Run it in the same environment as check_patch.py, which has openghg_inversions at the commit the patch was made on.
"""

import copy
import datetime as d
import importlib.util
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

import cftime
import numpy as np
import pandas as pd

from openghg_inversions.models import coords as old_module

warnings.simplefilter("ignore")
with tempfile.TemporaryDirectory() as tmp:
    target = Path(tmp, "openghg_inversions", "models", "coords.py")
    target.parent.mkdir(parents=True)
    shutil.copy(old_module.__file__, target)
    patch = Path(__file__).resolve().with_name("patch.diff")
    subprocess.run(["git", "apply", "--include=openghg_inversions/*", str(patch)], cwd=tmp, check=True)
    spec = importlib.util.spec_from_file_location("patched_coords", target)
    new_module = importlib.util.module_from_spec(spec)
    sys.modules["patched_coords"] = new_module
    spec.loader.exec_module(new_module)


def objects(*items):
    array = np.empty(len(items), dtype=object)
    array[:] = items
    return array


nan, utc, plus_one = np.nan, d.timezone.utc, d.timezone(d.timedelta(hours=1))
values = {
    "float": np.array([0.9, 0.1]),
    "float nan": np.array([0.9, nan]),
    "nan float": np.array([nan, 0.9]),
    "nan nan": np.array([nan, nan]),
    "float32 nan": np.array([0.5, nan], "f4"),
    "float64 nan": np.array([0.5, nan]),
    "complex nan": np.array([1 + 1j, complex(nan, 0)]),
    "int": np.array([0, 1]),
    "float 0 1": np.array([0.0, 1.0]),
    "bool": np.array([False, True]),
    "three ints": np.array([0, 1, 2]),
    "list": [0, 1],
    "list nan": [0.9, nan],
    "empty": np.array([]),
    "2d": np.array([[0.0, 1.0], [2.0, 3.0]]),
    "2d nan": np.array([[0.0, nan], [2.0, 3.0]]),
    "2d nan elsewhere": np.array([[nan, 0.0], [2.0, 3.0]]),
    "single": np.array(1.0),
    "single nan": np.array(nan),
    "single None": np.array(None, dtype=object),
    "single text": np.array("co2"),
    "text": np.array(["a", "b"]),
    "text as objects": np.array(["a", "b"], dtype=object),
    "text variable width": np.array(["a", "b"], np.dtypes.StringDType()),
    "text a c": np.array(["a", "c"]),
    "text 'nan'": np.array(["a", "nan"]),
    "text None": objects("a", None),
    "text nan": objects("a", nan),
    "text pd.NA": objects("a", pd.NA),
    "bytes": np.array([b"a", b"b"]),
    "text and number": objects("a", 1.5),
    "date ns": np.array(["2020-01-01", "2020-01-02"], "M8[ns]"),
    "date s": np.array(["2020-01-01", "2020-01-02"], "M8[s]"),
    "date NaT": np.array(["2020-01-01", "NaT"], "M8[ns]"),
    "datetime objects": objects(d.datetime(2020, 1, 1), d.datetime(2020, 1, 2)),
    "datetime year 1": objects(d.datetime(1, 1, 1), d.datetime(9999, 1, 1)),
    "datetime two zones": objects(d.datetime(2020, 1, 1, tzinfo=utc), d.datetime(2020, 1, 2, tzinfo=plus_one)),
    "Timestamp NaT": objects(pd.Timestamp("2020"), pd.NaT),
    "cftime": objects(cftime.Datetime360Day(2020, 2, 30), cftime.Datetime360Day(2020, 2, 29)),
    "duration": np.array([0, 1], "m8[ns]"),
    "duration NaT": np.array([0, "NaT"], "m8[ns]"),
    "tuples": objects(("a", 1), ("b", 2)),
    "intervals": objects(pd.Interval(0, 1), pd.Interval(1, 2)),
    "arrays": objects(np.array([1, 2]), np.array([3, 4, 5])),
    "pandas index nan": pd.Index([0.9, nan]),
}

same, lost, gained = 0, [], []
for i, (left_name, left) in enumerate(values.items()):
    for right_name, right in list(values.items())[i:]:
        right = copy.deepcopy(right)
        old, new = bool(old_module._coords_equal(left, right)), bool(new_module._coords_equal(left, right))
        if new_module._coords_equal(right, left) != new:
            sys.exit(f"{left_name} / {right_name}: the order matters")
        if old == new:
            same += 1
        else:
            (gained if new else lost).append(f"{left_name} / {right_name}")

pairs = len(values) * (len(values) + 1) // 2
print(f"kinds of values: {len(values)}, pairs: {pairs}, same answer: {same}")
print(f"equal before, not now: {len(lost)}", *lost, sep="\n  ")
print(f"equal now, not before: {len(gained)}", *gained, sep="\n  ")
