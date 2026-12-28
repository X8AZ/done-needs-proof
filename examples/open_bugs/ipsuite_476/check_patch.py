"""Fetch IPSuite at the commit the patch was made on, run reproduce.py on it, apply patch.diff, run it again.

--more runs other_inputs.py instead; --review runs review_inputs.py on both versions (about 5 minutes); --full runs the report's full 200000 steps (default: 50000).
Needs git, github.com, ase and numpy. IPSuite is not installed: its integrators.py is loaded on its own.
"""

import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "236f4acb1f405c09e45e48640023f70e615b7432"
mode = "".join(sys.argv[1:])
script, extra = {"--more": ("other_inputs.py", []), "--full": ("reproduce.py", ["200000"])}.get(
    mode, ("reproduce.py", ["50000"])
)

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/zincware/IPSuite", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    target = Path(tmp, "ipsuite/calculators/integrators.py")
    if mode == "--review":
        old = Path(tmp, "before.py")
        old.write_text(target.read_text())
        git("apply", str(HERE / "patch.diff"))
        sys.exit(subprocess.run([sys.executable, str(HERE / "review_inputs.py"), str(old), str(target)]).returncode)

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        run = subprocess.run([sys.executable, str(HERE / script), str(target), *extra], capture_output=True, text=True)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()), run.stderr)

sys.exit(0 if codes == [1, 0] else 1)
