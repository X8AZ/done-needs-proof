"""Run reproduce.py twice: on a copy of the installed redblackgraph, then on that copy with patch.diff applied.

--review runs review_inputs.py instead.

Needs git and redblackgraph 0.7.0 from PyPI. The patched file is the same there as at the commit the patch was made on,
and only Python changes, so nothing is compiled. The command is in NOTE.md and claims.json.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("redblackgraph").origin).parent

script = "review_inputs.py" if "--review" in sys.argv else "reproduce.py"
codes = []
with tempfile.TemporaryDirectory() as tmp:
    src = Path(tmp).resolve() / "src"
    shutil.copytree(installed, src / "redblackgraph")
    env = {**os.environ, "PYTHONPATH": str(src), "GIT_CEILING_DIRECTORIES": str(src.parent)}
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "--whitespace=nowarn", "--include=redblackgraph/*", str(HERE / "patch.diff")],
                           cwd=src, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / script)], env=env, capture_output=True, text=True)
        if f"redblackgraph from {src}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[1:]) + run.stderr)

sys.exit(0 if codes == [1, 0] else 1)
