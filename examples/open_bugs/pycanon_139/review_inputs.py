"""The reviewer's inputs, none of them in the report, on three copies of pycanon 1.3.7: as released, with patch.diff,
and with the report's own suggestion (.loc in place of .iloc at the 14 places that select rows).

Every reference is computed from plain lists, row by row, with the formulas the code uses now. Whether those formulas
are the right ones is the subject of the project's issues #140, #141 and #142, not of this check.

Exit 0 if every answer is right with patch.diff and some are wrong in the other two copies.
"""

import importlib.util
import math
import os
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path


def reference(df, qi, sa, numeric):
    groups = {}
    for i in range(len(df)):
        key = tuple(str(df[c].iloc[i]) for c in qi)  # a missing value is a value of its own, as in the code
        groups.setdefault(key, []).append(df[sa].iloc[i])
    column = list(df[sa])
    values, n = sorted(set(column)), len(column)
    p = {v: column.count(v) / n for v in values}
    counts = [Counter(g) for g in groups.values()]
    shares = [{v: c[v] / sum(c.values()) for v in values} for c in counts]
    l_div = min(map(len, counts))
    c_div = math.nan
    if l_div > 1:
        tails = [sorted(c.values()) for c in counts]
        c_div = max(math.floor(t[0] / sum(t[l_div - 1 :]) + 1) for t in tails)
    beta = max((q[v] - p[v]) / p[v] for q in shares for v in values)
    if numeric:
        t = max(sum(abs(sum(q[v] - p[v] for v in values[: i + 1])) for i in range(len(values))) for q in shares)
        t /= len(values) - 1
    else:
        t = max(sum(abs(q[v] - p[v]) for v in values) / 2 for q in shares)
    return {
        "l_diversity": l_div,
        "entropy_l_diversity": min(math.exp(-sum(x * math.log(x) for x in q.values() if x)) for q in shares),
        "recursive_c_l_diversity": (c_div, l_div),
        "alpha_k_anonymity": (max(max(q.values()) for q in shares), min(map(len, groups.values()))),
        "basic_beta_likeness": beta,
        "enhanced_beta_likeness": min(beta, max(-math.log(x) for x in p.values())),
        "delta_disclosure": max(abs(math.log(q[v] / p[v])) for q in shares for v in values if q[v]),
        "t_closeness": t,
        "classification_metric": sum(x for c in counts for x in c.values() if x != max(c.values())) / n,
    }


def right(name, got, want):
    import numpy as np

    if name == "entropy_l_diversity":  # the code cuts it to a whole number, and 3.9999999999999996 becomes 3
        return got in (int(want - 1e-9), int(want + 1e-9))
    return np.allclose(np.array(got, float), np.array(want, float), equal_nan=True)


def tables():
    import numpy as np
    import pandas as pd

    rng, n = np.random.default_rng(7), 120
    base = pd.DataFrame({"a": rng.integers(0, 3, n), "b": rng.integers(0, 2, n), "num": rng.integers(0, 5, n)})
    base["text"] = "v" + base["num"].astype(str)
    shuffled = base.sample(frac=1, random_state=3)
    category = shuffled.assign(a=pd.Categorical(shuffled["a"], categories=[0, 1, 2, 9]))
    missing = shuffled.astype({"a": float})
    missing.iloc[::11, 0] = np.nan
    yield "default", base, ["a", "b"]
    yield "1 to n", base.set_index(pd.RangeIndex(1, n + 1)), ["a", "b"]
    yield "-n to -1", base.set_index(pd.RangeIndex(-n, 0)), ["a", "b"]
    yield "reversed", base[::-1], ["a", "b"]
    yield "floats", base.set_index(np.arange(n)[::-1].astype(float)), ["a", "b"]
    yield "one label for all rows", base.set_index(np.zeros(n, int)), ["a", "b"]
    yield "unused category", category, ["a", "b"]
    yield "missing values in a", missing, ["a", "b"]
    yield "drop_duplicates", shuffled.iloc[:70].drop_duplicates(), ["a", "b"]
    yield "index also named a", shuffled.rename_axis("a"), ["a", "b"]
    yield "column named index", shuffled.rename(columns={"a": "index"}), ["index"]
    yield "string dtype", shuffled.astype({"text": "string"}), ["a", "b"]
    yield "tuples", base.set_index(pd.Index([(i, -i) for i in range(n)], tupleize_cols=False)), ["a", "b"]


def run():
    import pandas as pd
    import pycanon
    from pycanon import anonymity, metrics
    from pycanon.report.json import get_json_report

    wrong = 0
    for title, df, qi in tables():
        before, good, total = df.copy(deep=True), 0, 0
        for sa in ("num", "text"):
            for name, want in reference(df, qi, sa, sa == "num").items():
                total += 1
                try:
                    if name == "classification_metric":
                        got = metrics.classification_metric(df, df, qi, [sa])
                    else:
                        got = getattr(anonymity, name)(df, qi, [sa])
                    good += bool(right(name, got, want))
                except (IndexError, ValueError, KeyError):
                    pass
        pd.testing.assert_frame_equal(df, before)  # the caller's table is not changed
        wrong += total - good
        print(f"{title}: {good} of {total} right")
    shuffled = next(df for title, df, _ in tables() if title == "string dtype").astype({"text": object})
    reports = [get_json_report(d, ["a", "b"], ["num", "text"]) for d in (shuffled, shuffled.reset_index(drop=True))]
    wrong += reports[0] != reports[1]
    print(f"json report, shuffled: {'same as' if reports[0] == reports[1] else 'differs from'} the default index")
    print(f"pycanon from {Path(pycanon.__file__).parent.parent}")
    sys.exit(bool(wrong))


def main():
    here = Path(__file__).resolve().parent
    installed = Path(importlib.util.find_spec("pycanon").origin).parent
    codes = []
    for label in ("released", "patch.diff", ".loc"):
        with tempfile.TemporaryDirectory() as tmp:
            skip = shutil.ignore_patterns("__pycache__")
            shutil.copytree(installed, Path(tmp, "pycanon"), ignore=skip)
            env = {**os.environ, "PYTHONPATH": tmp, "PYTHONWARNINGS": "ignore"}
            env["GIT_CEILING_DIRECTORIES"] = str(Path(tmp).parent)
            if label == "patch.diff":
                command = ["git", "apply", "--include=pycanon/*", str(here / "patch.diff")]
                subprocess.run(command, cwd=tmp, env=env, check=True)
            if label == ".loc":
                places = 0
                for file in Path(tmp, "pycanon").rglob("*.py"):
                    text = file.read_text(encoding="utf-8")
                    places += text.count(".iloc[")
                    file.write_text(text.replace(".iloc[", ".loc["), encoding="utf-8")
                if places != 14:
                    sys.exit(f"{places} places, not 14")
            out = subprocess.run([sys.executable, __file__, "run"], env=env, capture_output=True, text=True)
            if f"pycanon from {tmp}" not in out.stdout:
                sys.exit("the copy was not the one tested\n" + out.stdout + out.stderr)
            codes.append(out.returncode)
            print("\n".join(f"{label} | {line}" for line in out.stdout.splitlines()[:-1]))
    sys.exit(0 if codes == [1, 0, 1] else 1)


if __name__ == "__main__":
    run() if sys.argv[1:] == ["run"] else main()
