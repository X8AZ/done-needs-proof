"""Run reproduce.py and edge_cells.py twice: on the released yt 4.4.4 as it is, then on a copy with patch.diff applied.

Scripts named as arguments are run instead, e.g. review_inputs.py.

yt/data_objects/profiles.py is the same file in 4.4.4 and in the commit the patch was made on, so the released wheel
can be used. Needs git and an environment with yt 4.4.4. The unyt version matters, see NOTE.md:
    uv run --no-project --python 3.13 --with yt==4.4.4 --with unyt==3.1.0 python check_patch.py
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = sys.argv[1:] or ["reproduce.py", "edge_cells.py"]
installed = Path(importlib.util.find_spec("yt").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "yt"))
    if (libs := installed.with_name("yt.libs")).is_dir():  # shared libraries the Linux wheel looks for next to itself
        shutil.copytree(libs, Path(tmp, "yt.libs"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            cmd = ["git", "apply", "--include=yt/data_objects/profiles.py", str(HERE / "patch.diff")]
            subprocess.run(cmd, cwd=tmp, env=env, check=True)
        for script in SCRIPTS:
            run = subprocess.run([sys.executable, str(HERE / script)], env=env, capture_output=True, text=True)
            if f"yt from {tmp}" not in run.stdout:
                sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
            codes.append(run.returncode)
            print(f"{label} the patch, {script}: exit {run.returncode}")
            print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1] * len(SCRIPTS) + [0] * len(SCRIPTS) else 1)
