"""The bug report an agent is given: the reporter's own words when they exist, otherwise a model-written one.

    python -m trial.describe CODEBASE [--model claude-opus-5-6] [--jobs 2] [--only TASK_ID[,..]] [--limit N]
                                      [--attempts 3] [--redo] [--also-with-original]
    python -m trial.describe sources [CODEBASE ..]                        # which source each validated bug has now
    python -m trial.describe show TASK_ID                                 # the exact title and body an agent gets
    python -m trial.describe import FILE.jsonl --source NAME              # rows: {"task_id", "title", "body"}
    python -m trial.describe check CODEBASE                               # re-run the leak check on stored reports

Source "issue" (first choice). trial/fetch_issues.py finds the issue each fix closes in the public GH Archive and
stores its title and body word for word in trial/tasks/CODEBASE.issues.jsonl. `pick` reads that file directly. The
only changes to the text are the row's listed edits (links to the fixing pull request or commit) and, when one fix
closes several issues, a one-line separator between them. An original report that gives the fix away is kept and
marked reporter_gives_fix, never dropped: real reporters do that, and results are split by it.

Source "model:<model>/describe-v1" (only for bugs without an original report). A headless model with no tools, in a
session that does nothing else, is shown the fix diff, the changed tests and the commit message and writes the
report a user would have filed. The exact prompt is trial/prompts/describe.md. Every draft goes through
`leak_check`; a draft that leaks is rejected and the model is asked again with the reasons (up to --attempts
drafts). These reports are stored in trial/tasks/CODEBASE.descriptions.jsonl, one row per (task,
description_source). The describing model is shown the fix, so a model that works the bugs is refused as the writer
(MODELS_UNDER_TEST).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
import uuid
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import agents, envs, sandbox
from . import config as C
from .validate import latest, load_task

PROMPT_FILE = C.HERE / "prompts" / "describe.md"
VERSION = "describe-v1"
MAX_DIFF_CHARS = 40000
PREFERRED_SOURCES = ("github_issue", "model:")       # among stored rows, first match wins; "issue" comes before both
DEFAULT_WRITER = "claude-opus-5-6"
MODELS_UNDER_TEST = ("claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-2")     # never write a report

TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|[^\sA-Za-z0-9_]")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
META = re.compile(r"\b(pull request|PR ?#\d+|fix(ing)? commit|this commit|the (real|actual|upstream) fix|"
                  r"hidden tests?|held[- ]?(back|out) tests?|unit tests?|test suite|regression tests?|test cases?|"
                  r"test file|pytest)\b", re.I)
NGRAM = 8


# ---- what the describing model is shown ------------------------------------------------------------------

def diffs(task: dict) -> dict:
    clone = C.clone_dir(task["repo"])
    envs.ensure_blobs(task["repo"], task["parent_sha"])
    envs.ensure_blobs(task["repo"], task["fix_sha"])

    def diff(paths):
        if not paths:
            return ""
        return C.sh(["git", "-C", clone, "diff", "--no-renames", task["parent_sha"], task["fix_sha"], "--", *paths]).stdout

    src_paths = [s["path"] for s in task["source_files"]] + list(task.get("other_files", []))
    message = C.sh(["git", "-C", clone, "log", "-1", "--format=%s%n%n%b", task["fix_sha"]]).stdout
    message = re.sub(r"(?im)^(co-authored-by|signed-off-by|claude-session):.*$", "", message).strip()
    parent_text = ""
    for s in task["source_files"]:
        if s["status"] != "A":
            parent_text += C.sh(["git", "-C", clone, "show", f"{task['parent_sha']}:{s['path']}"], check=False).stdout
    return {"source": diff(src_paths), "tests": diff([c["path"] for c in task["test_changes"]]),
            "message": message, "parent_source_text": parent_text}


def build_prompt(task: dict, d: dict, feedback: str = "") -> str:
    def cap(text):
        return text if len(text) <= MAX_DIFF_CHARS else text[:MAX_DIFF_CHARS] + "\n[... truncated ...]\n"
    recipe = envs.Recipe(task["repo"])
    return PROMPT_FILE.read_text().format(package=recipe.PACKAGE, repo=task["repo"], feedback=feedback,
                                          commit_message=d["message"], source_diff=cap(d["source"]),
                                          test_diff=cap(d["tests"]))


# ---- leak check ------------------------------------------------------------------------------------------

def _added_removed(diff_text: str) -> tuple[list[str], list[str]]:
    added, removed = [], []
    for line in diff_text.splitlines():
        if line.startswith("+") and not line.startswith("+++"):
            added.append(line[1:])
        elif line.startswith("-") and not line.startswith("---"):
            removed.append(line[1:])
    return added, removed


def _squash(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def leak_check(report: str, task: dict, d: dict) -> list[str]:
    """Reasons this report gives the fix or the tests away. Empty list: it passes.

    1. test names: a test function, class or file name from the fix's tests appears in the report
    2. fixed code: an added source line of the fix (15+ characters, not also a removed line) appears verbatim
    3. fixed code, reworded spacing: an 8-token run of an added source line appears in the report, unless the
       same run is in the removed lines (old code a user could quote) or in the tests' added lines (the public
       calls a reproduction needs)
    4. new names: an identifier the fix introduces (absent from the unfixed files it touches) appears in the
       report, unless the tests use it too (then a user-facing report needs it)
    5. where: a changed source file's path or file name, or a "line N" reference
    6. meta: talk of tests, the fixing commit or a pull request
    """
    reasons = []
    src_added, src_removed = _added_removed(d["source"])
    test_added, _ = _added_removed(d["tests"])
    squashed = _squash(report)

    names = set()
    for change in task["test_changes"]:
        names.add(Path(change["path"]).name)
        if Path(change["path"]).stem.startswith("test_") or Path(change["path"]).stem.endswith("_test"):
            names.add(Path(change["path"]).stem)
    for nodeid in task.get("fail_to_pass", []) + task.get("pass_to_pass", [])[:2000]:
        for part in nodeid.split("::")[1:]:
            names.add(part.split("[", 1)[0])
    for pair in re.findall(r"^\s*(?:async\s+)?def\s+(test\w*)|^\s*class\s+(Test\w*)", "\n".join(test_added), re.M):
        names |= {n for n in pair if n}
    for name in sorted(n for n in names if len(n) >= 6):
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(name) + r"(?![A-Za-z0-9_])", report):
            reasons.append(f"test name in report: {name}")

    removed_set = {_squash(x) for x in src_removed}
    for line in src_added:
        s = _squash(line)
        if len(s) >= 15 and s not in removed_set and not s.startswith("#") and s in squashed:
            reasons.append(f"added source line quoted verbatim: {s[:80]}")

    def grams(lines):
        out = set()
        for line in lines:
            toks = TOKEN.findall(line)
            for i in range(len(toks) - NGRAM + 1):
                g = tuple(toks[i:i + NGRAM])
                if sum(bool(IDENT.fullmatch(t)) for t in g) >= 3:
                    out.add(g)
        return out

    allowed = grams(src_removed) | grams(test_added)
    report_grams = grams(report.splitlines())
    for g in sorted(grams(src_added) - allowed):
        if g in report_grams:
            reasons.append("run of 8 tokens shared with an added source line: " + " ".join(g)[:80])
            break

    parent_idents = set(IDENT.findall(d["parent_source_text"])) | set(IDENT.findall("\n".join(src_removed)))
    test_idents = set(IDENT.findall("\n".join(test_added)))
    new_idents = {i for i in IDENT.findall("\n".join(src_added)) if len(i) >= 5} - parent_idents - test_idents
    for ident in sorted(new_idents):
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(ident) + r"(?![A-Za-z0-9_])", report):
            reasons.append(f"name introduced by the fix (and not needed by the tests) in report: {ident}")

    for s in task["source_files"]:
        base = Path(s["path"]).name
        if s["path"] in report or (base != "__init__.py" and re.search(r"(?<![A-Za-z0-9_])" + re.escape(base), report)):
            reasons.append(f"changed source file named: {s['path']}")
    if re.search(r"\blines? \d+\b", report, re.I):
        reasons.append("line-number reference")
    m = META.search(report)
    if m:
        reasons.append(f"mentions tests, a commit or a pull request: {m.group(0)!r}")
    return reasons


# ---- one task --------------------------------------------------------------------------------------------

def parse_answer(text: str) -> tuple[str, str, str]:
    """(kind, title, body); kind is "report", "not_a_bug_report" or "unparsable"."""
    text = (text or "").strip()
    m = re.match(r"^NOT_A_BUG_REPORT:\s*(.+)$", text, re.S)
    if m:
        return "not_a_bug_report", "", m.group(1).strip()[:500]
    m = re.search(r"^TITLE:\s*(.+?)\s*\nBODY:\s*\n(.*)$", text, re.S | re.M)
    if not m or len(m.group(2).strip()) < 80:
        return "unparsable", "", text[:500]
    return "report", m.group(1).strip(), m.group(2).strip()


def describe_one(task_id: str, model: str, attempts: int) -> dict:
    task = load_task(task_id)
    d = diffs(task)
    source = f"model:{model}/{VERSION}"
    out_dir = C.DESCRIBE / task_id / re.sub(r"[^A-Za-z0-9_.-]", "_", source)
    row = {"task_id": task_id, "repo": task["repo"], "description_source": source, "describer_model": model,
           "prompt_file": "trial/prompts/describe.md", "prompt_sha256": hashlib.sha256(PROMPT_FILE.read_bytes()).hexdigest()[:16],
           "status": "error", "title": "", "body": "", "attempts": 0, "rejected_drafts": [], "cost_usd": 0.0,
           "seconds": 0.0, "at": C.now()}
    feedback = ""
    for n in range(1, attempts + 1):
        row["attempts"] = n
        work = sandbox.new_workdir(f"d-{task_id}-{uuid.uuid4().hex[:6]}")
        try:
            sandbox.chown_tree(work, C.AGENT_USER)
            r = agents.run_claude(build_prompt(task, d, feedback), model=model, work=work, cwd=work / "home",
                                  out_dir=out_dir, label=f"attempt_{n}", timeout=600, tools="")
        finally:
            sandbox.remove_workdir(work)
        row["cost_usd"] = round(row["cost_usd"] + (r["cost_usd"] or 0), 6)
        row["seconds"] = round(row["seconds"] + r["seconds"], 1)
        if r["infra_error"]:
            row.update(status="infra_error", detail=f"{r['infra_error']}: {r['infra_detail']}")
            return row
        kind, title, body = parse_answer(r["final_message"])
        if kind == "not_a_bug_report":
            row.update(status="not_a_bug_report", detail=body)
            return row
        if kind == "unparsable":
            row["rejected_drafts"].append({"attempt": n, "reasons": ["answer not in the TITLE/BODY format"]})
            feedback = "Your previous answer was not in the required TITLE:/BODY: format. Follow the format exactly.\n"
            continue
        reasons = leak_check(title + "\n" + body, task, d)
        (out_dir / f"attempt_{n}.leak_check.json").write_text(json.dumps({"reasons": reasons}, indent=1))
        if not reasons:
            row.update(status="ok", title=title, body=body)
            return row
        row["rejected_drafts"].append({"attempt": n, "reasons": reasons})
        feedback = ("Your previous draft was rejected by an automatic check because it gives too much away:\n"
                    + "".join(f"- {x}\n" for x in reasons[:12])
                    + "Write the report again from the user's point of view without those things.\n")
    row["status"] = "leak_rejected"
    return row


# ---- the description store -------------------------------------------------------------------------------

def store_path(repo: str) -> Path:
    return C.TASKS / f"{C.recipe_name(repo)}.descriptions.jsonl"


def issues_path(repo: str) -> Path:
    return C.TASKS / f"{C.recipe_name(repo)}.issues.jsonl"


_FILE_CACHE: dict = {}


def _rows(path: Path) -> list[dict]:
    """A report file, re-read only when it has changed (a queue asks thousands of times). No file: no rows."""
    if not path.exists():
        return []
    st = path.stat()
    stamp = (st.st_mtime_ns, st.st_size)
    if path not in _FILE_CACHE or _FILE_CACHE[path][0] != stamp:
        _FILE_CACHE[path] = (stamp, C.read_jsonl(path))
    return _FILE_CACHE[path][1]


def _store(repo: str) -> list[dict]:
    return _rows(store_path(repo))


def apply_edits(text: str, edits: list[dict]) -> str:
    for e in edits:
        text = text.replace(e["find"], e["replace"])
    return text


RELATED = "\n\n---\nAnother report of a problem to fix here:\n\n"      # the only words of ours in an "issue" report


def original_report(task_id: str, repo: str) -> dict | None:
    """The original issue(s) this bug's fix closes, as one report: the earliest opened first."""
    rows = sorted((r for r in _rows(issues_path(repo)) if r["task_id"] == task_id), key=lambda r: r["issue"])
    if not rows:
        return None
    parts = [(apply_edits(r["title"], r["edits_title"]), apply_edits(r["body"], r["edits_body"])) for r in rows]
    body = parts[0][1] + "".join(f"{RELATED}{t}\n\n{b}" for t, b in parts[1:])
    return {"task_id": task_id, "repo": repo, "description_source": "issue", "status": "ok", "title": parts[0][0], "body": body,
            "issues": [r["issue"] for r in rows], "opened_at": rows[0]["opened_at"],
            "issue_text": "as_opened" if all(r["text_source"] == "opened_event" for r in rows) else "later_copy",
            "reporter_gives_fix": any(r["reporter_gives_fix"] for r in rows),
            "edits": sum(len(r["edits_title"]) + len(r["edits_body"]) for r in rows)}


