"""Fetch time-stream at the commit the patch was made on, run reproduce.py on it, apply the patch, run it again.

--more runs other_inputs.py instead. Needs git, github.com and time-stream's dependencies; nothing is installed.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "f745d4bf54f5f866598483a297a09deb9e679470"
script = "other_inputs.py" if "--more" in sys.argv else "reproduce.py"

with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "PYTHONPATH": f"{tmp}/src", "PYTHONDONTWRITEBYTECODE": "1"}

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True, env=env)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/NERC-CEH/time-stream", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        run = subprocess.run([sys.executable, str(HERE / script)], capture_output=True, text=True, env=env)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))
        if run.returncode not in (0, 1) or "Traceback" in run.stderr:
            sys.exit(run.stderr)

sys.exit(0 if codes == [1, 0] else 1)
