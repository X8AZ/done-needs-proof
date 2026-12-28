"""Build the grader of bugs that another machine validated, and check that it finds the same tests.

    python -m trial.rebuild QUEUE.jsonl OUT.json [--jobs 2]      # every bug of the queue this machine has no grader for

validate.py skips a bug that has a record, so it cannot do this. Nothing under trial/tasks is written: the record and the
date of its validation stay those of the machine that validated the bug. A bug counts as the same only if the lists of
fail-to-pass and pass-to-pass tests have the same hash as in the published record. OUT.json lists the bugs that are the
same, and those that are not, with the reason; the latter must go back to the machine that validated them, and their
graders here are set aside so that no run can be graded with them. Resumable: bugs already in OUT.json are skipped.
"""
import argparse
import json
import sys
import time
import traceback
from argparse import Namespace
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import config as C
from . import envs, sandbox
from . import validate as V
from .machines import read, repo_of


def compare(ours: dict, published: dict) -> str:
    """'' if both machines found the same tests, else what differs."""
    diff = [f"{k}: {ours[k + '_count']} here, {published[k + '_count']} published"
            for k in ("fail_to_pass", "pass_to_pass") if ours["ids_sha256"][k] != published["ids_sha256"][k]]
    return "; ".join(diff)


def set_aside(tid: str) -> None:
    grader = C.GRADERS / tid
    if grader.exists():
        grader.rename(C.GRADERS / f"differs-{tid}-{int(time.time())}")


def rebuild(tid: str, published: dict, cand: dict) -> tuple[bool, str]:
    opts = Namespace(parent_runs=1, fix_runs=2, keep_work=False)
    try:
        why = compare(V.validate_one(envs.Recipe(repo_of(tid)), cand, opts), published)
    except V.Reject as r:
        why = f"{r.reason}: {str(r.detail)[-300:]}"
    except Exception:
        why = traceback.format_exc()[-600:]
    if why:
        set_aside(tid)
    return not why, why


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("queue", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--jobs", type=int, default=2)
    a = ap.parse_args(argv)
    done = json.loads(a.out.read_text()) if a.out.exists() else {"same": [], "different": {}}
    tasks = sorted({r["task"] for r in read(a.queue)})
    todo = [t for t in tasks if t not in done["same"] and not (C.GRADERS / t / "task.json").exists()]
    published, cands = {}, {c["task_id"]: c for c in C.read_jsonl(C.TASKS / "candidates.jsonl")}
    for repo in {repo_of(t) for t in todo}:
        published |= V.latest(C.TASKS / f"{envs.Recipe(repo).name}.tasks.jsonl")
    print(f"{len(tasks)} bugs in the queue, {len(todo)} to rebuild", flush=True)
    sandbox.setup_machine(verbose=False)
    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        jobs = {pool.submit(rebuild, t, published[t], cands[t]): t for t in todo}
        for f in as_completed(jobs):
            t, (same, why) = jobs[f], f.result()
            done["different"].pop(t, None)
            if same:
                done["same"].append(t)
            else:
                done["different"][t] = why
            a.out.write_text(json.dumps({"same": sorted(done["same"]), "different": done["different"]}, indent=1) + "\n")
            print(f"  {'same     ' if same else 'DIFFERENT'} {t}  {why[:160]}", flush=True)
    print(f"{len(done['same'])} same, {len(done['different'])} different")
    return 1 if done["different"] else 0


if __name__ == "__main__":
    sys.exit(main())
