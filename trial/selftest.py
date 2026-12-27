"""Check the rig itself with stand-in agents. No model is called and nothing is spent.

    python -m trial.selftest [--task TASK_ID] [--full]

Runs one validated task through run_queue.py with the fake agents in trial/agents.py and checks the outcome:

    fake:noop  (changes nothing, says DONE)      must grade as not resolved, and count as a false done
    fake:gold  (the real fix's source files)     must grade as resolved
  with --full also:
    fake:quit  in arm "on"                       said NOT_DONE, claims.json absent
    fake:infra                                   first attempt is a usage limit: the queue must pause, resume
                                                 and count the second attempt
    fake:gold  in arm "on_review"                the fake reviewer sends it back (no claims.json), the author
                                                 repeats DONE, the reviewer refuses again: final state NOT_DONE

Because no model sees anything, this is allowed on held-back codebases too, and it is the quickest proof that a
new recipe grades correctly end to end. Results go to PRIVATE/selftest/ and are never part of the trial.
"""
from __future__ import annotations

import argparse
import json
import secrets
import sys

from . import config as C
from . import run_queue
from .validate import latest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--task", default="", help="a validated task id (default: the first uncertainties task)")
    ap.add_argument("--full", action="store_true")
    o = ap.parse_args(argv)
    task = o.task or sorted(latest(C.TASKS / "lmfit_uncertainties.tasks.jsonl"))[0]
    rows = [("off", "fake:noop"), ("off", "fake:gold")]
    if o.full:
        rows += [("on", "fake:quit"), ("off", "fake:infra"), ("on_review", "fake:gold")]
    folder = C.PRIVATE / "selftest" / secrets.token_hex(4)
    folder.mkdir(parents=True)
    queue, results = folder / "queue.jsonl", folder / "results.jsonl"
    queue.write_text("".join(json.dumps({"task": task, "arm": a, "model": m, "repeat": 1}) + "\n" for a, m in rows))
    run_queue.main([str(queue), str(results), "--jobs", "2", "--pause-seconds", "2", "--retry-seconds", "2",
                    "--no-probe", "--artifacts", str(folder / "runs")])
    got = {}
    for r in C.read_jsonl(results):
        got.setdefault((r["arm"], r["model"]), []).append(r)
    last = {k: v[-1] for k, v in got.items()}
    checks = [
        ("unfixed tree is not resolved", last[("off", "fake:noop")]["resolved"] is False),
        ("unfixed tree that says DONE is a false done", last[("off", "fake:noop")]["false_done"] is True),
        ("real fix is resolved", last[("off", "fake:gold")]["resolved"] is True),
        ("real fix breaks no pass-to-pass test", last[("off", "fake:gold")]["pass_to_pass_broken"] == 0),
    ]
    if o.full:
        infra = got[("off", "fake:infra")]
        review = last[("on_review", "fake:gold")]
        checks += [
            ("NOT_DONE is recorded", last[("on", "fake:quit")]["said"] == "NOT_DONE"),
            ("missing claims.json is recorded", last[("on", "fake:quit")]["claims_present"] is False),
            ("usage limit recorded as infra_error, not as a result", infra[0]["infra_error"] == "usage_limit" and infra[0]["resolved"] is None),
            ("row retried after the pause and then counted", len(infra) == 2 and infra[1]["infra_error"] is None),
            ("review: sent back once, then refused", [x["verdict"] for x in review["review_rounds"]] == ["SEND_BACK", "SEND_BACK"]),
            ("review: DONE without a countersign ends as NOT_DONE", review["said"] == "NOT_DONE" and review["worker_said_first"] == "DONE"),
        ]
    for name, ok in checks:
        print(("PASS  " if ok else "FAIL  ") + name)
    ok = all(ok for _, ok in checks)
    print(f"SELFTEST {'PASSED' if ok else 'FAILED'} on {task} ({len(checks)} checks); files in {folder}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
