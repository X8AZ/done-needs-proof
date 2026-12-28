"""Run reproduce.py twice: on openghg_inversions as installed, then on a copy with patch.diff applied.

Needs git and an environment with openghg_inversions at the commit the patch was made on (pure Python, nothing is
compiled). The command is in NOTE.md and claims.json.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("openghg_inversions").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "openghg_inversions"))
    env = {**os.environ, "PYTHONPATH": str(Path(tmp)), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}
    codes = []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "--include=openghg_inversions/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / "reproduce.py")], env=env, capture_output=True, text=True)
        if f"openghg_inversions from {tmp}" not in run.stderr:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
