"""Does the patch leave fits that set no TolFun alone, and what does an explicit TolFun now cost?

Fits the report's data with FO and FOCE and the four error models, before and after patch.diff, and compares beta, Psi, B
and the log-likelihood byte for byte. Then shows, after the patch, how far below the default fit each TolFun stops.
Same requirements as check_patch.py.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

TOLS = (1e-8, 1e-6, 1e-4)


def worker():
    import numpy as np
    import pynlme

    warnings.simplefilter("ignore")
    t0 = np.linspace(0.5, 4, 8)
    group = np.repeat(np.arange(1, 9), len(t0))
    t = np.tile(t0, 8)
    y = (1 + np.repeat(np.linspace(-0.35, 0.35, 8), len(t0))) * np.exp(-0.4 * t) + 0.06 * np.sin(t * group)
    out = {"from": str(Path(pynlme.__file__).parent.parent)}
    for approx in ("FO", "FOCE"):
        for error in ("constant", "proportional", "combined", "exponential"):

            def fit(**extra):
                return pynlme.nlmefit(
                    t[:, None], y, group, None, lambda p, x: p[0] * np.exp(-p[1] * x[:, 0]), np.log([1.0, 0.4]),
                    ParamTransform=[1, 1], REParamsSelect=[1], ApproximationType=approx, ErrorModel=error, **extra,
                )

            beta, psi, stats, b = fit()
            out[f"{approx} {error}"] = {
                "default": [beta.tobytes().hex(), psi.tobytes().hex(), b.tobytes().hex(), float(stats.logl).hex()],
                "loss": [float(stats.logl - fit(Options={"TolFun": tol})[2].logl) for tol in TOLS],
            }
    print(json.dumps(out))


def main():
    here = Path(__file__).resolve()
    installed = Path(importlib.util.find_spec("pynlme").origin).parent
    runs = []
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp).resolve() / "src"
        shutil.copytree(installed, src / "pynlme")
        env = {**os.environ, "PYTHONPATH": str(src), "GIT_CEILING_DIRECTORIES": str(src.parent.parent)}
        for patched in (False, True):
            if patched:
                subprocess.run(["git", "apply", "--include=src/*", str(here.parent / "patch.diff")], cwd=tmp, env=env, check=True)
            run = subprocess.run([sys.executable, str(here), "worker"], env=env, capture_output=True, text=True, check=True)
            runs.append(json.loads(run.stdout))
            assert runs[-1].pop("from") == str(src), "the copy was not the one tested"
    before, after = runs
    same = sum(before[k]["default"] == after[k]["default"] for k in before)
    ignored = sum(before[k]["loss"] == [0.0] * len(TOLS) for k in before)
    print(f"default fits identical before and after: {same} of {len(before)}")
    print(f"before: fits where every TolFun was ignored: {ignored} of {len(before)}")
    print("after: log-likelihood lost against the default at TolFun =", *TOLS)
    for k, v in after.items():
        print(f"  {k:18}", *(f"{x:10.2e}" for x in v["loss"]))
    sys.exit(same != len(before))


worker() if sys.argv[1:] == ["worker"] else main()
