"""Recount the graded runs from outcomes.json: each test id with its outcomes in the order before, after, before, after."""

import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ids = json.loads((HERE / "outcomes.json").read_text())
order = ("passed", "failed", "skipped", "xfailed", "xpassed")
for round_no in (1, 2):
    before = {k: v[2 * round_no - 2] for k, v in ids.items() if v[2 * round_no - 2]}
    after = {k: v[2 * round_no - 1] for k, v in ids.items() if v[2 * round_no - 1]}
    for label, run in (("before", before), ("after", after)):
        n = Counter(run.values())
        print(f"round {round_no} {label}: " + ", ".join(f"{n[o]} {o}" for o in order))
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"round {round_no} ids whose outcome changed: {len(changed)}", *(f"{k} ({before[k]} -> {after[k]})" for k in changed))
    print(f"round {round_no} ids that disappeared: {len(before.keys() - after.keys())}")
    print(f"round {round_no} new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))

# timing_repeats.txt: test_registration_scales_linearly run alone, 20 times on each tree ("base" = no patch), in turn
lines = [line.split() for line in (HERE / "timing_repeats.txt").read_text().splitlines()]
for label, tree in (("before", "base"), ("after", "repo")):
    runs = [line for line in lines if line[1] == tree]
    print(f"timing test alone, {label}: {sum(line[-1] == 'failed' for line in runs)} of {len(runs)} runs failed")
