"""Recount the graded runs (every test id with its outcome before and after the patch).

outcomes.json is the run of the files that use profiles, outcomes_wide.json the run of five whole packages.
"""

import json
from collections import Counter
from pathlib import Path

for name in ("outcomes.json", "outcomes_wide.json"):
    ids = json.loads(Path(__file__).with_name(name).read_text())
    before = {k: v[0] for k, v in ids.items() if v[0]}
    after = {k: v[1] for k, v in ids.items() if v[1]}
    print(name)
    for label, run in (("before", before), ("after", after)):
        n = Counter(run.values())
        order = ("passed", "failed", "skipped", "xfailed", "xpassed")
        print(f"  {label}: " + ", ".join(f"{n[o]} {o}" for o in order))
    changed = sorted(k for k in before.keys() & after.keys() if before[k] != after[k])
    print(f"  ids whose outcome changed: {len(changed)}", *changed)
    print(f"  ids that disappeared: {len(before.keys() - after.keys())}")
    print("  new ids:", *(f"{k} ({after[k]})" for k in sorted(after.keys() - before.keys())))
