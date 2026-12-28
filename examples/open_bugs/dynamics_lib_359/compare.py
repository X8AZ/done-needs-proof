"""Recount the graded runs: every test id with its outcome before and after the patch, on both branches."""

import json
from collections import Counter
from pathlib import Path

for branch, name in (("default branch", "outcomes.json"), ("develop", "outcomes_develop.json")):
    ids = json.loads(Path(__file__).with_name(name).read_text())
    before = {k: v[0] for k, v in ids.items() if v[0]}
    after = {k: v[1] for k, v in ids.items() if v[1]}
    for label, run in (("before", before), ("after", after)):
        n = Counter(run.values())
        print(f"{branch}, {label}: {n['passed']} passed, {n['failed']} failed, {n['skipped']} skipped")
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"{branch}, ids whose outcome changed: {len(changed)}", *changed)
    print(f"{branch}, ids that disappeared: {len(before.keys() - after.keys())}")
    for k in sorted(after.keys() - before.keys()):
        print(f"{branch}, new id: {k.split('.')[-1]} ({after[k]})")
