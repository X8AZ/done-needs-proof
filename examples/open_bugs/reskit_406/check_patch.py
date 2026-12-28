"""Run reproduce.py twice: on RESKit at the recorded commit, then with patch.diff applied.

Needs git, network and an environment with RESKit's dependencies. The command that makes one is in NOTE.md.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"
URL = "https://github.com/FZJ-IEK3-VSA/RESKit"
COMMIT = "07ff7251c9373dc71b1b2c1d1509a14ce09339f4"

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    git("init", "-q")
    git("remote", "add", "origin", URL)
    # only the code: the repository's rasters and test data are about 270 MB
    git("sparse-checkout", "set", "--no-cone", "/reskit/", "!/reskit/data/test_cache/", "!*.tif", "!*.tiff")
    git("fetch", "-q", "--depth", "1", "--filter=blob:none", "origin", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")
    env = {**os.environ, "PYTHONPATH": tmp, "PYTHONDONTWRITEBYTECODE": "1", "PYTHONWARNINGS": "ignore"}
    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", "--include=reskit/*", str(HERE / "patch.diff"))
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"reskit from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        lines = [x for x in run.stdout.splitlines() if x.startswith(("ok ", "FAIL ")) or x.endswith("wrong")]
        print("\n".join("  " + line for line in lines))

sys.exit(0 if codes == [1, 0] else 1)
