"""Fix the plan, the texts and the code before the first real run.

    python -m trial.watched.freeze            # writes FROZEN.json; commit it, then build the queues
    python -m trial.watched.freeze --stamp    # adds the stamp setup, once, if it was made after the freeze; commit again
    python -m trial.watched.freeze --check    # does everything still match?

run.py refuses a real model, build.py a queue and score.py real results while FROZEN.json is missing or any file named in it has changed.
A change after the first real run is a deviation: say so in the results, with the reason (score.py --deviation).

What is fixed: the plan, every text and every program of this folder; every part of the main trial that these programs use, the
held-back list, the grading plugin and the recipes included; for the development codebases the bug reports, the task records and the test
ids; which bug is on which machine; and the stamp setup. The held-back codebases' files are left out: they may still change, and nothing here reads them.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from trial import config as C

FILE = C.HERE / "watched" / "FROZEN.json"
RIG = ["__init__.py", "agents.py", "analyze.py", "config.py", "describe.py", "envs.py", "grading.py", "machines.py", "power.py", "rebuild.py", "run_queue.py",
       "sandbox.py", "test_isolation.py", "validate.py", "prompts/task.md", "assignments.json", "recipes/__init__.py", "recipes/_base.py",
       "skill_versions/score.py", "skill_versions/stages/stage0.queue.jsonl", "skill_versions/stages/stage0.manifest.json"]
OF_A_CODEBASE = ["recipes/{}.py", "tasks/{}.descriptions.jsonl", "tasks/{}.issues.jsonl", "tasks/{}.tasks.jsonl", "tasks/{}.testids.jsonl.gz"]


def files() -> dict[str, str]:
    here = C.HERE / "watched"
    paths = [here / "PLAN.md", *sorted(here.glob("*.py")), *sorted((here / "texts").glob("*.md")), *[C.HERE / f for f in RIG],
             *[p for p in sorted((C.HERE / "sandbox_files").iterdir()) if p.is_file()]]
    paths += [C.HERE / f.format(C.recipe_name(repo)) for repo in sorted(C.CODEBASES) if repo not in C.held_back() for f in OF_A_CODEBASE]
    return {str(p.relative_to(C.HERE)): hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else "no such file" for p in paths}


def plan_sha256() -> str:
    """The frozen files as one hash. Unlike the hash of FROZEN.json it stays the same when the stamp setup is added."""
    return hashlib.sha256(json.dumps(json.loads(FILE.read_text())["files"], sort_keys=True).encode()).hexdigest() if FILE.exists() else ""


def why_not_frozen() -> str:
    """Empty if the plan is frozen and nothing has changed since."""
    if not FILE.exists():
        return "the plan is not frozen (python -m trial.watched.freeze, then commit FROZEN.json)"
    was, now = json.loads(FILE.read_text())["files"], files()
    changed = sorted(k for k in was.keys() | now.keys() if was.get(k) != now.get(k))
    return f"changed since the plan was frozen: {', '.join(changed)}" if changed else ""


def why_stamp_not_frozen(config: Path) -> str:
    """Empty if this is the stamp setup that was fixed."""
    from .seal import config_sha256
    fixed = json.loads(FILE.read_text()).get("stamp_setup") if FILE.exists() else None
    if not fixed:
        return "the stamp setup is not frozen (python -m trial.watched.freeze --stamp, then commit FROZEN.json)"
    return "" if fixed == config_sha256(config) else f"{config} is not the stamp setup that was frozen"


def main(argv=None) -> int:
    from . import seal
    argv = sys.argv[1:] if argv is None else argv
    if "--check" in argv:
        why = why_not_frozen()
        print(why or "frozen, nothing has changed")
        print(f"question 1's sealed arm: {why_stamp_not_frozen(seal.CONFIG) or 'stamp setup frozen'}" if seal.CONFIG.exists() else "no stamp setup yet")
        return 1 if why else 0
    if "--stamp" in argv:
        if why := why_not_frozen():
            raise SystemExit(why)
        data = json.loads(FILE.read_text())
        if data.get("stamp_setup"):
            raise SystemExit("the stamp setup is frozen already. That is done once.")
    else:
        if FILE.exists():
            raise SystemExit(f"{FILE} exists. A plan is frozen once.")
        data = {"frozen_at": C.now(), "files": files(), "stamp_setup": None}
    if seal.CONFIG.exists() or "--stamp" in argv:
        seal.preflight(seal.CONFIG)
        data["stamp_setup"], data["stamp_setup_frozen_at"] = seal.config_sha256(seal.CONFIG), C.now()
    FILE.write_text(json.dumps(data, indent=1) + "\n")
    print(f"wrote {FILE}; commit it before the first run")
    return 0


if __name__ == "__main__":
    sys.exit(main())
