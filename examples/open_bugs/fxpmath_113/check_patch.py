"""Fetch fxpmath at the commit the patch was made on, run reproduce.py on it, apply patch.diff, run it again.

--more runs other_inputs.py instead and compares every result before and after.
--review runs review_inputs.py on the patched source only.
Needs git, github.com and numpy. The package itself is used from the fetched source.
"""

import os
import subprocess
import sys
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
COMMIT = "ac21f999a4867133924d5ed59ed371650a685d8f"
more = "--more" in sys.argv
review = "--review" in sys.argv


def kind(line):
    result = line[23:]
    return "error" if result.startswith("!") else "Fxp" if result.startswith("Fxp ") else "plain"


with tempfile.TemporaryDirectory() as tmp:
    env = {**os.environ, "PYTHONPATH": tmp, "PYTHONDONTWRITEBYTECODE": "1"}

    def git(*args):
        subprocess.run(["git", *args], cwd=tmp, check=True, env=env)

    git("init", "-q")
    git("fetch", "-q", "--depth", "1", "https://github.com/francof2a/fxpmath", COMMIT)
    git("checkout", "-q", "FETCH_HEAD")

    if review:
        git("apply", str(HERE / "patch.diff"))
        sys.exit(subprocess.run([sys.executable, str(HERE / "review_inputs.py")], env=env).returncode)

    codes, outputs = [], []
    for label in ("before", "after"):
        if label == "after":
            git("apply", str(HERE / "patch.diff"))
        script = "other_inputs.py" if more else "reproduce.py"
        run = subprocess.run([sys.executable, str(HERE / script)], capture_output=True, text=True, env=env)
        codes.append(run.returncode)
        outputs.append(run.stdout.splitlines())
        if run.returncode not in (0, 1) or "Traceback" in run.stderr:
            sys.exit(run.stderr)
        if not more:
            print(f"{label} the patch: exit {run.returncode}")
            print("\n".join("  " + line for line in outputs[-1]))

if not more:
    sys.exit(0 if codes == [1, 0] else 1)

before, after = outputs
assert [line[:23] for line in before] == [line[:23] for line in after]
pairs = list(zip(before, after))
changes = Counter((kind(b), kind(a)) for b, a in pairs if b != a)
print(f"{len(pairs)} calls, {sum(b == a for b, a in pairs)} with the same result or error")
for (b, a), n in sorted(changes.items()):
    print(f"{n} went from {b} to {a}")
names = {b[7:23].strip() for b, a in pairs if b != a and kind(b) == "Fxp"}
print("functions that no longer return an Fxp:", *sorted(names))
