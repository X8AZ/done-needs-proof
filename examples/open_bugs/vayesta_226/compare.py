"""Recount the graded runs from outcomes.json (every test id with its outcome before and after the patch)."""

import json
from collections import Counter
from pathlib import Path

for run, ids in json.loads(Path(__file__).with_name("outcomes.json").read_text()).items():
    print(run)
    before = {k: v[0] for k, v in ids.items() if v[0]}
    after = {k: v[1] for k, v in ids.items() if v[1]}
    for label, side in (("before", before), ("after", after)):
        n = Counter(side.values())
        print(f"  {label}: " + ", ".join(f"{n[o]} {o}" for o in ("passed", "failed", "skipped")))
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"  ids whose outcome changed: {len(changed)}")
    print("\n".join(f"    {k}: {before[k]} -> {after[k]}" for k in changed) or "    none")
    print(f"  ids that disappeared: {len(before.keys() - after.keys())}")
    new = after.keys() - before.keys()
    print(f"  new ids: {len(new)}, of which passed: {sum(after[k] == 'passed' for k in new)}")
