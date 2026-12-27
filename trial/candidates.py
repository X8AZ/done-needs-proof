"""Turn the miner's output into the trial's candidate list.

    python -m trial.candidates [MINED_TASKS_JSONL]

Reads the output of trial/mine_tasks.py (default: the 2026-12-26 scouting file), keeps the 14 trial codebases,
and writes trial/tasks/candidates.jsonl (one line per candidate, commit bodies left out to keep the file small)
and trial/tasks/candidates.summary.json. Each candidate gets its task id, its split (development or held_back,
by the fixed sha256 rule in config.py) and a prior_trial flag for the four lmfit bugs agents have already worked.
"""
from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

from . import config as C

DEFAULT = Path("/tmp/claude-0/s/518496990074/scratchpad/big-bets/work/trial/tasks.jsonl")


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    src = Path(argv[0]) if argv else DEFAULT
    rows, left_out = [], Counter()
    for r in C.read_jsonl(src):
        if r["repo"] not in C.CODEBASES:
            left_out[r["repo"]] += 1
            continue
        rows.append({"task_id": C.task_id(r["repo"], r["sha"]), "repo": r["repo"], "split": C.split_of(r["repo"]),
                     "fix_sha": r["sha"], "parent_sha": r["parent"], "date": r["date"], "subject": r["subject"][:200],
                     "issue_refs": r["issue_refs"], "mined_src_files": r["src_files"],
                     "mined_test_files": r["test_files"], "prior_trial": C.prior_trial(r["repo"], r["sha"])})
    rows.sort(key=lambda r: (r["repo"].lower(), r["date"], r["fix_sha"]))
    C.TASKS.mkdir(exist_ok=True)
    out = C.TASKS / "candidates.jsonl"
    out.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
    per = Counter(r["repo"] for r in rows)
    summary = {"source": str(src), "written": C.now(), "candidates": len(rows),
               "split_rule": f'sha256("{C.SPLIT_SALT}" + lowercased name), first {C.N_HELD_BACK} held back',
               "held_back": {k: per[k] for k in C.split_order()[:C.N_HELD_BACK]},
               "development": {k: per[k] for k in C.split_order()[C.N_HELD_BACK:]},
               "prior_trial_flagged": [r["task_id"] for r in rows if r["prior_trial"]],
               "left_out_not_a_trial_codebase": dict(left_out)}
    (C.TASKS / "candidates.summary.json").write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(summary, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
