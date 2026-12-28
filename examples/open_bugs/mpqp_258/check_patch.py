"""Run reproduce.py and project_test_case.py twice: on the released mpqp 0.6.1 as it is, then on a copy with patch.diff applied.

Needs git and an environment with mpqp 0.6.1:
    uv run --no-project --python 3.13 --with mpqp==0.6.1 python check_patch.py
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("mpqp").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "mpqp"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / "reproduce.py")], env=env, capture_output=True, text=True)
        if f"mpqp from {tmp}" not in run.stderr:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        case = subprocess.run([sys.executable, str(HERE / "project_test_case.py")], env=env, capture_output=True, text=True)
        print("\n".join("  " + line for line in (run.stdout + case.stdout + case.stderr).splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
