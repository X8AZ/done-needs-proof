"""Run something on gradunwarp as installed, then on a copy with patch.diff applied.

Without arguments: reproduce.py. With "other_inputs": other_inputs.py on the project's dummy coefficient file. With
"review_inputs": the second agent's inputs. With "suite": the project's own tests, by test
id; the one new test must fail on the old code and pass on the new.

Needs git and gradunwarp at the commit the patch was made on. The command is in NOTE.md and claims.json.
"""

import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
what = sys.argv[1] if len(sys.argv) > 1 else "reproduce"
installed = Path(importlib.util.find_spec("gradunwarp").origin).parent

with tempfile.TemporaryDirectory() as tmp:
    shutil.copytree(installed, Path(tmp, "gradunwarp"))
    env = {**os.environ, "PYTHONPATH": tmp, "GIT_CEILING_DIRECTORIES": str(Path(tmp).parent)}
    cmd = [sys.executable, str(HERE / f"{what}.py")]
    if what == "other_inputs":
        cmd.append(str(Path(tmp, "gradunwarp/core/tests/data/gradunwarp_coeffs.grad")))
    if what == "suite":
        cmd = [sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-v", "--tb=no", "--no-header", "gradunwarp"]

    def run(label):
        out = subprocess.run(cmd, cwd=tmp, env=env, capture_output=True, text=True)
        lines = out.stdout.splitlines()
        if what == "suite":
            lines = [re.sub(r" +\[ *\d+%\]$", "", s) for s in lines if "::" in s and not s.startswith("FAILED")]
        print(f"{label}: exit {out.returncode}")
        print("\n".join("  " + s for s in lines) + ("\n" + out.stderr if out.returncode and not lines else ""))
        return out.returncode

    def apply(part):
        subprocess.run(["git", "apply", f"--include={part}", str(HERE / "patch.diff")], cwd=tmp, env=env, check=True)

    where = subprocess.run([sys.executable, "-c", "import gradunwarp; print(gradunwarp.__file__)"],
                           cwd=HERE, env=env, capture_output=True, text=True).stdout
    if not where.startswith(tmp):
        sys.exit("the copy is not the one tested: " + where)

    codes = [run("before the patch")]
    if what == "suite":
        apply("gradunwarp/core/tests/*")
        codes.append(run("new test on the old code"))
        apply("gradunwarp/core/unwarp_resample.py")
    else:
        apply("*")
    codes.append(run("after the patch"))

sys.exit(0 if codes == ([0, 1, 0] if what == "suite" else [1, 0]) else 1)
