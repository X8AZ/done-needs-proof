"""Run reproduce.py on the released lsdb-rubin 0.1.2 as it is, then on a copy with patch.diff applied.

    uv run --no-project --python 3.13 --with lsdb-rubin==0.1.2 --with lsdb==0.12.0 python check_patch.py
"""

import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
installed = Path(importlib.util.find_spec("lsdb_rubin").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "src", "lsdb_rubin"))
    env = {**os.environ, "PYTHONPATH": str(Path(tmp, "src")), "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    def run(script):
        return subprocess.run([sys.executable, "-W", "ignore", str(HERE / script)], env=env, capture_output=True, text=True)

    codes = []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "--include=src/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        result = run("reproduce.py")
        if f"lsdb_rubin from {tmp}" not in result.stderr:
            sys.exit("the copy was not the one tested\n" + result.stdout + result.stderr)
        codes.append(result.returncode)
        print(f"{label} the patch: exit {result.returncode}")
        print("\n".join("  " + line for line in result.stdout.splitlines() if line.startswith(("ok", "FAIL"))))

    ranges = run("compare_ranges.py")
    print("old and new RA ranges, whole sky map:")
    print("\n".join("  " + line for line in (ranges.stdout or ranges.stderr).splitlines()))

sys.exit(0 if codes == [1, 0] and ranges.returncode == 0 else 1)
