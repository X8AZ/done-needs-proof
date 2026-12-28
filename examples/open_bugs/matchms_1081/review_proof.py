"""Why patch.diff was rejected: run review_inputs.py on matchms with patch.diff, then with first_version.diff.

Exit 0 = patch.diff gets some of the inputs wrong and first_version.diff gets none wrong. Same environment as check_patch.py.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("matchms").origin).parent

codes = []
for patch in ("patch.diff", "first_version.diff"):
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp).resolve()
        shutil.copytree(installed, src / "matchms")
        env = {**os.environ, "PYTHONPATH": str(src), "GIT_CEILING_DIRECTORIES": str(src.parent)}
        subprocess.run(["git", "apply", "--include=matchms/*", str(HERE / patch)], cwd=src, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / "review_inputs.py")], env=env, capture_output=True, text=True)
    if f"matchms from {src}" not in run.stdout:
        sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
    codes.append(run.returncode)
    print(f"{patch}: exit {run.returncode}")
    print("\n".join(f"  {patch}: {line}" for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
