"""Fetch apollon at the commit the patch was made on, run reproduce.py on it, apply the patch, run it again.

--master  use the release branch and patch_master.diff instead of 0.2.0-dev and patch.diff
--more    run other_inputs.py instead of reproduce.py; --review runs review_inputs.py
Needs git, github.com, numpy and scipy (and matplotlib for --master). Only apollon.signal.filter is imported, from the
fetched source, so the C extensions are not built. For that, the fetched copy of signal/__init__.py is emptied: on
0.2.0-dev it imports them.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
if "--master" in sys.argv:
    COMMIT, PATCH = "759fa5c0c9321849025f0eae725c11993a450af4", "patch_master.diff"
else:
    COMMIT, PATCH = "62fbe6ba938fb188fdb90453f6ce7df1fc61e573", "patch.diff"
script = "other_inputs.py" if "--more" in sys.argv else "review_inputs.py" if "--review" in sys.argv else "reproduce.py"

with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "PYTHONPATH": f"{tmp}/src", "PYTHONDONTWRITEBYTECODE": "1"}

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True, env=env)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/ifsm/apollon", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")
    Path(tmp, "src", "apollon", "signal", "__init__.py").write_text("")

    # apollon asks for its installed version on import; it is not installed here, so give it a metadata file.
    info = Path(tmp, "src", "apollon-0.dist-info")
    info.mkdir()
    (info / "METADATA").write_text("Metadata-Version: 2.1\nName: apollon\nVersion: 0\n")

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / PATCH))
        run = subprocess.run([sys.executable, str(HERE / script)], capture_output=True, text=True, env=env)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))
        if run.returncode not in (0, 1) or "Traceback" in run.stderr:
            sys.exit(run.stderr)

sys.exit(0 if codes == [1, 0] else 1)
