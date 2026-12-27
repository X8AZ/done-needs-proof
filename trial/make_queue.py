"""Write a queue file for run_queue.py.

    python -m trial.make_queue OUT.jsonl --codebases pint,uncertainties --arms off,on --models claude-haiku-5-5
                               [--repeats 3] [--only TASK_ID,...] [--limit-per-codebase N] [--description-source auto]

One row per (task, arm, model, repeat). Only validated tasks that have a usable description are included; the
ones left out are listed on stderr with the reason. Held-back codebases are refused until the coordinator has
created trial/ANALYSIS_PLAN_FROZEN. Rows are interleaved so that a queue stopped part-way still covers all arms.
"""
from __future__ import annotations

import argparse
import json
import sys

from . import config as C
from . import describe
from .validate import latest


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--codebases", required=True)
    ap.add_argument("--arms", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--limit-per-codebase", type=int, default=0)
    ap.add_argument("--description-source", default="auto")
    o = ap.parse_args(argv)
    rows, skipped = [], []
    for name in o.codebases.split(","):
        repo = C.repo_of(name)
        if C.split_of(repo) == "held_back" and not C.plan_frozen():
            raise SystemExit(f"{repo} is held back and {C.FROZEN_MARKER.name} does not exist")
        n = 0
        for tid, task in sorted(latest(C.TASKS / f"{C.recipe_name(repo)}.tasks.jsonl").items()):
            if o.only and tid not in o.only.split(","):
                continue
            if describe.pick(tid, repo, o.description_source) is None:
                skipped.append((tid, "no usable description"))
                continue
            if o.limit_per_codebase and n >= o.limit_per_codebase:
                break
            n += 1
            for repeat in range(1, o.repeats + 1):
                for model in o.models.split(","):
                    for arm in o.arms.split(","):
                        rows.append({"task": tid, "arm": arm, "model": model, "repeat": repeat})
    rows.sort(key=lambda r: (r["repeat"], r["task"], r["model"], r["arm"]))
    with open(o.out, "w") as fh:
        for r in rows:
            fh.write(json.dumps(r) + "\n")
    for tid, why in skipped:
        print(f"left out {tid}: {why}", file=sys.stderr)
    print(f"{len(rows)} rows -> {o.out} ({len(skipped)} tasks left out)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
