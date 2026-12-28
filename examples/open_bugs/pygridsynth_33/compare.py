"""Recount the graded runs from outcomes.json (every test id with its outcome before and after the patch)."""

import json
from collections import Counter
from pathlib import Path

order = ("passed", "failed", "skipped")
for version, ids in json.loads(Path(__file__).with_name("outcomes.json").read_text()).items():
    before = {k: v[0] for k, v in ids.items() if v[0]}
    after = {k: v[1] for k, v in ids.items() if v[1]}
    for label, run in (("before", before), ("after", after)):
        n = Counter(run.values())
        print(f"{version} {label}: " + ", ".join(f"{n[o]} {o}" for o in order))
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"{version} ids whose outcome changed: {len(changed)}", *changed)
    print(f"{version} ids that disappeared: {len(before.keys() - after.keys())}")
    print(f"{version} new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))
