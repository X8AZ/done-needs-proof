"""Recount the graded runs from outcomes.json (every test id with its outcome before and after the patch).

`python compare.py --oldest` recounts the runs with the oldest supported versions, from outcomes_oldest.json.
"""

import json
import sys
from collections import Counter
from pathlib import Path

ids = json.loads(Path(__file__).with_name("outcomes_oldest.json" if "--oldest" in sys.argv else "outcomes.json").read_text())
before = {k: v[0] for k, v in ids.items() if v[0]}
after = {k: v[1] for k, v in ids.items() if v[1]}
order = ("passed", "failed", "skipped", "xfailed", "xpassed")
for label, run in (("before", before), ("after", after)):
    n = Counter(run.values())
    print(f"{label}: " + ", ".join(f"{n[o]} {o}" for o in order))
changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
print(f"ids whose outcome changed: {len(changed)}", *changed)
print(f"ids that disappeared: {len(before.keys() - after.keys())}")
print("new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))
