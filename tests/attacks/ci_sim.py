"""A local stand-in for one GitHub Actions run of a kit's `.github/workflows/done-check.yml` on a pull request.

It is a simulation, written here, of what GitHub documents; it has NOT been compared with a real run. What it does:

- reads the workflow of the BASE tree when the workflow listens to `pull_request_target` (GitHub then uses the base
  branch's workflow file), and the CHANGE's own workflow when it listens to `pull_request` (GitHub then uses the
  pull request's file);
- lays out each `actions/checkout` step in a scratch workspace: the change's files when the step's `ref` names the
  pull request head, or always for `pull_request`; otherwise the base branch's files;
- runs each `run:` line with bash in that workspace, except `pip install` (skipped), the line that merges the base
  branch into the change (skipped: these trees have no history, and the change's files are taken to be the result) and
  the `gh api` line that asks GitHub for approvals (replaced by writing the approvers this simulation was told about to
  the same file). Those two lines are tested by themselves, on real repositories and recorded answers, in
  test_round2.py.

`extra` words are added after each `done_check.py` on a run line (the mutant tests add --fast so that the suite does
not start itself again from inside a copy). The run is simulated as a pull request: no `EVENT`, `HEAD_SHA` or other
`env:` value of a step is set.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import kit


def steps_of(workflow: str) -> list[dict]:
    """The steps of the first job, each as {'uses', 'path', 'ref', 'run'} (missing keys are '')."""
    body = workflow.split("steps:", 1)[1]
    blocks = re.split(r"^\s{6}- ", body, flags=re.M)[1:]
    steps = []
    for block in blocks:
        def value(key):
            m = re.search(rf"^\s*(?:- )?{key}:\s*(.*)$", block, re.M)
            return m.group(1).strip() if m else ""
        steps.append({k: value(k) for k in ("uses", "path", "ref", "run")})
    return steps


def simulate(base: Path, change: Path, tmp: Path, approvers: tuple = (), extra: tuple = ()) -> kit.Run:
    base_flow = (base / ".github/workflows/done-check.yml").read_text(encoding="utf-8")
    target = "pull_request_target" in base_flow
    flow = base_flow if target else (change / ".github/workflows/done-check.yml").read_text(encoding="utf-8")
    work = tmp / "workspace"
    work.mkdir(parents=True)
    env = dict(os.environ, PATH=str(Path(sys.executable).parent) + os.pathsep + os.environ.get("PATH", ""))
    change_dir, rc, out = work, 0, ""
    for step in steps_of(flow):
        if "actions/checkout" in step["uses"]:
            from_change = (not target) or "head" in step["ref"]
            dest = work / (step["path"] or ".")
            shutil.copytree(change if from_change else base, dest, ignore=kit.IGNORE, dirs_exist_ok=True)
            if from_change:
                change_dir = dest
        elif step["run"] and not step["run"].startswith("pip install"):
            line = step["run"]
            if " merge " in line:
                continue
            if "gh api" in line:
                wanted = re.search(r">\s*(\S+?)[;\s]", line)
                (work / wanted.group(1)).write_text("".join(a + "\n" for a in approvers), encoding="utf-8")
                continue
            line = line.replace("done_check.py", "done_check.py" + "".join(" " + w for w in extra))
            p = subprocess.run(["bash", "-c", line], cwd=str(work), env=env, capture_output=True, text=True, timeout=3600)
            out += p.stdout + p.stderr
            rc = rc or p.returncode
    return kit.Run(rc, out.strip(), change_dir / "claims_report.json")


def red(run: kit.Run) -> bool:
    """Would this run block the merge? Any non-zero exit does, except exit 2 that comes only from `--fast` skipping
    slow claims (the simulation's own doing), with every claim that did run graded PASS."""
    if run.rc == 0:
        return False
    if run.rc == 2 and run.report and run.report.get("skipped_ids"):
        counts = run.report.get("counts", {})
        return bool(counts.get("FAIL") or counts.get("UNVERIFIED"))
    return True
