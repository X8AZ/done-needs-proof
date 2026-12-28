"""Run reproduce.py twice: on the released simpeg 0.26.0 as it is, then on a copy with patch.diff applied.

Needs git and an environment with simpeg 0.26.0:
    uv run --no-project --python 3.13 --with simpeg==0.26.0 python check_patch.py
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("simpeg").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "src", "simpeg"))
    env = {**os.environ, "PYTHONPATH": str(Path(tmp, "src")), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            only_code = ["--include=src/simpeg/potential_fields/magnetics/simulation.py", str(HERE / "patch.diff")]
            subprocess.run(["git", "apply", "--directory=src", *only_code], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / "reproduce.py")], env=env, capture_output=True, text=True)
        if f"simpeg from {tmp}" not in run.stderr:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
