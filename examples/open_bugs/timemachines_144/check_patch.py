"""Run reproduce.py twice: on timemachines as installed, then on a copy with patch.diff applied.

The name of another script can be given as an argument.
Needs git and an environment with timemachines at the commit the patch was made on (pure Python, nothing is compiled).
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
SCRIPT = HERE / (sys.argv[1] if len(sys.argv) > 1 else "reproduce.py")
installed = Path(importlib.util.find_spec("timemachines").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp, "src")
    shutil.copytree(installed, src / "timemachines")
    env = {**os.environ, "PYTHONPATH": str(src), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes, sums = [], []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "--include=src/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True)
        if f"timemachines from {src}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        lines = run.stdout.splitlines()[:-1]
        sums.append([line for line in lines if line.startswith("checksum")])
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in lines if not line.startswith("checksum")))

if sums[0]:
    print("p-values, skips and forecasts exactly the same before and after:")
for old, new in zip(*sums):
    if old == new:
        print("  " + old.split(" ", 2)[2])

sys.exit(0 if codes == [1, 0] else 1)
