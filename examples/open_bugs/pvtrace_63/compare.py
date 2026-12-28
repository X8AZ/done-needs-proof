"""Recount the graded runs from outcomes.json.

Each test id has its outcomes in the order: before, after (as the project's CI runs it, without the compiled engine),
then before, after (with the compiled engine built, which un-skips its tests).
"""

import json
from collections import Counter
from pathlib import Path

ids = json.loads((Path(__file__).resolve().parent / "outcomes.json").read_text())
order = ("passed", "failed", "skipped")
for start, setup in ((0, "without engine"), (2, "with engine")):
    before = {k: v[start] for k, v in ids.items() if v[start]}
    after = {k: v[start + 1] for k, v in ids.items() if v[start + 1]}
    for label, run in (("before", before), ("after", after)):
        n = Counter(run.values())
        assert set(n) <= set(order)
        print(f"{setup}, {label}: " + ", ".join(f"{n[o]} {o}" for o in order))
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"{setup}, ids whose outcome changed: {len(changed)}", *(f"{k} ({before[k]} -> {after[k]})" for k in changed))
    print(f"{setup}, ids that disappeared: {len(before.keys() - after.keys())}")
    print(f"{setup}, new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))
