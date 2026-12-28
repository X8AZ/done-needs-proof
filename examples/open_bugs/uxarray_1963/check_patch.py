"""Run reproduce.py twice: on uxarray as installed, then on a copy with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py.

Needs git and an environment with uxarray at the commit the patch was made on (pure Python, nothing is compiled ahead
of time). The command is in NOTE.md and claims.json. Each run gets an empty numba cache: numba does not notice when a
function that a cached one calls has changed in another file.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"
installed = Path(importlib.util.find_spec("uxarray").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "uxarray"), ignore=shutil.ignore_patterns("__pycache__"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "--include=uxarray/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        env["NUMBA_CACHE_DIR"] = str(Path(tmp, f"numba_{label}"))
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"uxarray from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
