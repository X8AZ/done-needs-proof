"""Why the patch leaves get_equiv_class alone: anjana, by the same authors, uses the index labels it returns.

Runs anjana's k_anonymity (k=3) on one table in three row orders, first with pycanon as it is, then with a copy that
has shorter_fix.diff applied, which makes get_equiv_class return positions.
"""

import contextlib
import importlib.util
import io
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def run():
    import numpy as np
    import pandas as pd
    import pycanon
    from anjana.anonymity import k_anonymity

    rng = np.random.default_rng(0)
    table = pd.DataFrame({"age": rng.integers(20, 24, 60), "zip": rng.integers(0, 4, 60)})
    hierarchies = {
        "age": {0: [20, 21, 22, 23], 1: ["*"] * 4},
        "zip": {0: [0, 1, 2, 3], 1: ["*"] * 4},
    }
    shuffled = table.sample(frac=1, random_state=1)
    for order, df in (("default", table), ("shuffled", shuffled), ("filtered", shuffled[shuffled.age > 20])):
        with contextlib.redirect_stdout(io.StringIO()):
            out = k_anonymity(df.copy(), [], ["age", "zip"], 3, 50, hierarchies)
        lost = [c for c in ("age", "zip") if (out[c] == "*").all()]
        print(f"{order}: {len(out)} of {len(df)} rows kept, columns blanked: {', '.join(lost) or 'none'}")
    print(f"pycanon from {Path(pycanon.__file__).parent.parent}")


def main():
    installed = Path(importlib.util.find_spec("pycanon").origin).parent
    diff = Path(__file__).resolve().with_name("shorter_fix.diff")
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(installed, Path(tmp, "pycanon"))
        env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}
        for label in ("labels (as now)", "positions"):
            if label == "positions":
                subprocess.run(["git", "apply", str(diff)], cwd=tmp, env=env, check=True)
            out = subprocess.run([sys.executable, __file__, "run"], env=env, capture_output=True, text=True)
            if f"pycanon from {tmp}" not in out.stdout:
                sys.exit("the copy was not the one tested\n" + out.stdout + out.stderr)
            print("\n".join(f"{label}, {line}" for line in out.stdout.splitlines()[:-1]))


if __name__ == "__main__":
    run() if sys.argv[1:] == ["run"] else main()
