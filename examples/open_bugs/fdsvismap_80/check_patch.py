"""Fetch fdsvismap at the commit the patch was made on, run reproduce.py on it, apply patch.diff, run it again.

--more runs other_inputs.py instead (about a minute).
Needs git, github.com and fdsvismap's dependencies. The package itself is used from the fetched source.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "aabacebe890de411deea74299a7576b57b342115"
script = "other_inputs.py" if "--more" in sys.argv else "reproduce.py"

with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1", "PYTHONPATH": tmp, "PYTHONDONTWRITEBYTECODE": "1"}

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True, env=env)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/FireDynamics/fdsvismap", COMMIT)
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
