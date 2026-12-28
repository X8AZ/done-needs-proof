"""Run reproduce.py twice: on the installed pycanon as it is, then on a copy with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py.

Needs git and an environment with pycanon 1.3.7, whose code is the same as the commit the patch was made on. The
command is in NOTE.md and claims.json.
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
installed = Path(importlib.util.find_spec("pycanon").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "pycanon"))
    env = {
        **os.environ,
        "PYTHONWARNINGS": "ignore",
        "PYTHONPATH": tmp,
        "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent),
    }

    codes = []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(
                ["git", "apply", "--include=pycanon/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True
            )
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"pycanon from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
