"""Re-count the README's numbers from the published review log, and check that the README states what the log says.

Run from anywhere:  python examples/recount.py
Every line it prints is evidence for a claim in claims.json. No dependencies beyond Python 3.9.
"""

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
log = json.loads((ROOT / "examples" / "board_review_log.json").read_text(encoding="utf-8"))
readme = (ROOT / "README.md").read_text(encoding="utf-8")

window = [row for row in log["rows"] if row["in_window"]]
rejected = sum(1 for row in window if row["verdict"] != "approved")
tickets = {}
for row in window:
    tickets.setdefault(row["ticket"], []).append(row["verdict"])
troubled = sum(1 for verdicts in tickets.values() if any(v != "approved" for v in verdicts))
ever_rejected = sum(1 for row in log["rows"] if row["verdict"] != "approved")


def says(sentence: str) -> str:
    return "matches the log" if sentence in readme else "DOES NOT match the log"


print(f"hand-ins in the window: {len(window)}, not approved: {rejected}")
print(f"tickets in the window: {len(tickets)}, not approved at least once: {troubled}")
print(f"decisions ever recorded: {len(log['rows'])}, not approved: {ever_rejected}")
print("README headline", says(f"**{rejected} of {len(window)} hand-ins**"))
print("README ticket figure", says(f"({len(tickets)} tickets handed in; {troubled} of them were not approved at least once)"))
print("README whole-board figure", says(f"all {len(log['rows'])} decisions the board has ever recorded ({ever_rejected} not approved)"))
# The fingerprint is of the parsed content, so line endings and indentation do not change it; any ticket id,
# verdict, date or flag does.
print("log fingerprint", hashlib.sha256(json.dumps(log, sort_keys=True, ensure_ascii=True).encode()).hexdigest())
