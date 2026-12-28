"""Run reproduce.py twice: on harpy as installed, then on a copy with patch.diff applied.

Another script can be named on the command line, for example review_inputs.py.

Needs git and an environment with harpy at the commit the patch was made on (pure Python, nothing is compiled). The
command is in NOTE.md and claims.json.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
script = HERE / (sys.argv[1] if len(sys.argv) > 1 else "reproduce.py")
installed = Path(importlib.util.find_spec("harpy").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    tmp = os.path.realpath(tmp)
    shutil.copytree(installed, Path(tmp, "harpy"), ignore=shutil.ignore_patterns("__pycache__", "_tests"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            only_code = ["--include=harpy/table/*", str(HERE / "patch.diff")]
            subprocess.run(["git", "apply", "-p2", *only_code], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True)
        if f"harpy from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines() if not line.startswith("harpy from")))

sys.exit(0 if codes == [1, 0] else 1)
