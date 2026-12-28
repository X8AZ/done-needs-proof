"""Run reproduce.py twice: on geophysix as installed, then on a copy with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py.

Needs git and an environment with geophysix at the commit the patch was made on (pure Python, nothing is compiled).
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
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"
installed = Path(importlib.util.find_spec("geophysix").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp).resolve() / "src"
    shutil.copytree(installed, src / "geophysix")
    env = {**os.environ, "PYTHONPATH": str(src), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            apply = ["git", "apply", "--include=src/geophysix/_src/earth/distance.py", str(HERE / "patch.diff")]
            subprocess.run(apply, cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"geophysix from {src}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
