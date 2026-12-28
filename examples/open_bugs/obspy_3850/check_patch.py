"""Run reproduce.py and other_inputs.py on the released obspy 1.5.2 as it is, then on a copy with patch.diff applied.

obspy/io/alsep is the same in 1.5.2 and in the commit the patch was made on, so the released wheel can be used.
Needs git and an environment with obspy 1.5.2:
    uv run --no-project --python 3.13 --with obspy==1.5.2 python check_patch.py
Given the name of another script in this folder, it runs only that one, before and after, and prints what it says.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
DAY_NS = 86400 * 10**9
installed = Path(importlib.util.find_spec("obspy").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "obspy"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}

    codes, others = [], []
    for label in ("before", "after"):
        if label == "after":
            subprocess.run(["git", "apply", "--include=obspy/*", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)
        if sys.argv[1:]:
            print(f"{label} the patch:", flush=True)
            subprocess.run([sys.executable, str(HERE / sys.argv[1])], env=env, check=True)
            continue
        run = subprocess.run([sys.executable, str(HERE / "reproduce.py")], env=env, capture_output=True, text=True)
        if f"obspy from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))
        run = subprocess.run([sys.executable, str(HERE / "other_inputs.py")], env=env, capture_output=True, text=True, check=True)
        others.append(json.loads(run.stdout))

if sys.argv[1:]:
    sys.exit(0)
print("other inputs, before against after:")
good = True
for name, old in others[0].items():
    new = others[1][name]
    if isinstance(old, str):
        print(f"  {name}: {old} -> {new}")
        continue
    same = len(old) == len(new) and all(a[0] == b[0] and a[2:] == b[2:] for a, b in zip(old, new))
    moved = sorted({(b[1] - a[1]) / DAY_NS for a, b in zip(old, new)})
    good &= same and moved == ([0] if name.startswith("wth") else [-1])
    print(f"  {name}: {len(old)} traces, samples {'the same' if same else 'DIFFER'}, start times moved by {moved} days")

sys.exit(0 if codes == [1, 0] and good else 1)
