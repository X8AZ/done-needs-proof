"""Run reproduce.py (or the script named on the command line) twice: on the released pingouin 0.7.0 as it is, then on a copy with patch.diff applied.

Needs git and an environment with pingouin 0.7.0:
    uv run --isolated --no-project --python 3.13 --with pingouin==0.7.0 --with scipy==1.18.1 python check_patch.py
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
installed = Path(importlib.util.find_spec("pingouin").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "src", "pingouin"))
    env = {**os.environ, "PYTHONPATH": str(Path(tmp, "src")), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            only_code = ["--include=src/pingouin/nonparametric.py", str(HERE / "patch.diff")]
            subprocess.run(["git", "apply", *only_code], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"pingouin from {tmp}" not in run.stderr:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
