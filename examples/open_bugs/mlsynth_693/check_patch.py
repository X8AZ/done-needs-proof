"""Run reproduce.py on mlsynth at the recorded commit, then again with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py.

Needs git and mlsynth's dependencies; the command is in NOTE.md and claims.json. Only the package folder is
downloaded, without its tests, into a temporary folder. Nothing is installed or compiled from source.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"
URL = "https://github.com/jgreathouse9/mlsynth"
COMMIT = "49713e75a958ad6bbf19cc0cbe7b7067f4ad9b08"

with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp).resolve() / "src"

    def git(*args):
        subprocess.run(["git", "-C", str(src), *args], check=True, stdout=subprocess.DEVNULL)

    src.mkdir()
    git("init", "-q")
    git("remote", "add", "origin", URL)
    git("sparse-checkout", "set", "--no-cone", "/mlsynth/", "!/mlsynth/tests/")
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")
    env = {**os.environ, "PYTHONPATH": str(src), "PYTHONWARNINGS": "ignore", "MPLBACKEND": "Agg"}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", "--include=mlsynth/estimators/*", str(HERE / "patch.diff"))
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"mlsynth from {src}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
