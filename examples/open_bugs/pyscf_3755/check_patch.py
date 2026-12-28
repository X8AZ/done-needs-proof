"""Run reproduce.py and project_test_case.py twice: on the installed PySCF, then on a copy with patch.diff applied.

Needs git and PySCF 2.15.1 from PyPI. The patch was made on the default branch; the lines it changes are the same in
2.15.1, so nothing has to be compiled. The command is in NOTE.md and claims.json.
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("pyscf").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "pyscf"), ignore=shutil.ignore_patterns("__pycache__"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent), "OMP_NUM_THREADS": "1"}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            # the released package has no test folders
            subprocess.run(["git", "apply", "--exclude=*/test/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        for script in ("reproduce.py", "project_test_case.py"):
            run = subprocess.run([sys.executable, str(HERE / script)], env=env, capture_output=True, text=True)
            if script == "reproduce.py":
                if f"pyscf from {tmp}" not in run.stdout:
                    sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
                codes.append(run.returncode)
                print(f"{label} the patch: exit {run.returncode}")
            elif run.returncode:
                sys.exit(run.stdout + run.stderr)
            print("\n".join(f"  {label}: {line}" for line in run.stdout.splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
