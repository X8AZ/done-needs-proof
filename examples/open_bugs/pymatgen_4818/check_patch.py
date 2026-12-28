"""Fetch pymatgen at the commit the patch was made on, run reproduce.py and review_inputs.py, apply patch.diff, run again.

Needs git, access to github.com and an environment with pymatgen-core. The command is in NOTE.md and claims.json.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "349ab92fdd819c52a5f55a5226ab8dd958fe07af"

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True)

    # only src/ and tests/ are checked out; the project's test files (240 MB) are left on the server
    git("init", "-q")
    git("remote", "add", "origin", "https://github.com/materialsproject/pymatgen")
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", COMMIT)
    git("sparse-checkout", "set", "src", "tests")
    git("checkout", "-q", "FETCH_HEAD")

    codes, checksums = [], []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        for script in ("reproduce.py", "review_inputs.py"):
            command = [sys.executable, "-B", str(HERE / script)]
            run = subprocess.run(command, cwd=tmp, capture_output=True, text=True)
            if f"module from {os.path.realpath(tmp)}" not in run.stdout:
                sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
            codes.append(run.returncode)
            lines = run.stdout.splitlines()[:-1]
            checksums += [line for line in lines if line.startswith("checksum")]
            print(f"{label} the patch, {script}: exit {run.returncode}")
            print("\n".join("  " + line for line in lines if not line.startswith("checksum")))

unchanged = len(checksums) == 4 and checksums[:2] == checksums[2:]
print("formulas and binaries without a tie: corrections", "unchanged" if unchanged else "CHANGED")
sys.exit(0 if codes == [1, 1, 0, 0] and unchanged else 1)
