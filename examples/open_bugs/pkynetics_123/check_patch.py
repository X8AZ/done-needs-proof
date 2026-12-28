"""Run reproduce.py twice: on pkynetics at the recorded commit, then with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py.

Needs git, network and the packages in the command in NOTE.md; nothing is installed from the project.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"
URL = "https://github.com/PPeitsch/pkynetics"
COMMIT = "235eb2c1479ca2bc732fa0a3cb1c0f92b135b923"

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", URL, COMMIT)
    git("checkout", "-q", "FETCH_HEAD")
    env = {**os.environ, "PYTHONPATH": str(Path(tmp, "src")), "PYTHONDONTWRITEBYTECODE": "1"}
    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"pkynetics from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == ([1, 0] if SCRIPT == "reproduce.py" else [0, 0]) else 1)
