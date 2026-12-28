"""Run reproduce.py twice: on the released discovery-pulsar 0.6.0 as it is, then on a copy with patch.diff applied.

Needs git, network access for three small pulsar files (0.8 MB, from the project's repository) and an environment with
discovery-pulsar 0.6.0:
    uv run --no-project --python 3.13 --with discovery-pulsar==0.6.0 --with jax==0.12.2 python check_patch.py
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = "https://raw.githubusercontent.com/nanograv/discovery/e337c964a43ccfdd4fbbbb7040d01540c3afa1a6/data/"
installed = Path(importlib.util.find_spec("discovery").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "src", "discovery"))
    for name in ("J0557+1551", "J0605+3757", "J1012-4235"):
        name = f"v1p1_de440_pint_bipm2019-{name}.feather"
        with urllib.request.urlopen(DATA + urllib.parse.quote(name), timeout=60) as reply:
            Path(tmp, name).write_bytes(reply.read())
    env = {**os.environ, "PYTHONPATH": str(Path(tmp, "src")), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}
    env.setdefault("JAX_PLATFORMS", "cpu")

    codes = []
    for label in ("before", "after"):
        if label == "after":
            only_code = ["--include=src/discovery/optimal.py", str(HERE / "patch.diff")]
            subprocess.run(["git", "apply", *only_code], cwd=tmp, env=env, check=True)
        run = subprocess.run([sys.executable, str(HERE / "reproduce.py"), tmp], env=env, capture_output=True, text=True)
        if f"discovery from {tmp}" not in run.stderr:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()))

sys.exit(0 if codes == [1, 0] else 1)
