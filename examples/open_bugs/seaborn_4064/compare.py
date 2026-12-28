"""Recount the graded runs from the outcomes*.json files (every test id with its outcome before and after the patch)."""

import json
from collections import Counter
from pathlib import Path

ORDER = ("passed", "failed", "skipped", "xfailed", "xpassed")
RUNS = {
    "whole suite, pandas 3.0.6": "outcomes.json",
    "nearest tests, pandas 3.1.2": "outcomes_pandas_3.1.2.json",
    "nearest tests, oldest supported versions, pandas 2.2.2": "outcomes_pandas_2.2.2.json",
}
for title, name in RUNS.items():
    ids = json.loads(Path(__file__).with_name(name).read_text())
    before = {k: v[0] for k, v in ids.items() if v[0]}
    after = {k: v[1] for k, v in ids.items() if v[1]}
    for label, run in (("before", before), ("after", after)):
        n = Counter(run.values())
        print(f"{title}, {label}: " + ", ".join(f"{n[o]} {o}" for o in ORDER))
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"{title}, ids whose outcome changed: {len(changed)}", *changed)
    print(f"{title}, ids that disappeared: {len(before.keys() - after.keys())}")
    print(f"{title}, new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))
