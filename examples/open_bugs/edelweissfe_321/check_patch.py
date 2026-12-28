"""Run reproduce.py twice: on EdelweissFE at the recorded commit, then with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py.

Needs git, network and numpy. The code concerned is pure Python, so nothing is compiled. The command is in NOTE.md.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"
URL = "https://github.com/Edelweiss-Numerics/EdelweissFE"
COMMIT = "f26379eae0ee4e4a2b13ce407ffe1a7e2523d8aa"

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", URL, COMMIT)
    git("checkout", "-q", "FETCH_HEAD")
    env = {**os.environ, "PYTHONPATH": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"edelweissfe from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == ([1, 0] if SCRIPT == "reproduce.py" else [0, 0]) else 1)
