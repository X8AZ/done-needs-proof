"""Measure what the app itself adds to a run, and write app/results/overhead.json.   python -m app.tests.overhead

Ten pull requests on a three-file repository with one claim that prints a number (so it runs twice, with its control).
Seconds are from taking the job to the posted check, as the app's own run log has them. The fake GitHub is on the same
machine, so the network to the real one is not in this number."""

import json
import os
import sqlite3
import tempfile
from datetime import datetime, timezone

from app.tests.site import ROOT, Site

BASE = {"work.py": "def f():\n    return 4\n", "show.py": "import work\nprint(work.f())\n", "claims.json": json.dumps(
    {"claims": [{"id": "A", "claim": "f is 4", "cmd": "python show.py", "expect": "4",
                 "control": {"file": "work.py", "find": "4", "replace": "5"}}]})}

with tempfile.TemporaryDirectory(prefix="done-check-overhead-") as folder:
    site = Site(folder)
    try:
        conclusions = [site.try_pull(BASE, {"notes.txt": f"{n}\n"})["conclusion"] for n in range(10)]
    finally:
        site.stop()
    with sqlite3.connect(os.path.join(folder, "data", "done-check.sqlite3")) as db:
        seconds = sorted(s for (s,) in db.execute("select seconds from runs"))
result = {"measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "conclusions": conclusions,
          "seconds_per_run": seconds, "median": (seconds[4] + seconds[5]) / 2, "worst": seconds[-1],
          "load_average": os.getloadavg(), "cpus": os.cpu_count(), "note": "shared machine, busy with other jobs"}
(ROOT / "app/results/overhead.json").write_text(json.dumps(result, indent=1) + "\n")
print(json.dumps(result, indent=1))
