"""Run reproduce.py, or the script named as argument, on pygridsynth as installed and on a copy with patch.diff applied.

Needs git and an environment with pygridsynth at the commit the patch was made on (pure Python, nothing is compiled).
The command is in NOTE.md and claims.json.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
script = HERE / (sys.argv[1] if len(sys.argv) > 1 else "reproduce.py")
installed = Path(importlib.util.find_spec("pygridsynth").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "pygridsynth"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "--include=pygridsynth/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True)
        if f"pygridsynth from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
