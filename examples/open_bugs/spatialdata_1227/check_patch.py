"""Run reproduce.py twice: on spatialdata as installed, then on a copy with patch.diff applied.

Needs git and an environment with spatialdata at the commit the patch was made on (pure Python, nothing is compiled).
The command is in NOTE.md and claims.json. Give another script's name to run that one instead: review_inputs.py must also
fail before and pass after, other_inputs.py only prints and must finish on both.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
script = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"
installed = Path(importlib.util.find_spec("spatialdata").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "spatialdata"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            apply = ["git", "apply", "-p2", "--include=spatialdata/*", str(HERE / "patch.diff")]
            subprocess.run(apply, cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / script)], env=env, capture_output=True, text=True)
        if f"spatialdata from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines() if not line.startswith("spatialdata from")))

sys.exit(0 if codes == ([0, 0] if script == "other_inputs.py" else [1, 0]) else 1)
