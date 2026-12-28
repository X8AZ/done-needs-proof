"""Fix the plan, the texts and the code before the first real run.

    python -m trial.watched.freeze            # writes FROZEN.json; commit it, then build the queues
    python -m trial.watched.freeze --check    # does everything still match?

run.py refuses a real model while FROZEN.json is missing or any file named in it has changed. A change after the first real run is
a deviation: say so in the results, with the reason.
"""
from __future__ import annotations

import hashlib
import json
import sys

from trial import config as C

FILE = C.HERE / "watched" / "FROZEN.json"
RIG = ["run_queue.py", "agents.py", "sandbox.py", "grading.py", "envs.py", "describe.py", "analyze.py", "prompts/task.md"]


def files() -> dict[str, str]:
    here = C.HERE / "watched"
    paths = [here / "PLAN.md", *sorted(here.glob("*.py")), *sorted((here / "texts").glob("*.md")), *[C.HERE / f for f in RIG]]
    return {str(p.relative_to(C.HERE)): hashlib.sha256(p.read_bytes()).hexdigest() for p in paths}


def why_not_frozen() -> str:
    """Empty if the plan is frozen and nothing has changed since."""
    if not FILE.exists():
        return "the plan is not frozen (python -m trial.watched.freeze, then commit FROZEN.json)"
    was, now = json.loads(FILE.read_text())["files"], files()
    changed = sorted(k for k in was.keys() | now.keys() if was.get(k) != now.get(k))
    return f"changed since the plan was frozen: {', '.join(changed)}" if changed else ""


def main(argv=None) -> int:
    if "--check" in (sys.argv[1:] if argv is None else argv):
        print(why_not_frozen() or "frozen, nothing has changed")
        return 1 if why_not_frozen() else 0
    if FILE.exists():
        raise SystemExit(f"{FILE} exists. A plan is frozen once.")
    FILE.write_text(json.dumps({"frozen_at": C.now(), "files": files()}, indent=1) + "\n")
    print(f"wrote {FILE}; commit it before the first run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
