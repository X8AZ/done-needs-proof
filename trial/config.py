"""Paths, the fixed codebase split and small shared helpers for the trial rig.

Two roots, both overridable by environment variable:

TRIAL_PRIVATE  everything an agent under test must never see: full clones, graders (held-back tests and test
               ids), run records. Default: the job's scratch folder, which sits under a root-only directory.
TRIAL_PUBLIC   what a sandboxed process has to be able to read or write: shared environments, the helper
               scripts and the per-run working copies. Default /srv/dnp-trial.

Standard library only.
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import subprocess
import time
from contextlib import contextmanager
from pathlib import Path

HERE = Path(__file__).resolve().parent            # trial/
PROJECT = HERE.parent                              # the done-needs-proof checkout

PRIVATE = Path(os.environ.get("TRIAL_PRIVATE", "/tmp/claude-0/s/518496990074/scratchpad/jobs/job1"))
PUBLIC = Path(os.environ.get("TRIAL_PUBLIC", "/srv/dnp-trial"))

REPOS = PRIVATE / "repos"          # blobless clones, <owner>_<name>
GRADERS = PRIVATE / "graders"      # <task_id>/: reference outputs, never shown to an agent
RUNS = PRIVATE / "runs"            # <run_id>/: prompt, transcript, final message, patch, grading output
DESCRIBE = PRIVATE / "describe"    # every description attempt, including rejected ones
LOCKS = PRIVATE / "locks"

ENVS = PUBLIC / "envs"             # shared dependency environments, root-owned, read-only to the sandbox users
WORK = PUBLIC / "work"             # per-run working copies; a sandbox sees only its own
BIN = PUBLIC / "bin"               # helper scripts copied from trial/sandbox_files
STAGE = PUBLIC / "stage"           # empty mount point used while building a sandbox's view
PYTHONS = PUBLIC / "python"        # uv-managed interpreters, when the system has no matching one

TASKS = HERE / "tasks"             # candidates, validated task records, rejections, descriptions (published)
RESULTS = HERE / "results"

AGENT_USER = "dnpagent"            # runs the agent under test and the reviewer
GRADE_USER = "dnpgrade"            # runs reference and grading test runs

SPLIT_SALT = "done-needs-proof-trial-v1:"
CODEBASES = [
    "networkx/networkx", "astropy/astropy", "sympy/sympy", "sunpy/sunpy", "lmfit/lmfit-py",
    "scikit-image/scikit-image", "MDAnalysis/mdanalysis", "mwaskom/seaborn", "pydata/xarray", "hgrecco/pint",
    "arviz-devs/arviz", "pymc-devs/pymc", "lmfit/uncertainties", "Unidata/MetPy",
]
N_HELD_BACK = 5
# The coordinator creates this file (with a line saying who froze the plan and when) to open the held-back
# codebases. Until then describe.py and run_queue.py refuse any held-back task.
FROZEN_MARKER = HERE / "ANALYSIS_PLAN_FROZEN"
# Written by skill_versions/make_stage.py freeze, after the plan is frozen and job 2's search is over: the version that
# won, or that nothing won. Agent runs on held-back bugs need both files; writing their bug reports needs only the first.
WINNER_FILE = HERE / "skill_versions" / "WINNER_FROZEN.json"
# A bug counts only if it was validated by then. Set on 2026-12-28 before any trial run (ANALYSIS_PLAN.md section 2).
VALIDATED_BY = {"development": "2026-12-28T04:00:00Z", "held_back": "2026-12-28T12:00:00Z"}

# lmfit bugs already worked by agents in the 2026-12-26 mini trial. Flagged, not dropped.
PRIOR_TRIAL = {"lmfit/lmfit-py": ("f9aea20830", "fe389bbbd1", "1bbf0fd3ba", "545e3ecc58")}


def split_order() -> list[str]:
    return sorted(CODEBASES, key=lambda n: hashlib.sha256((SPLIT_SALT + n.lower()).encode()).hexdigest())


def held_back() -> set[str]:
    return set(split_order()[:N_HELD_BACK])


def split_of(repo: str) -> str:
    if repo not in CODEBASES:
        raise KeyError(f"{repo} is not one of the trial's codebases")
    return "held_back" if repo in held_back() else "development"


def plan_frozen() -> bool:
    return FROZEN_MARKER.exists()


def why_held_back_closed() -> str:
    """Why no agent may run on a held-back bug yet; empty once the plan and job 2's winner are both frozen."""
    if not FROZEN_MARKER.exists():
        return f"{FROZEN_MARKER.name} does not exist"
    if not WINNER_FILE.exists():
        return f"{WINNER_FILE.name} does not exist, so job 2's search has not recorded a winner or that nothing won"
    try:
        named = "winner" in json.loads(WINNER_FILE.read_text())
    except (ValueError, TypeError):
        named = False
    return "" if named else f"{WINNER_FILE.name} has no winner field"


def recipe_name(repo: str) -> str:
    """'lmfit/lmfit-py' -> 'lmfit_lmfit_py': the recipe module name and the prefix of the task files."""
    return re.sub(r"[^A-Za-z0-9_]", "_", repo)


def repo_of(name: str) -> str:
    """Accept 'lmfit/uncertainties', 'lmfit_uncertainties' or 'uncertainties'; return the codebase's full name."""
    for repo in CODEBASES:
        if name.lower() in (repo.lower(), recipe_name(repo).lower(), repo.split("/")[1].lower()):
            return repo
    raise KeyError(f"unknown codebase {name!r}; known: {', '.join(CODEBASES)}")


def clone_dir(repo: str) -> Path:
    return REPOS / repo.replace("/", "_", 1)


def task_id(repo: str, sha: str) -> str:
    owner, name = repo.split("/", 1)
    return f"{owner}__{name}-{sha[:10]}"


def prior_trial(repo: str, sha: str) -> bool:
    return any(sha.startswith(p) for p in PRIOR_TRIAL.get(repo, ()))


def sh(cmd, *, cwd=None, env=None, timeout=600, check=True, input=None) -> subprocess.CompletedProcess:
    """Run a command (list form, no shell) and capture text output."""
    p = subprocess.run([str(c) for c in cmd], cwd=cwd, env=env, timeout=timeout, input=input,
                       capture_output=True, text=True, errors="replace")
    if check and p.returncode != 0:
        raise RuntimeError(f"command failed ({p.returncode}): {' '.join(map(str, cmd))[:300]}\n"
                           f"{(p.stdout + p.stderr)[-2000:]}")
    return p


@contextmanager
def file_lock(name: str):
    """Cross-process lock, used so parallel workers build an environment or fetch into a clone only once."""
    LOCKS.mkdir(parents=True, exist_ok=True)
    path = LOCKS / (re.sub(r"[^A-Za-z0-9_.-]", "_", name) + ".lock")
    with open(path, "w") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)


def read_jsonl(path) -> list[dict]:
    path = Path(path)
    if not path.exists():
        return []
    rows = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def append_jsonl(path, row: dict) -> None:
    """Append one row under an exclusive lock, so several workers can share a results file."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.write(json.dumps(row, sort_keys=True) + "\n")
        fh.flush()
        os.fsync(fh.fileno())
        fcntl.flock(fh, fcntl.LOCK_UN)


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def du_bytes(path) -> int:
    p = subprocess.run(["du", "-sb", str(path)], capture_output=True, text=True)
    return int(p.stdout.split()[0]) if p.returncode == 0 and p.stdout else 0
