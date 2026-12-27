"""Did the gate help? Compare two exports of the board's review log: two weeks before, two weeks after.

    python gate/compare.py before.json after.json
    python gate/compare.py before.json after.json --before 2026-12-01:2026-12-15 --after 2026-12-20:2027-01-03

Each file has the format of examples/board_review_log.json. Only what the reviewer decided is counted; the gate's own log
is not read. Standard library only, Python 3.9+.
"""

from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import datetime, timedelta, timezone

TARGET = 0.20                                           # the owner's goal: under 20% of hand-ins sent back


def when(text: str) -> datetime:
    value = datetime.fromisoformat(text.replace("Z", "+00:00"))
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def load(path: str, window: str | None) -> dict:
    with open(path, encoding="utf-8-sig") as f:
        data = json.load(f)
    rows = data["rows"]
    for i, row in enumerate(rows):
        if not isinstance(row, dict) or not {"ticket", "verdict", "at"} <= set(row):
            raise ValueError(f"row {i} lacks ticket, verdict or at")
    rows = sorted(rows, key=lambda r: when(r["at"]))
    named = data.get("headline_window") or {}
    if window:
        start, end = (when(part) for part in window.rsplit(":", 1)) if window.count(":") == 1 else (None, None)
        if start is None:
            raise ValueError("a window looks like 2026-12-01:2026-12-15 (the end is not included)")
        inside = [r for r in rows if start <= when(r["at"]) < end]
        source = "given on the command line"
    elif any("in_window" in r for r in rows):
        inside = [r for r in rows if r.get("in_window")]
        start, end = (when(named[k]) if named.get(k) else None for k in ("from", "to"))
        source = "the export's own window"
    else:
        inside, start, end, source = rows, None, None, "every row in the file"
    if not inside:
        raise ValueError("no decision falls in the window")
    if not start or not end:                            # whole days from the first decision to the last
        start = when(inside[0]["at"]).replace(hour=0, minute=0, second=0, microsecond=0)
        end = when(inside[-1]["at"]).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return {"path": path, "rows": inside, "all": rows, "start": start, "end": end, "source": source,
            "days": (end - start).total_seconds() / 86400, "missing": data.get("missing_file_reports")}


def interval(k: int, n: int) -> tuple[float, float]:
    """95% Wilson interval for k out of n."""
    z, p = 1.96, k / n
    mid, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return mid - half, mid + half


def count(side: dict) -> dict:
    rows = side["rows"]
    first, approved, sent_back_ever = {}, set(), set()
    for r in side["all"]:                               # a ticket's first decision may lie before the window
        first.setdefault(r["ticket"], r)
    for r in rows:
        (approved if r["verdict"] == "approved" else sent_back_ever).add(r["ticket"])
    new = [t for t, r in first.items() if side["start"] <= when(r["at"]) < side["end"]]
    people: dict = {}
    for r in rows:
        people.setdefault(r.get("handed_in_by") or "?", []).append(r["verdict"] != "approved")
    return {"decisions": len(rows), "sent_back": sum(r["verdict"] != "approved" for r in rows), "tickets": len({r["ticket"] for r in rows}),
            "never_sent_back": len({r["ticket"] for r in rows} - sent_back_ever), "new": len(new),
            "first_time": sum(first[t]["verdict"] == "approved" for t in new), "approved": len(approved), "per_day": len(approved) / side["days"],
            "people": {k: (sum(v), len(v)) for k, v in people.items()}}


def share(k: int, n: int) -> str:
    if not n:
        return "none"
    low, high = interval(k, n)
    return f"{k} of {n} = {k / n:.0%} ({low:.0%}-{high:.0%})"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("before_file")
    ap.add_argument("after_file")
    ap.add_argument("--before", metavar="FROM:TO", help="count only these days of the first file")
    ap.add_argument("--after", metavar="FROM:TO", help="count only these days of the second file")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    sides = []
    for path, window in ((args.before_file, args.before), (args.after_file, args.after)):
        try:
            sides.append(load(path, window))
        except (OSError, ValueError, KeyError, TypeError) as exc:
            print(f"Cannot use {path}: {exc}")
            return 2
    b, a = map(count, sides)
    if args.json:
        print(json.dumps({"before": {**b, "days": sides[0]["days"]}, "after": {**a, "days": sides[1]["days"]}}, indent=1))
        return 0
    for name, s in zip(("before", "after"), sides):
        print(f"{name:<7} {s['start']:%Y-%m-%d %H:%M} to {s['end']:%Y-%m-%d %H:%M %Z}, {s['days']:g} days ({s['source']})  {s['path']}")
    lines = [("review decisions", str(b["decisions"]), str(a["decisions"])),
             ("sent back", share(b["sent_back"], b["decisions"]), share(a["sent_back"], a["decisions"])),
             ("tickets handed in", str(b["tickets"]), str(a["tickets"])),
             ("  approved at first hand-in", share(b["first_time"], b["new"]), share(a["first_time"], a["new"])),
             ("  never sent back in window", share(b["never_sent_back"], b["tickets"]), share(a["never_sent_back"], a["tickets"])),
             ("tickets approved", str(b["approved"]), str(a["approved"])), ("tickets approved per day", f"{b['per_day']:.2f}", f"{a['per_day']:.2f}"),
             ("reports of missing files", *(str(s["missing"]) if s["missing"] is not None else "not in this export" for s in sides))]
    for who in sorted({*b["people"], *a["people"]}):
        lines.append((f"  sent back, {who}", *(share(*side["people"].get(who, (0, 0))) for side in (b, a))))
    width = max(len(x[0]) for x in lines) + 2
    print(f"\n{'':<{width}}{'before':<34}after")
    for label, left, right in lines:
        print(f"{label:<{width}}{left:<34}{right}")
    print("(in brackets: 95% interval, treating decisions as independent, which hand-ins of one ticket are not)\n")

    rate = a["sent_back"] / a["decisions"]
    low, high = interval(a["sent_back"], a["decisions"])
    print(f"Target 1, under {TARGET:.0%} sent back: {'MET' if rate < TARGET else 'NOT MET'} ({rate:.0%})"
          + (", but the interval reaches 20%, so more weeks could still change this" if rate < TARGET <= high else ""))
    print(f"Target 2, no fewer tickets approved per day: {'MET' if a['per_day'] >= b['per_day'] else 'NOT MET'} ({b['per_day']:.2f} -> {a['per_day']:.2f})")
    if b["sent_back"] and rate < b["sent_back"] / b["decisions"] and a["decisions"] < b["decisions"]:
        print("Note: fewer hand-ins were made. A lower share sent back with fewer tickets approved is not a gain.")
    if abs(sides[0]["days"] - sides[1]["days"]) > 0.5:
        print("Note: the two windows are not equally long. Compare shares and per-day figures only.")
    if sides[1]["start"] < sides[0]["end"] and sides[0]["start"] < sides[1]["end"]:
        print("WARNING: the two windows overlap, so some decisions are counted on both sides.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