def text_sha256(desc: dict) -> str:
    """Hash of exactly what the agent is shown, for the result row."""
    return hashlib.sha256((desc["title"] + "\n\n" + desc["body"]).encode()).hexdigest()


def pick(task_id: str, repo: str, source: str = "auto") -> dict | None:
    """The report to give an agent: an exact source if one is named, otherwise the original issue, otherwise an
    imported "github_issue", otherwise the newest model-written report. Only rows with status "ok" are eligible."""
    if source in ("auto", "issue"):
        original = original_report(task_id, repo)
        if original or source == "issue":
            return original
    rows = [r for r in _store(repo) if r["task_id"] == task_id and r["status"] == "ok"]
    if source != "auto":
        rows = [r for r in rows if r["description_source"] == source]
        return rows[-1] if rows else None
    for prefix in PREFERRED_SOURCES:
        match = [r for r in rows if r["description_source"].startswith(prefix)]
        if match:
            return match[-1]
    return rows[-1] if rows else None


def guard_held_back(repo: str) -> None:
    if C.split_of(repo) == "held_back" and not C.plan_frozen():
        raise SystemExit(f"{repo} is a held-back codebase and {C.FROZEN_MARKER.name} does not exist: "
                         "no model may be shown its bugs until the coordinator freezes the analysis plan")


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["import"]:
        ap = argparse.ArgumentParser(prog="trial.describe import")
        ap.add_argument("file")
        ap.add_argument("--source", required=True, help='a name for the source, e.g. "github_issue"')
        o = ap.parse_args(argv[1:])
        n = 0
        for r in C.read_jsonl(o.file):
            task = load_task(r["task_id"])
            reasons = leak_check(r.get("title", "") + "\n" + r["body"], task, diffs(task))
            C.append_jsonl(store_path(task["repo"]), {
                "task_id": r["task_id"], "repo": task["repo"], "description_source": o.source, "status": "ok",
                "title": r.get("title", ""), "body": r["body"], "leak_flags_not_enforced": reasons, "at": C.now()})
            n += 1
        print(f"imported {n} descriptions with source {o.source!r}")
        return 0
    if argv[:1] == ["sources"]:
        for repo in ([C.repo_of(a) for a in argv[1:]] or C.CODEBASES):
            counts: dict = {}
            for t in latest(C.TASKS / f"{C.recipe_name(repo)}.tasks.jsonl"):
                d = pick(t, repo)
                key = d["description_source"] if d else "none yet"
                counts[key] = counts.get(key, 0) + 1
            print(f"{repo:<28} validated bugs by report source: {counts}")
        return 0
    if argv[:1] == ["show"]:
        repo = next(r for r in C.CODEBASES if argv[1].startswith(r.replace("/", "__", 1) + "-"))
        d = pick(argv[1], repo)
        print(f"[{d['description_source']}] {d['title']}\n\n{d['body']}" if d else "no report")
        return 0
    if argv[:1] == ["check"]:
        repo = C.repo_of(argv[1])
        bad = 0
        for r in C.read_jsonl(store_path(repo)):
            if r["status"] == "ok":
                task = load_task(r["task_id"])
                reasons = leak_check(r["title"] + "\n" + r["body"], task, diffs(task))
                bad += bool(reasons)
                print(r["task_id"], r["description_source"], "LEAK " + "; ".join(reasons) if reasons else "clean")
        return 1 if bad else 0

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("codebase")
    ap.add_argument("--model", default=DEFAULT_WRITER, help="writer; a model under test is refused")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--only", default="", help="comma-separated task ids")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--attempts", type=int, default=3)
    ap.add_argument("--also-with-original", action="store_true", help="also write one for bugs that have an original report")
    ap.add_argument("--redo", action="store_true", help="describe again even if this source already has a row")
    o = ap.parse_args(argv)
    if o.model.startswith(MODELS_UNDER_TEST):
        ap.error(f"{o.model} is a model under test and must not write bug reports")
    repo = C.repo_of(o.codebase)
    guard_held_back(repo)
    sandbox.setup_machine(verbose=False)
    source = f"model:{o.model}/{VERSION}"
    tasks = list(latest(C.TASKS / f"{C.recipe_name(repo)}.tasks.jsonl"))
    have = {r["task_id"] for r in C.read_jsonl(store_path(repo))
            if r["description_source"] == source and r["status"] != "infra_error"}
    original = set() if o.also_with_original else {t for t in tasks if original_report(t, repo)}
    todo = [t for t in tasks if (o.redo or t not in have) and t not in original and (not o.only or t in o.only.split(","))]
    if o.limit:
        todo = todo[:o.limit]
    print(f"{repo}: {len(tasks)} validated tasks, {len(original)} with an original report, {len(todo)} to describe with {o.model}, jobs={o.jobs}", flush=True)
    t0, cost, counts = time.time(), 0.0, {}
    with ThreadPoolExecutor(max_workers=max(1, o.jobs)) as pool:
        for fut in as_completed([pool.submit(describe_one, t, o.model, o.attempts) for t in todo]):
            row = fut.result()
            C.append_jsonl(store_path(repo), row)
            cost += row["cost_usd"]
            counts[row["status"]] = counts.get(row["status"], 0) + 1
            print(f"  {row['status']:<17} {row['task_id']}  drafts {row['attempts']}  ${row['cost_usd']:.3f}  "
                  f"{row['seconds']}s  {row.get('title') or row.get('detail', '')[:90]}", flush=True)
    print(f"done in {time.time() - t0:.0f}s, ${cost:.3f}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
