"""Run reproduce.py twice: on the released bento-tools 2.1.4.post2 as it is, then on a copy with patch.diff applied.

Needs git and an environment with bento-tools 2.1.4.post2; NOTE.md has the command.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("bento").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    # models/ is 100 MB and not needed here
    shutil.copytree(installed, Path(tmp, "bento"), ignore=shutil.ignore_patterns("models", "*.zarr", "__pycache__"))
    env = {
        **os.environ,
        "PYTHONPATH": tmp,
        "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent),
        "NUMBA_DISABLE_JIT": "1",  # only makes the import faster: span does not use numba
    }

    codes = []
    for label in ("before", "after"):
        if label == "after":
            only_code = ["--include=bento/tools/_shape_features.py", str(HERE / "patch.diff")]
            subprocess.run(["git", "apply", *only_code], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / "reproduce.py")], env=env, capture_output=True, text=True)
        if f"bento from {tmp}" not in run.stderr:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
