"""Run reproduce.py twice: on the installed mne-bids as it is, then on a copy with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py; anything after it is passed on.
Needs git and an environment with mne-bids 0.21.0. The command is in NOTE.md and claims.json.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT, *ARGS = sys.argv[1:] or ["reproduce.py"]
installed = Path(importlib.util.find_spec("mne_bids").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "mne_bids"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            # the released package has no test folder
            subprocess.run(
                ["git", "apply", "--include=mne_bids/write.py", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True
            )
        run = subprocess.run([sys.executable, str(HERE / SCRIPT), *ARGS], env=env, capture_output=True, text=True)
        if f"mne_bids from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
