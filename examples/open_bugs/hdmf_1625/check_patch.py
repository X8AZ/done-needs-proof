"""Run reproduce.py, or the script named as argument, twice: on the released hdmf 6.3.0 as it is, then on a copy with patch.diff applied.

hdmf/common/table.py is the same file in the 6.3.0 wheel and in the commit the patch was made on.
Needs git and an environment with hdmf 6.3.0:
    uv run --no-project --python 3.13 --with hdmf==6.3.0 python check_patch.py
other_inputs.py also needs PyNWB and zarr:
    uv run --no-project --python 3.13 --with hdmf==6.3.0 --with pynwb==4.3.0 --with zarr==3.5.0 python check_patch.py other_inputs.py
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
installed = Path(importlib.util.find_spec("hdmf").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "hdmf"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes = []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "-p2", "--include=hdmf/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(script)], env=env, capture_output=True, text=True)
        if f"hdmf from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == [1, 0] else 1)
