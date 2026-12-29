"""Fetch scBONITA at the commit the patch was made on, build simulator.so, run a script on it, apply patch.diff, repeat.

    python check_patch.py [reproduce.py | other_inputs.py | review_inputs.py | review_end_to_end.py]

Needs git, make, gcc, access to github.com and an environment with scBONITA's dependencies (command in NOTE.md).
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "979bbf087681d76de833c3406bafd2e03c1d81b2"
script = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"

with tempfile.TemporaryDirectory() as tmp:
    tmp = os.path.realpath(tmp)
    source = os.path.join(tmp, "src", "scBONITA")

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True)

    git("init", "-q")
    git("remote", "add", "origin", "https://github.com/Thakar-Lab/scBONITA")
    git("sparse-checkout", "set", "src", "tests")  # the rest is 500 MB of data
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        subprocess.run(["make", "-s", "-B"], cwd=source, check=True)
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1", "MPLBACKEND": "Agg"}
        # -O: deap 1.4.3 has an assert that stops the project's genetic algorithm, which only review_end_to_end.py runs
        flags = ["-O"] if script == "review_end_to_end.py" else []
        command = [sys.executable, *flags, "-W", "ignore", str(HERE / script)]
        run = subprocess.run(command, cwd=source, env=env, capture_output=True, text=True)
        if f"simulator from {source}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == ([1, 0] if script == "reproduce.py" else [0, 0]) else 1)
