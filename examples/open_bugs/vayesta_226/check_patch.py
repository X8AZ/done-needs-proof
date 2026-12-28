"""Run reproduce.py, or the script named as argument, on Vayesta at the recorded commit, without and with patch.diff.

Needs git and the packages named in NOTE.md. Vayesta runs from its source; its own C library is not built,
because this script does not use it.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "75bcb19b350eba908e3945f965927ee0e4fca4da"
SCRIPT = HERE / (sys.argv[1] if len(sys.argv) > 1 else "reproduce.py")

with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "PYTHONPATH": tmp, "OMP_NUM_THREADS": "1", "PYTHONWARNINGS": "ignore"}

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, env=env, check=True)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/BoothGroup/Vayesta", COMMIT)
    git("-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD")

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        run = subprocess.run([sys.executable, str(SCRIPT)], cwd=tmp, env=env, capture_output=True, text=True)
        if f"vayesta from {tmp}" not in run.stdout:
            sys.exit("the checkout was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        lines = run.stdout.split("vayesta from")[1].splitlines()[1:]
        print("\n".join(f"  {label}: {line}" for line in lines))

sys.exit(0 if codes == [1, 0] else 1)
