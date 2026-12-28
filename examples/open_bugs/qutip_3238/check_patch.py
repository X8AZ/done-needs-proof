"""Run reproduce.py twice: on QuTiP as installed, then on a copy with patch.diff applied.

A script named as an argument is run instead, e.g. other_inputs.py.

Needs git and the released wheel of QuTiP 5.4.0. The two files the patch changes are the same in that release as in the
commit the patch was made on, which is checked first, so nothing has to be compiled.
The command is in NOTE.md and claims.json.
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
SCRIPT = sys.argv[1] if len(sys.argv) > 1 else "reproduce.py"
AT_COMMIT = {  # sha256 of the files in src/qutip at 6c23714c89c6
    "core/environment.py": "55957b04949f6c80cd0e33c6b4c7c5c22af93acdb3f64754124014ab9b15607d",
    "solver/ulmesolve.py": "840d3ec7ba46444dcb18c418cbee11cf1b5f8f30f65433385c6ade90d733c349",
}
installed = Path(importlib.util.find_spec("qutip").origin).parent
for name, digest in AT_COMMIT.items():
    if hashlib.sha256((installed / name).read_bytes()).hexdigest() != digest:
        sys.exit(f"the installed {name} is not the one the patch was made on")
print("the installed files are the ones at commit 6c23714c89c6: True")

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "src", "qutip"))
    source = str(Path(tmp, "src").resolve())
    env = {**os.environ, "PYTHONPATH": source, "GIT_CEILING_DIRECTORIES": str(Path(tmp).resolve().parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            apply = ["git", "apply", "--include=src/qutip/*", str(HERE / "patch.diff")]
            subprocess.run(apply, cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / SCRIPT)], env=env, capture_output=True, text=True)
        if f"qutip from {source}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
