"""Run reproduce.py, or the script named on the command line, twice: on a copy of the installed PySCF as released,
then with patch.diff applied to the copy.

Needs git and PySCF 2.15.1 from PyPI. The patch was made on the default branch; the file it changes is identical in
2.15.1 (checked below by hash), so nothing has to be compiled. The command is in NOTE.md and claims.json.
"""

import hashlib
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = HERE / (sys.argv[1] if len(sys.argv) > 1 else "reproduce.py")
AT_COMMIT = "f71862bcd5e9c43453d3632928191f5e64383d95d52a7009e882ba2a03478e70"  # sha256 of pyscf/pbc/df/fft_ao2mo.py at d01fdccd6cf0
installed = Path(importlib.util.find_spec("pyscf").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "pyscf"), ignore=shutil.ignore_patterns("__pycache__"))
    same = hashlib.sha256(Path(tmp, "pyscf/pbc/df/fft_ao2mo.py").read_bytes()).hexdigest() == AT_COMMIT
    print("the installed file is the one at commit d01fdccd6cf0:", same)
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent), "OMP_NUM_THREADS": "1"}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            # the released package has no test folders
            subprocess.run(["git", "apply", "--exclude=*/test/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True)
        if f"pyscf from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join(f"  {label}: {line}" for line in run.stdout.splitlines()[1:]))

sys.exit(0 if same and codes == [1, 0] else 1)
