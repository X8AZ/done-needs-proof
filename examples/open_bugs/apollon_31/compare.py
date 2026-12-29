"""Recount the graded runs from outcomes.json (every test id with its outcome before and after the patch).

The first line for each run gives passed / failed / skipped / error.
"""

import json
from collections import Counter
from pathlib import Path

order = ("passed", "failed", "skipped", "error")
for name, ids in json.loads(Path(__file__).with_name("outcomes.json").read_text()).items():
    before = {k: v[0] for k, v in ids.items() if v[0]}
    after = {k: v[1] for k, v in ids.items() if v[1]}
    counts = [" / ".join(str(Counter(run.values())[o]) for o in order) for run in (before, after)]
    moved = sum(k not in after or before[k] != after[k] for k in before)
    print(f"{name}: {counts[0]} before, {counts[1]} after, {moved} changed or gone")
    for label, run in (("before", before), ("after", after)):
        n = Counter(run.values())
        print(f"  {label}: " + ", ".join(f"{n[o]} {o}" for o in order))
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"  ids whose outcome changed: {len(changed)}", *(f"{k} ({before[k]} to {after[k]})" for k in changed))
    print(f"  ids that disappeared: {len(before.keys() - after.keys())}")
    print("  new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))
