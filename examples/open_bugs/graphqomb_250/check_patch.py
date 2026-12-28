"""Fetch graphqomb at the commit the patch was made on, run reproduce.py on it, apply patch.diff, run it again.

Needs git, access to github.com and an environment with graphqomb's dependencies and stim. The command is in NOTE.md
and claims.json.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "f8b39aea412e138be6f4586a9484101faebb98d9"

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/UTokyo-FT-MBQC/graphqomb", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        env = {**os.environ, "PYTHONPATH": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
        run = subprocess.run([sys.executable, str(HERE / "reproduce.py")], env=env, capture_output=True, text=True)
        if f"graphqomb from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
