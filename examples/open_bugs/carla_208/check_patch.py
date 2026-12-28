"""Run reproduce.py, or the script named as argument, on CARLA at the recorded commit, without and with patch.diff.

Needs git and the light packages named in NOTE.md; TensorFlow and PyTorch are not needed.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "24db00aa8616eb2faedea0d6edf6e307cee9d192"
SCRIPT = HERE / (sys.argv[1] if len(sys.argv) > 1 else "reproduce.py")

with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "MPLBACKEND": "agg"}

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, env=env, check=True)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/carla-recourse/CARLA", COMMIT)
    git("-c", "advice.detachedHead=false", "checkout", "-q", "FETCH_HEAD")

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        run = subprocess.run([sys.executable, str(SCRIPT), tmp], env=env, capture_output=True, text=True)
        if run.stderr:
            sys.exit(run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
