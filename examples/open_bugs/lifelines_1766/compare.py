"""Recount the graded runs from outcomes.json (every test id with its outcome before and after the patch).

"suite" is lifelines/tests as run without a display. "display" is the two test files that skip without one, run again
with DISPLAY set and the Agg backend.
"""

import json
from collections import Counter
from pathlib import Path

ids = json.loads(Path(__file__).with_name("outcomes.json").read_text())
order = ("passed", "failed", "skipped", "xfailed", "xpassed")
for name in ("suite", "display"):
    part = {k: v for k, v in ids.items() if k.startswith("display::") == (name == "display")}
    for label, i in (("before", 0), ("after", 1)):
        n = Counter(v[i] for v in part.values() if v[i])
        print(f"{name}, {label}: " + ", ".join(f"{n[o]} {o}" for o in order))
changed = sorted(k for k, (b, a) in ids.items() if b and a and b != a)
print(f"ids whose outcome changed: {len(changed)}", *changed)
print(f"ids that disappeared: {sum(1 for b, a in ids.values() if b and not a)}")
print("new ids:", *(f"{k} ({a})" for k, (b, a) in ids.items() if a and not b))
