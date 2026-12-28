"""Run reproduce.py twice: on the released mdtraj 1.11.2 as it is, then on a copy with patch.diff applied.

mdtraj/core/topology.py is the same file in 1.11.2 and in the commit the patch was made on, so nothing is compiled.
Needs git and an environment with mdtraj 1.11.2:
    uv run --no-project --python 3.13 --with mdtraj==1.11.2 python check_patch.py
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("mdtraj").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    for folder in (installed, installed.with_name("mdtraj.libs")):
        if folder.is_dir():
            shutil.copytree(folder, Path(tmp, folder.name))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "--include=mdtraj/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / "reproduce.py")], env=env, capture_output=True, text=True)
        if f"mdtraj from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
