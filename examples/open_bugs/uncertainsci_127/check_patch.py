"""Run reproduce.py twice: on UncertainSCI as it is at the recorded commit, then on a copy with patch.diff applied.

The name of another script, such as review_inputs.py, can be given as an argument.
Needs git, and an environment with that commit installed. The command is in NOTE.md and claims.json.
(The released 1.0.1.1 fails in the same way, but its docstrings differ, so the patch does not apply to it.)
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / (sys.argv[1] if len(sys.argv) > 1 else "reproduce.py")
installed = Path(importlib.util.find_spec("UncertainSCI").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "src", "UncertainSCI"))
    env = {**os.environ, "PYTHONPATH": str(Path(tmp, "src")), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            only_code = ["--include=src/UncertainSCI/utils/*", str(HERE / "patch.diff")]
            subprocess.run(["git", "apply", "--directory=src", *only_code], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True)
        if f"UncertainSCI from {tmp}" not in run.stderr:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
