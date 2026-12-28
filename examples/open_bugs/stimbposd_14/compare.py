"""Recount the graded runs from outcomes.json (numpy 2.2.6) and outcomes_numpy246.json (numpy 2.4.6).

Each file holds every test id with its outcome before and after the patch.
"""

import json
from collections import Counter
from pathlib import Path

for name in ("outcomes.json", "outcomes_numpy246.json"):
    ids = json.loads(Path(__file__).with_name(name).read_text())
    before = {k: v[0] for k, v in ids.items() if v[0]}
    after = {k: v[1] for k, v in ids.items() if v[1]}
    for label, run in (("before", before), ("after", after)):
        n = Counter(run.values())
        print(f"{name} {label}: {n['passed']} passed, {n['failed']} failed, {n['skipped']} skipped")
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"{name} ids whose outcome changed: {len(changed)}", *changed)
    print(f"{name} ids that disappeared: {len(before.keys() - after.keys())}")
    print(f"{name} new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))
