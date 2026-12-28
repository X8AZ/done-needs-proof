"""Recount the usage-example runs from examples_before_after.json. The project has no tests to recount."""

import json
from pathlib import Path

runs = json.loads(Path(__file__).with_name("examples_before_after.json").read_text())["examples"]
for i, label in enumerate(("before", "after")):
    n = sum(r[i]["exit"] == 0 for r in runs.values())
    print(f"{label}: {n} of {len(runs)} scripts ended normally, {sum(r[i]['figures'] for r in runs.values())} figures")
print("scripts whose exit code, printed output, figure count or errors changed:", sum(b != a for b, a in runs.values()))
