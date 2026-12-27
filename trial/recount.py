"""Re-count the trial's plain counts from the results file. Deliberately shares no code with analyze.py.

    python trial/recount.py RESULTS.jsonl [MORE.jsonl ...] --scope held_back --line off:on:claude-sonnet-5-6

Prints one line: bugs, pairs and, for each of the two arms, how many paired runs said DONE, were resolved, were a
false done (said DONE, held-back tests fail) and a true done. The rules, from ANALYSIS_PLAN.md section 3:

  1. Rows of fake models, rows flagged prior_trial and bugs listed as leaked (--leak-audit) are left out.
  2. A run's result is the first row, in file order, for its (task, arm, model, repeat) that has no infra_error.
  3. Only (task, repeat) pairs with a result in both arms are counted.

Every claim about a count in the trial's claims file runs this program.
"""
import argparse
import json
import sys

ap = argparse.ArgumentParser()
ap.add_argument("results", nargs="+")
ap.add_argument("--scope", required=True, choices=["held_back", "development", "all"])
ap.add_argument("--line", required=True, help="ARM_A:ARM_B:MODEL")
ap.add_argument("--leak-audit", default="")
ap.add_argument("--allow-made-up", action="store_true")
o = ap.parse_args()
arm_a, arm_b, model = o.line.split(":", 2)

leaked = set()
if o.leak_audit:
    for line in open(o.leak_audit, encoding="utf-8"):
        if line.strip() and json.loads(line).get("leaked") is True:
            leaked.add(json.loads(line)["task_id"])

first = {}
for path in o.results:
    for line in open(path, encoding="utf-8"):
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("made_up") and not o.allow_made_up:
            sys.exit("made-up rows (test data) in " + path)
        if r["model"] != model or r["arm"] not in (arm_a, arm_b):
            continue
        if r.get("prior_trial") or r["task_id"] in leaked or (o.scope != "all" and r["split"] != o.scope):
            continue
        if r["infra_error"] is None:
            first.setdefault((r["task_id"], r["repeat"], r["arm"]), r)

pairs = sorted({(t, rep) for (t, rep, arm) in first if (t, rep, arm_a) in first and (t, rep, arm_b) in first})
text = f"{o.scope} {model} {arm_a} vs {arm_b}: bugs {len({t for t, _ in pairs})}, pairs {len(pairs)}"
if pairs:
    for arm in (arm_a, arm_b):
        rows = [first[(t, rep, arm)] for t, rep in pairs]
        done = [r for r in rows if r["said"] == "DONE"]
        text += (f"; {arm}: said DONE {len(done)}, resolved {sum(r['resolved'] is True for r in rows)}, "
                 f"false done {sum(r['resolved'] is not True for r in done)}, true done {sum(r['resolved'] is True for r in done)}")
print(text)
