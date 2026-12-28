"""Recount what came of the open-bug list, and check README.md against it: python examples/open_bugs/recount_results.py

Read here: every */result.json (the reviewer's verdict), */outcomes.json (each test id before and after; for the two
folders without one, the totals in result.json), */patch.diff (lines changed), candidates.jsonl (skip_reason) and
dropped_after_work.jsonl. That last file was typed from the fixing agents' final reports: it lists the bugs that were
worked on and dropped, and apart from pyscf #3755 there is no folder behind its lines.

Exit code 1 if a bug of the first list is missing or counted twice, or if a number in README.md differs.
Add --rows to print the figures for the table.
"""
import collections
import json
import pathlib
import re
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
problems = []


def lines(name):
    return [json.loads(x) for x in (HERE / name).read_text(encoding="utf-8").splitlines()]


def key(codebase, issue):
    return f"{codebase}#{issue}".lower()


def runs(folder, result):
    """Outcome counts before and after, and how many existing test ids changed or disappeared."""
    path = folder / "outcomes.json"
    before, after, moved = collections.Counter(), collections.Counter(), 0
    if not path.exists():
        for name, suite in result["suites"].items():
            if folder.name == "cclib_1955" and name == "near":  # its tests are all in "wide" as well
                continue
            before.update(suite["before"])
            after.update(suite["after"])
            moved += len(suite["test_ids_whose_outcome_changed"])
        return before, after, moved
    data = json.loads(path.read_text(encoding="utf-8"))
    for part in [data[k] for k in ("near", "wide")] if "near" in data else [data]:
        if set(part) == {"before", "after"}:
            pairs = [(part["before"].get(i), part["after"].get(i)) for i in {**part["before"], **part["after"]}]
        else:
            pairs = [tuple(v) for v in part.values()]
        before.update(b for b, _ in pairs if b)
        after.update(a for _, a in pairs if a)
        moved += sum(bool(b) and b != a for b, a in pairs)
    return before, after, moved


def changed_lines(folder):
    """Lines added and removed in source files: Python files that are not tests."""
    added = removed = 0
    source = False
    in_hunk = False
    for line in (folder / "patch.diff").read_text(encoding="utf-8").splitlines():
        if line.startswith("diff --git"):
            in_hunk = False
        elif line.startswith("@@"):
            in_hunk = True
        elif not in_hunk and line.startswith("+++ "):
            name = line[6:]
            source = name.endswith(".py") and not re.search(r"(^|/)(tests?/|test_)", name)
        elif in_hunk and source:
            added += line.startswith("+")
            removed += line.startswith("-")
    return added, removed


def cell(count):
    bad = count["failed"] + count["error"]
    return f"{count['passed']} / {bad} / {count['skipped']}"


bugs = {key(b["codebase"], b["issue"]): b for b in lines("candidates.jsonl")}
second = {key(b["codebase"], b["issue"]) for b in lines("candidates_2.jsonl")}
dropped = {key(d["codebase"], d["issue"]): d for d in lines("dropped_after_work.jsonl")}
state, folders, second_state, rows = {}, {}, {}, {}
for path in sorted(HERE.glob("*/result.json")):
    result = json.loads(path.read_text(encoding="utf-8"))
    issue = result["issue"]["id"] if isinstance(result["issue"], dict) else result["issue"]
    issue = issue.lower()
    verdict = (result.get("review") or {}).get("verdict") or "not reviewed"
    if str(result.get("status", "")).startswith("DROPPED"):
        verdict = "dropped"
    if issue in bugs:
        state[issue], folders[issue] = verdict, path.parent
    elif issue in second:
        second_state[issue] = verdict
    else:
        problems.append(f"{path.parent.name}: not in either list")

screened = {k for k, b in bugs.items() if b.get("skip_reason") and k not in state}
fixed = {k for k, v in state.items() if v != "dropped"}
if set(k for k, v in state.items() if v == "dropped") - set(dropped):
    problems.append("a dropped folder is not in dropped_after_work.jsonl")
for k in bugs:
    if (k in screened) + (k in dropped) + (k in fixed) != 1:
        problems.append(f"counted {(k in screened) + (k in dropped) + (k in fixed)} times: {k}")


def why(text):
    text = text.lower()
    if "merged pull request" in text or "already has a fix" in text or "default branch already works" in text:
        return "already fixed"
    return "open pull request" if re.search(r"an open (draft )?pull request", text) else "someone else has or offers a fix"


verdicts = collections.Counter(state[k] for k in fixed)
kept = sorted(k for k in fixed if state[k] in ("confirmed", "corrected"))
counts = {
    "on the first list": len(bugs),
    "dropped at screening": len(screened),
    "worked on": len(dropped) + len(fixed),
    "dropped after work": len(dropped),
    "fixed": len(fixed),
    "confirmed unchanged": verdicts["confirmed"],
    "corrected": verdicts["corrected"],
    "rejected": verdicts["rejected"],
    "not reviewed": verdicts["not reviewed"],
}
for name, number in counts.items():
    print(f"{name}: {number}")
print("why dropped at screening:", dict(collections.Counter(why(bugs[k]["skip_reason"]) for k in screened).most_common()))
print("why dropped after work:", dict(collections.Counter(d["kind"] for d in dropped.values()).most_common()))
print("projects with a kept fix:", len({k.split("#")[0] for k in kept}))
print("second list, folders here (another run, may still be going):", dict(collections.Counter(second_state.values())))

log = []
for k in kept:
    name = f"examples/open_bugs/{folders[k].name}/patch.diff"
    out = subprocess.run(["git", "log", "--format=%h", "--", name], cwd=HERE.parent.parent, capture_output=True, text=True)
    if out.returncode == 0 and len(out.stdout.split()) > 1:
        log.append(folders[k].name)
print("patch.diff changed after its first commit:", len(log), *log)

readme = (HERE / "README.md").read_text(encoding="utf-8")
for name, number in counts.items():
    if f"| {name} | {number} |" not in readme.lower():
        problems.append(f"README.md does not say: {name} {number}")
for k in kept:
    folder = folders[k]
    before, after, moved = runs(folder, json.loads((folder / "result.json").read_text(encoding="utf-8")))
    if moved:
        problems.append(f"{folder.name}: {moved} test ids changed outcome")
    added, removed = changed_lines(folder)
    rows[folder.name] = f"| +{added} -{removed} | {cell(before)} | {cell(after)} |"
    if "--rows" in sys.argv:
        print(folder.name, rows[folder.name])
    found = [x for x in readme.splitlines() if x.startswith("| [") and f"]({folder.name}/)" in x and rows[folder.name] in x]
    if len(found) != 1:
        problems.append(f"README.md table: {folder.name} should have {rows[folder.name]}")
table = readme.split("## The kept fixes")[-1].split("\n## ")[0]
if table.count("\n| [") != len(kept):
    problems.append("README.md table: wrong number of rows")
print("problems:", *(problems or ["none"]), sep="\n  " if problems else " ")
sys.exit(bool(problems))
