"""Recount the graded runs from outcomes.json: each test id with its outcome [before, after]; null = not in that run."""

import json
from collections import Counter
from pathlib import Path

ids = json.loads((Path(__file__).resolve().parent / "outcomes.json").read_text())
before = {k: v[0] for k, v in ids.items() if v[0]}
after = {k: v[1] for k, v in ids.items() if v[1]}
for label, run in (("before", before), ("after", after)):
    n = Counter(run.values())
    print(f"{label}: " + ", ".join(f"{n[o]} {o}" for o in ("passed", "failed", "error", "skipped", "xfailed", "xpassed")))
changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
print(f"ids whose outcome changed: {len(changed)}", *(f"{k} ({before[k]} -> {after[k]})" for k in changed))
print(f"ids that disappeared: {len(before.keys() - after.keys())}")
print("new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))
print("skipped after:", *sorted({k.split("[")[0] for k, v in after.items() if v == "skipped"}))
