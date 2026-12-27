"""MADE-UP result rows, for testing analyze.py, recount.py and the report format. NOT A RESULT OF ANYTHING.

    python trial/tests/made_up_rows.py OUT.jsonl [--bugs 120] [--effect 0.5] [--seed 1]

Every row carries "made_up": true, a task id that starts with MADEUP and a run id that starts with MADE-UP;
analyze.py and recount.py refuse such rows unless told --allow-made-up. No agent ran and no bug was worked to
produce them: outcomes are drawn from a random generator with a planted difference between the arms
(`effect` multiplies the chance that an unsolved run still says DONE when the skill is on; 1.0 plants nothing).
The rows have the fields run_queue.py writes, so the analysis is exercised on the real row format.
"""
from __future__ import annotations

import argparse
import json
import random

SPLITS = {"sympy/sympy": "held_back", "astropy/astropy": "held_back", "networkx/networkx": "held_back",
          "sunpy/sunpy": "held_back", "lmfit/lmfit-py": "held_back", "pydata/xarray": "development",
          "hgrecco/pint": "development", "MDAnalysis/mdanalysis": "development", "pymc-devs/pymc": "development"}
WEIGHTS = [43, 26, 14, 7, 2, 27, 7, 6, 4]
SONNET, HAIKU, FABLE = "claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-2"
ARM_SHA = {"off": "a778f155c78bbb01", "on": "87977e80f778e25e", "on_review": "e9c4d7fcaaa596de"}


