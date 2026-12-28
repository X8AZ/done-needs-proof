"""Recount the graded runs from outcomes.json (every test id with its outcome before and after the patch)."""

import json
from collections import Counter
from pathlib import Path

ids = json.loads(Path(__file__).with_name("outcomes.json").read_text())
before = {k: v[0] for k, v in ids.items() if v[0]}
after = {k: v[1] for k, v in ids.items() if v[1]}
for label, run in (("before", before), ("after", after)):
    n = Counter(run.values())
    print(f"{label}: {n['passed']} passed, {n['failed']} failed, {n['skipped']} skipped")
changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
new = sorted(after.keys() - before.keys())
print(f"ids whose outcome changed: {len(changed)}", *changed)
print(f"ids that disappeared: {len(before.keys() - after.keys())}")
print(f"new ids: {len(new)}, of which passed: {sum(after[k] == 'passed' for k in new)}")
print(*("  " + k for k in new), sep="\n")
