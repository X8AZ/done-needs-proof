"""Fetch mbi at the commit the patch was made on, run reproduce.py on it, apply patch.diff, run it again.

Needs git, access to github.com and an environment with mbi's dependencies. The command is in NOTE.md and claims.json.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ENV = {**os.environ, "PYTHONHASHSEED": "0"}  # aim.py orders its cliques through a set
HERE = Path(__file__).resolve().parent
COMMIT = "ca1f2869a563217f891fea65a2c5261697cebbcb"

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/ryan112358/mbi", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    codes, sums = [], []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        command = [sys.executable, str(HERE / "reproduce.py")]
        run = subprocess.run(command, cwd=tmp, env=ENV, capture_output=True, text=True)
        if f"aim from {os.path.realpath(tmp)}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        lines = run.stdout.splitlines()[:-1]
        sums.append([line for line in lines if line.startswith("checksum")])
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in lines if not line.startswith("checksum")))

for line in sums[0]:
    if line in sums[1]:
        print("synthetic data the same before and after: " + line.split(" ", 2)[2])

sys.exit(0 if codes == [1, 0] else 1)