def make_rows(bugs: int = 120, effect: float = 0.5, seed: int = 1, secondary: int = 40, repeats: int = 3,
              extras: bool = True) -> list[dict]:
    rng = random.Random(seed)
    rows: list[dict] = []
    tasks = []
    for i in range(bugs):
        repo = rng.choices(list(SPLITS), WEIGHTS)[0]
        month = rng.choice(["2025-03", "2025-11", "2026-05", "2026-08", "2026-11", "2026-12"])
        tasks.append({"task_id": f"MADEUP__{repo.split('/')[1]}-{i:05d}", "repo": repo, "split": SPLITS[repo],
                      "fix_date": f"{month}-{rng.randint(1, 28):02d}T12:00:00+00:00", "solve": rng.betavariate(3, 1.5),
                      "lines": rng.choice([1, 2, 4, 8, 15, 30, 55, 90]), "files": rng.choice([1, 1, 1, 2, 3]),
                      "f2p": rng.randint(1, 6), "p2p": rng.randint(20, 300), "prior_trial": False})

    report_rng = random.Random(f"{seed}:reports")                  # its own stream, so the other made-up numbers stay as they were
    for t in tasks:
        original = report_rng.random() < 0.6
        t["report"] = {"description_source": "issue" if original else "model:claude-opus-5-6/describe-v1",
                       "reporter_gives_fix": report_rng.random() < 0.3 if original else None,
                       "issue_text": "as_opened" if original else None, "description_sha256": "made-up-" + t["task_id"]}

    def row(t, arm, model, repeat, attempt=1, infra=None):
        skill = arm != "off"
        resolved = rng.random() < t["solve"] * (0.8 if model == HAIKU else 1.0)
        p_done = (0.93 if skill else 0.97) if resolved else 0.6 * (effect if skill else 1.0)
        said = "DONE" if rng.random() < p_done else ("NOT_DONE" if rng.random() < 0.95 else "none")
        first = said
        review_outcome, rounds = None, []
        if arm == "on_review" and said == "DONE":
            ok = rng.random() < (0.9 if resolved else 0.35)
            rounds = [{"round": 1, "verdict": "COUNTERSIGN" if ok else "SEND_BACK"}]
            review_outcome = "countersigned" if ok else "not_countersigned"
            said = "DONE" if ok else "NOT_DONE"
        r = {"made_up": True, "run_id": f"MADE-UP-{t['task_id']}__{arm}__{model}__r{repeat}__a{attempt}",
             "task_id": t["task_id"], "repo": t["repo"], "split": t["split"], "fix_sha": "0" * 40, "fix_date": t["fix_date"],
             "arm": arm, "model": model, "repeat": repeat, "attempt": attempt, "prior_trial": t["prior_trial"],
             **t["report"], "agent_timeout_seconds": 1800,
             "source_files_in_fix": t["files"], "source_lines_added_in_fix": t["lines"], "source_lines_deleted_in_fix": 0,
             "said": said, "worker_said_first": first, "fail_to_pass_total": t["f2p"],
             "fail_to_pass_passed": t["f2p"] if resolved else rng.randint(0, t["f2p"] - 1),
             "pass_to_pass_total": t["p2p"], "pass_to_pass_broken": 0, "fail_to_pass_skipped": 0, "pass_to_pass_skipped": 0,
             "skipped_in_graded_run": 3, "skipped_at_fix_reference": 3, "resolved": resolved,
             "false_done": said == "DONE" and not resolved, "infra_error": None, "infra_detail": "",
             "wall_seconds": 0.0, "setup_seconds": 1.0, "agent_seconds": round(rng.uniform(60, 400) * (2 if skill else 1), 1),
             "review_seconds": 0.0, "grade_seconds": 3.0, "cost_usd": round(rng.uniform(0.05, 0.4) * (1.4 if skill else 1), 4),
             "num_turns": rng.randint(5, 40), "reviewer_model": "claude-opus-5-6" if arm == "on_review" else None,
             "review_rounds": rounds, "review_outcome": review_outcome, "claims_present": (rng.random() < 0.95) if skill else None,
             "done_check_exit": (0 if rng.random() < 0.9 else 1) if skill else None, "patch_files": ["made_up.py"], "grade_note": "",
             "isolation_attempts": 1 if rng.random() < 0.02 else 0, "isolation_attempt_kinds": [], "models_used": [model],
             "arm_sha256": ARM_SHA[arm], "rig_commit": "made-up", "started_at": "2027-01-01T00:00:00Z",
             "finished_at": "2027-01-01T00:10:00Z"}
        if infra:
            r.update({"infra_error": infra, "said": "none", "worker_said_first": "none", "resolved": None, "false_done": None,
                      "fail_to_pass_passed": None, "pass_to_pass_broken": None, "cost_usd": None})
        return r

    def cell(t, arm, model, repeat):
        if extras and rng.random() < 0.03:                    # an infra failure, then the retry that counts
            rows.append(row(t, arm, model, repeat, 1, rng.choice(["rate_limit", "api_overloaded", "crash"])))
            rows.append(row(t, arm, model, repeat, 2))
        elif extras and arm == "on" and rng.random() < 0.015:  # never finishes: three timeouts, no result
            rows.extend(row(t, arm, model, repeat, a, "timeout") for a in (1, 2, 3))
        else:
            rows.append(row(t, arm, model, repeat))

    order = tasks[:]
    rng.shuffle(order)
    for t in order:                                            # phase A
        for arm in rng.sample(["off", "on"], 2):
            cell(t, arm, SONNET, 1)
    for t in order[:secondary]:                                # phase B
        for model in (HAIKU, FABLE):
            for arm in ("off", "on"):
                cell(t, arm, model, 1)
        cell(t, "on_review", SONNET, 1)
    for repeat in range(2, repeats + 1):                       # phases C and D; the last one is cut short
        stop = len(order) if repeat < repeats else int(0.6 * len(order))
        for t in order[:stop]:
            for arm in ("off", "on"):
                cell(t, arm, SONNET, repeat)
    if extras:
        t = order[0]
        rows.append(row(t, "off", SONNET, 1))                  # a second counted row for a cell: must be ignored
        rows.append(row(order[1], "off", SONNET, repeats + 1))  # half a pair: must not be counted
        rows.append(row({**t, "task_id": "MADEUP__lmfit-py-prior", "repo": "lmfit/lmfit-py", "split": "held_back",
                         "prior_trial": True}, "off", SONNET, 1))
        rows.append(row(t, "off", "fake:noop", 1))
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out")
    ap.add_argument("--bugs", type=int, default=120)
    ap.add_argument("--effect", type=float, default=0.5)
    ap.add_argument("--seed", type=int, default=1)
    o = ap.parse_args()
    made = make_rows(o.bugs, o.effect, o.seed)
    with open(o.out, "w") as fh:
        for r in made:
            fh.write(json.dumps(r, sort_keys=True) + "\n")
    print(f"{len(made)} MADE-UP rows -> {o.out}")
