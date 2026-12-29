"""Fetch fdsvismap at the commit the patch was made on, run reproduce.py on it, apply patch.diff, run it again.

--more runs other_inputs.py instead (one to three minutes).
--fds runs review_inputs.py instead, on the FDS run stored in the project's second commit (about 40 MB to fetch).
Needs git, github.com and fdsvismap's dependencies. The package itself is used from the fetched source.
"""

import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "aabacebe890de411deea74299a7576b57b342115"
FDS_COMMIT = "d77370c6d8457c4e8cbf00f6d6b0a2a5703efe92"
FDS_DIR = "examples/room_fire/fds_data"
script = "reproduce.py"
if "--more" in sys.argv:
    script = "other_inputs.py"
if "--fds" in sys.argv:
    script = "review_inputs.py"

with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "GIT_LFS_SKIP_SMUDGE": "1", "PYTHONPATH": tmp, "PYTHONDONTWRITEBYTECODE": "1"}

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True, env=env)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/FireDynamics/fdsvismap", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    if script == "review_inputs.py":
        # In a folder of its own, without the pickle cache of fdsreader, which is not to be loaded from a download
        git("fetch", "-q", "--depth", "1", "https://github.com/FireDynamics/fdsvismap", FDS_COMMIT)
        git("archive", "-o", ".git/fds.tar", FDS_COMMIT, FDS_DIR)
        with tarfile.open(Path(tmp, ".git/fds.tar")) as tar:
            members = [m for m in tar.getmembers() if not m.name.endswith(".pickle")]
            tar.extractall(Path(tmp, ".git/fds"), members=members, filter="data")
        env["FDS_DATA"] = str(Path(tmp, ".git/fds", FDS_DIR))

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
