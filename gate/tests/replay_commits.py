"""False alarms on real work: takes each recent commit of a repository as one agent's hand-in and asks the rules what they would object to.

    python gate/tests/replay_commits.py CLONE PYTHON N OUT.jsonl      # CLONE is checked out over and over: use a spare one

PYTHON has the project's own requirements and pytest. The claim is made up: "pytest on the test files of this commit" (all of tests/ if it has
none), so only the rules about old tests, stubs and uncovered files are tried, not those about a claim's wording. OUT gets one line per commit."""

import json
import resource
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import claim_rules  # noqa: E402
import done_gate  # noqa: E402
import oldtests  # noqa: E402


def cpu():
    return sum(resource.getrusage(resource.RUSAGE_CHILDREN)[:2]) + time.process_time()


def main(clone, python, n, out):
    root, taken = Path(clone).resolve(), 0
    for commit in done_gate.git(root, "log", "--no-merges", "--format=%H", "-400", "origin/HEAD").split():
        files = [f for f in (done_gate.git(root, "diff", "--name-only", commit + "^", commit) or "").split() if f.endswith(".py")]
        if not files or taken >= int(n):
            continue
        taken += 1
        subprocess.run(["git", "-C", str(root), "checkout", "-q", "-f", commit], check=True)
        start = {"head": done_gate.git(root, "rev-parse", commit + "^").strip(), "files": {}}
        since = done_gate.changed_between(root, start, done_gate.snapshot(root))
        past = oldtests.Past(root, start, root / "none", done_gate.git)
        tests = [f for f in files if oldtests.is_module(f, "") and (root / f).exists()]
        work = [f for f in files if claim_rules.is_work(root, f, past)]
        claim = {"id": "C-1", "claim": "It works", "cmd": ["python", "-m", "pytest", *(tests or ["tests"])], "control": {"file": (work or files)[0]}}
        message = done_gate.git(root, "log", "-1", "--format=%B", commit)
        begun, spent = time.time(), cpu()
        got = oldtests.look(root, ".", past, since, [claim], str(Path(python).absolute()), done_gate.DEFAULTS["old_tests_seconds"])
        rules = claim_rules.problems(root, root / "claims.json", [claim], "Done. " + message, since, past)
        with open(out, "a", encoding="utf-8") as f:
            f.write(json.dumps({"repository": root.name, "commit": commit, "subject": message.splitlines()[0], "tests_changed": bool(tests), "old_tests_run": got["run"], "ended": got["ended"],
                                "seconds": round(time.time() - begun, 1), "cpu_seconds": round(cpu() - spent, 1),
                                "asks_for_changed_tests": [f["what"] for f in got["found"] if f["kind"] != "unclaimed"], "other_rules": [w for _, w in rules]}) + "\n")


if __name__ == "__main__":
    main(*sys.argv[1:])
