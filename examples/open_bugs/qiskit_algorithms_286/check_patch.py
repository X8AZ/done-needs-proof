"""Run reproduce.py twice: on qiskit-algorithms as installed, then on a copy with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py.

Needs git and an environment with qiskit-algorithms at the commit the patch was made on (nothing is compiled).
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
installed = Path(importlib.util.find_spec("qiskit_algorithms").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "qiskit_algorithms"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes, found = [], []
    for label in ("before", "after"):
        if label == "after":
            apply = ["git", "apply", "--include=qiskit_algorithms/*", str(HERE / "patch.diff")]
            subprocess.run(apply, cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"qiskit_algorithms from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        found.append([line for line in run.stdout.splitlines() if line.startswith(("best value", "digest"))])
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

same = bool(found[0]) and found[0] == found[1]
print("what UMDA finds is identical before and after:", same)
sys.exit(0 if codes == [1, 0] and same else 1)
