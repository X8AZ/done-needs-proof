"""Fetch ZnH5MD at the commit the patch was made on, run reproduce.py on it, apply patch.diff, run it again.

With --more it runs other_inputs.py instead, with --review the second reviewer's review_inputs.py.
Needs git, access to github.com and an environment with an installed znh5md: the fetched copy is the one imported, but
znh5md asks for its installed version when it is imported. The command is in NOTE.md and claims.json.
"""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPT = {"--more": "other_inputs.py", "--review": "review_inputs.py"}.get("".join(sys.argv[1:]), "reproduce.py")
COMMIT = "29117a587562f8b870cc01d9d3f85d99bbe3107a"

with tempfile.TemporaryDirectory() as tmp:

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/zincware/ZnH5MD", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    codes = []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        command = [sys.executable, str(HERE / SCRIPT)]
        env = {**os.environ, "PYTHONPATH": tmp, "PYTHONDONTWRITEBYTECODE": "1"}
        run = subprocess.run(command, cwd=tmp, env=env, capture_output=True, text=True)
        if f"znh5md from {tmp}" not in run.stdout:
            sys.exit("the copy was not the one tested\n" + run.stdout + run.stderr)
        codes.append(run.returncode)
        print(f"{label} the patch: exit {run.returncode}")
        print("\n".join("  " + line for line in run.stdout.splitlines()[:-1]))

sys.exit(0 if codes == ([1, 0] if SCRIPT == "reproduce.py" else [0, 0]) else 1)
