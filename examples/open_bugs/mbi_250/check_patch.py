"""Fetch mbi at the commit the patch was made on, run reproduce.py on it, apply patch.diff, run it again.

With --review it runs review_inputs.py instead, and a third time with the reporter's suggestion (raise `rounds` to the
number of initial cliques) in place of the ValueError.
Needs git, access to github.com and an environment with mbi's dependencies. The command is in NOTE.md and claims.json.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

ENV = {**os.environ, "PYTHONHASHSEED": "0"}  # aim.py orders its cliques through a set
HERE = Path(__file__).resolve().parent
REVIEW = sys.argv[1:] == ["--review"]
COMMIT = "ca1f2869a563217f891fea65a2c5261697cebbcb"

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/ryan112358/mbi", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    codes, sums = [], []
    for label in ("before", "after", "raising rounds instead of")[: 3 if REVIEW else 2]:
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        elif label != "before":
            path = Path(tmp, "mechanisms", "aim.py")
            head, rest = path.read_text().split("        if 0.9 * len(initial_cliques) >= rounds:\n")
            rest = rest[rest.index("        sigma = ") :]
            path.write_text(head + "        rounds = max(rounds, len(initial_cliques))\n" + rest)
        command = [sys.executable, str(HERE / ("review_inputs.py" if REVIEW else "reproduce.py"))]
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

sys.exit(0 if codes == ([0, 0, 0] if REVIEW else [1, 0]) else 1)
