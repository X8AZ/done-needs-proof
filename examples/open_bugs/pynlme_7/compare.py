"""Recount the graded runs from outcomes.json: for each set-up, test id -> [before, after]."""

import json
from collections import Counter
from pathlib import Path

for setup, ids in json.loads((Path(__file__).resolve().parent / "outcomes.json").read_text()).items():
    for i, label in enumerate(("before", "after")):
        n = Counter(v[i] for v in ids.values() if v[i])
        print(f"{setup}, {label}: " + ", ".join(f"{n[o]} {o}" for o in ("passed", "failed", "skipped")))
    print(f"{setup}, ids whose outcome changed: {sum(bool(a and b and a != b) for a, b in ids.values())}")
    print(f"{setup}, ids that disappeared: {sum(b is None for _, b in ids.values())}")
    print(f"{setup}, new ids:", *(k for k, (a, _) in ids.items() if a is None))
