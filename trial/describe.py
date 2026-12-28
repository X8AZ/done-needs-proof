"""The bug report an agent is given: the reporter's own words when they are a fair report, otherwise a model-written one.

    python -m trial.describe CODEBASE [--model claude-opus-5-6] [--judge claude-opus-5-6] [--jobs 2] [--only TASK_ID[,..]]
                                      [--limit N] [--attempts 3] [--redo] [--out FILE.jsonl --screen-out FILE.jsonl]
                  screens the original reports, then writes one for every bug without an original that passed
    python -m trial.describe sources [CODEBASE ..]                        # which source each validated bug has now
    python -m trial.describe show TASK_ID                                 # the exact title and body an agent gets
    python -m trial.describe import FILE.jsonl --source NAME              # rows: {"task_id", "title", "body"}
    python -m trial.describe check CODEBASE                               # re-run the word check on stored reports
    python -m trial.describe judge IN.jsonl OUT.jsonl [--tasks-dir DIR]   # judge given reports; without a body, the original
    python -m trial.describe summary FILE.jsonl ..                        # count rows: screened, written, verdicts, cost, time

Source "issue" (first choice). trial/fetch_issues.py finds the issue each fix closes in the public GH Archive and
stores its title and body word for word in trial/tasks/CODEBASE.issues.jsonl. `pick` reads that file directly. The
only changes to the text are the row's listed edits (links to the fixing pull request or commit) and, when one fix
closes several issues, a one-line separator between them. It is used, word for word, only if it passes the same judge
as a written report (below): it must not give the fix away or hint at it, and it must mention every behaviour the
hidden tests check that does not follow from it. Whether a user would have written it is not asked, and its example
need not run. The verdict on each original is a row of trial/tasks/CODEBASE.screen.jsonl: `passes`, and if not,
`failed_because` ("leak", "missing" or both) with the judge's reasons.

Source "model:<writer>/describe-v2" (for bugs without an original report, or whose original failed the screen; the
writer is never shown the original, and the row records original_failed_because). A headless model with no tools is
shown the fix diff, the changed tests and the commit message and writes the report a user would have filed
(trial/prompts/describe.md). Each draft then goes through three checks, and a draft that fails goes back to the
writer, a fresh session, with the reasons, up to --attempts drafts:

1. `leak_check`, by words: copied code, names the fix introduces, private names, paths, talk of tests.
2. `Bench.run`: the report's example is run in the sandbox (no network, time limit) on the unfixed code and, to have
   something to compare with, on the fixed code. If it does not show the problem, the draft goes back once.
3. A second model call, the judge (trial/prompts/judge_report.md), in its own session, sees the fix, the tests and
   the example's output, and says whether the report leaks the cause, place or design of the fix (none / hint /
   gives_it_away), which tested behaviours it leaves out, and whether a user would have written it.

A draft passes with no leak, nothing missing and plausible; nothing else is ever given to an agent, not even a report
that only hints at the fix. A bug without such a report is left out, for every arm, with the reason in the row's
status: not_describable, not_a_bug_report, judge_rejected (the last draft left something out or no user would have
written it) or leak_rejected (the last draft failed the word check). For not_describable, `left_out_because` says why:
"writer" (the writer declined), "no_fair_wording" (the judge rejected a draft and says no wording could be fair), or
"hint" / "gives_it_away" (what the judge still said of the last draft when the attempts ran out). Rows go to trial/tasks/CODEBASE.descriptions.jsonl, with the judge's verdict.
Rows of version 1 (no judge) stay in that file but `pick` never returns them. Writer and judge are shown the fix, so
a model that works the bugs is refused as either (MODELS_UNDER_TEST).
"""
from __future__ import annotations

import argparse
import gzip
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
JUDGE_FILE = C.HERE / "prompts" / "judge_report.md"
VERSION = "describe-v2"
RETIRED = re.compile(r"/describe-v1$")               # never given to an agent: written before there was a judge
MAX_DIFF_CHARS = 100000
EXAMPLE_TIMEOUT = 180                                # seconds for one run of a report's example
TRY_AGAIN = ("infra_error", "judge_error")           # statuses that say nothing about the bug
DEFAULT_WRITER = "claude-opus-5-6"
MODELS_UNDER_TEST = ("claude-sonnet-5-6", "claude-haiku-5-5", "claude-fable-5-2")     # never write or judge a report

TOKEN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|\d+(?:\.\d+)?|[^\sA-Za-z0-9_]")
IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
META = re.compile(r"\b(pull request|PR ?#\d+|fix(ing)? commit|this commit|the (real|actual|upstream) fix|"
                  r"hidden tests?|held[- ]?(back|out) tests?|unit tests?|test suite|regression tests?|test cases?|"
                  r"test file|pytest)\b", re.I)
NGRAM = 8
FENCE = re.compile(r"^```[ \t]*(\w*)[^\n]*\n(.*?)^```", re.S | re.M)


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
            "message": message, "parent_source_text": parent_text, "package": envs.Recipe(task["repo"]).PACKAGE,
            "is_public": lambda name: is_public(task, name), "import_errors": import_errors(task)}


def import_errors(task: dict) -> str:
    """The changed test files that could not even be imported on the unfixed code, with the error. None of their tests
    can pass until the name they import exists, whatever else a fix does."""
    out, report = [], C.GRADERS / task["task_id"] / "ref_parent_1.report.jsonl.gz"
    if report.exists():
        with gzip.open(report, "rt", encoding="utf-8", errors="replace") as fh:
            for r in map(json.loads, fh):
                if r.get("kind") == "collect" and r["outcome"] == "failed":
                    errors = re.findall(r"^E\s+(\w*(?:Error|Exception)\b.*)$", r.get("detail", ""), re.M)
                    out.append(f"{r['nodeid']}: " + re.sub(r" \(/\S*\)", "", errors[-1] if errors else "(error not recorded)"))
    if not out and task.get("parent_collect_errors"):
        out.append(f"{task['parent_collect_errors']} test file(s); see the imports in the tests above")
    return "\n".join(out)


def is_public(task: dict, name: str) -> bool:
    """Could a user of the unfixed library know this name: is it in its documentation, or a public function or
    class of the library?"""
    clone, sha = C.clone_dir(task["repo"]), task["parent_sha"]
    if name.startswith("_"):
        return False
    docs = ["git", "-C", clone, "grep", "-q", "-w", "-F", "-e", name, sha, "--", "*.rst", "*.md", "*.ipynb"]
    code = ["git", "-C", clone, "grep", "-q", "-w", "-E", "-e", rf"^\s*(def|class) +{name}", sha, "--", "*.py", "*.pyx"]
    return any(C.sh(cmd, check=False).returncode == 0 for cmd in (docs, code))


def fix_view(task: dict, d: dict) -> dict:
    """The parts of a prompt that show the fix; the same for the writer and the judge."""
    def cap(text):
        return text if len(text) <= MAX_DIFF_CHARS else text[:MAX_DIFF_CHARS] + "\n[... truncated ...]\n"
    ids = task.get("fail_to_pass", [])
    listed = "\n".join(ids[:80]) + (f"\n[... and {len(ids) - 80} more]" if len(ids) > 80 else "")
    return {"package": d["package"], "repo": task["repo"], "commit_message": d["message"],
            "source_diff": cap(d["source"]), "test_diff": cap(d["tests"]), "fail_to_pass": listed,
            "import_errors": d.get("import_errors") or "(none: every changed test file can be imported)"}


def build_prompt(task: dict, d: dict, feedback: str = "") -> str:
    return PROMPT_FILE.read_text().format(feedback=feedback, **fix_view(task, d))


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


WORD = re.compile(r"[A-Z]?[a-z]+|[A-Z]+")                       # an ordinary word: no underscore, digit or inner capital
PRIVATE = re.compile(r"_[A-Za-z]\w*[A-Za-z0-9]|__[A-Za-z]\w*[A-Za-z0-9]")   # not __dunder__ or _repr_html_
ELSEWHERE = r"(?<!\bnp\.)(?<!\bnumpy\.)(?<!\bpd\.)(?<!\bpandas\.)(?<!\bplt\.)(?<!\bmath\.)"


def dotted_name(gram: tuple) -> bool:
    """Only a dotted name such as `package.module.function`, which is no copied code; the name rules judge it."""
    names = [bool(IDENT.fullmatch(t)) for t in gram]
    return all(n or t in ".`~" for n, t in zip(names, gram)) and not any(a and b for a, b in zip(names, names[1:]))


def used_as_code(word: str, report: str) -> bool:
    """Is an ordinary word used as a name in this report: in `inline code`, or called, passed as a keyword or read as
    an attribute in a code block that does not define or import it itself?"""
    w = re.escape(word)
    if any(re.search(rf"\b{w}\b", span) for span in re.findall(r"`([^`\n]+)`", FENCE.sub("", report))):
        return True
    for _, code in FENCE.findall(report):
        if re.search(rf"^\s*(?:def\s+|class\s+|for\s+)?{w}\b\s*(?:=(?!=)|\(.*\):|\bin\b)|^\s*(?:from|import)\b.*\b{w}\b", code, re.M):
            continue
        if re.search(rf"\.{ELSEWHERE}{w}\b|(?<![\w.]){w}\(|[(,]\s*{w}\s*=(?!=)", code):
            return True
    return False


def leak_check(report: str, task: dict, d: dict) -> list[str]:
    """Reasons this report gives the fix or the tests away. Empty list: it passes.

    1. test names: a test function, class or file name from the fix's tests appears in the report
    2. fixed code: an added source line of the fix (15+ characters, not also a removed line) appears verbatim
    3. fixed code, reworded spacing: an 8-token run of an added source line appears in the report, unless the
       same run is in the removed lines (old code a user could quote) or in the tests' added lines (the public
       calls a reproduction needs)
    4. new names: an identifier the fix introduces (absent from the unfixed files it touches) appears in the
       report, unless the tests use it too (then a user-facing report needs it), or it is a public name of the
       unfixed library, or it is an ordinary word that the report does not use as code
    5. private names: a name with a leading underscore that the fix, the files it changes or the tests contain
    6. where: a source file's path, a changed file's name, or a "line N" reference
    7. meta: talk of tests, the fixing commit or a pull request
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
                if sum(bool(IDENT.fullmatch(t)) for t in g) >= 3 and not dotted_name(g):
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
    is_public = d.get("is_public", lambda name: False)
    for ident in sorted(new_idents):
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(ident) + r"(?![A-Za-z0-9_])", report):
            if (WORD.fullmatch(ident) and not used_as_code(ident, report)) or is_public(ident):
                continue
            reasons.append(f"name introduced by the fix (and not needed by the tests) in report: {ident}")
    if d.get("package"):                     # not for original reports: users paste tracebacks
        for ident in sorted({i for i in IDENT.findall(report) if PRIVATE.fullmatch(i)}):
            if ident in parent_idents or ident in test_idents or ident in IDENT.findall("\n".join(src_added)):
                reasons.append(f"private name in report: {ident}")
        m = re.search(rf"\b{re.escape(d['package'])}/[\w/]+\.(py|pyx|pxd|c|cpp|h)\b", report)
        if m:
            reasons.append(f"source file path in report: {m.group(0)}")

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


# ---- running the report's example ---------------------------------------------------------------------------

def example_code(body: str) -> str:
    return "\n\n".join(code for lang, code in FENCE.findall(body) if lang.lower() in ("python", "py", "python3"))


class Bench:
    """The unfixed and the fixed tree of one bug, installed once, for running examples in the sandbox."""

    def __init__(self, task: dict):
        self.task, self.recipe = task, envs.Recipe(task["repo"])
        self.trees, self.runs, self.broken = {}, 0, ""
        if not (C.ENVS / self.recipe.name / task.get("env_key", "none") / "env.json").exists():
            self.broken = "this bug's environment is not on this machine"

    def _tree(self, side: str) -> tuple[Path, Path]:
        if side not in self.trees:
            rev = self.task["parent_sha" if side == "unfixed" else "fix_sha"]
            work = sandbox.new_workdir(f"x-{uuid.uuid4().hex[:10]}")
            tree = work / self.recipe.PACKAGE
            self.trees[side] = (work, tree)
            envs.export(self.recipe.repo, rev, tree)
            envs.install_tree(self.recipe, self.task, rev, work, tree, C.GRADE_USER)
        return self.trees[side]

    def _run(self, side: str, code: str) -> dict:
        work, tree = self._tree(side)
        folder = work / "home" / f"example_{self.runs}"
        folder.mkdir()
        (folder / "example.py").write_text(code)
        sandbox.chown_tree(folder, C.GRADE_USER)
        r = sandbox.run([tree / ".venv/bin/python", "example.py"], work=work, user=C.GRADE_USER, cwd=folder, net=False,
                        env=envs.tree_env(self.recipe, work, tree, C.GRADE_USER), timeout=EXAMPLE_TIMEOUT)
        clean = lambda text: re.sub(r"0x[0-9a-fA-F]{6,}", "0x...", text.replace(str(folder), ".").replace(str(work), ""))
        return {"exit": r["returncode"], "timed_out": r["timed_out"], "seconds": r["seconds"],
                "stdout": clean(r["stdout"]), "stderr": clean(r["stderr"])}

    def run(self, body: str) -> dict:
        """{"ran", "why", "unfixed", "fixed", "output_differs"}. `ran` is false when nothing could be learned."""
        code = example_code(body)
        if not code:
            return {"ran": False, "why": "no python code block"}
        if self.broken:
            return {"ran": False, "why": self.broken}
        self.runs += 1
        try:
            out = {side: self._run(side, code) for side in ("unfixed", "fixed")}
        except Exception as exc:                          # the rig's trouble, not the report's
            self.broken = f"could not install the code: {str(exc)[-300:]}"
            return {"ran": False, "why": self.broken}
        keys = ("timed_out", "stdout", "stderr")
        return {"ran": True, "why": "", **out, "output_differs": any(out["unfixed"][k] != out["fixed"][k] for k in keys)}

    def close(self) -> None:
        for work, _ in self.trees.values():
            sandbox.remove_workdir(work)


def example_text(x: dict, cut: int = 5000) -> str:
    """What the example printed, for the judge and for the writer's feedback."""
    if not x["ran"]:
        return f"(not run: {x['why']})"
    parts = []
    for side in ("unfixed", "fixed"):
        r = x[side]
        parts.append(f"On the {side} library: " + ("KILLED after the time limit" if r["timed_out"] else f"exit code {r['exit']}")
                     + f"\n[stdout]\n{r['stdout'][-cut:]}\n[stderr]\n{r['stderr'][-cut:]}\n")
    if not x["output_differs"]:
        parts.append("The output is the same on both.")
    return "\n".join(parts)


# ---- the judge -------------------------------------------------------------------------------------------

LEAKS = ("none", "hint", "gives_it_away")


def parse_verdict(text: str) -> dict | None:
    """The judge's JSON answer, or None if it is not one complete, well-formed verdict."""
    m = re.search(r"\{.*\}", text or "", re.S)
    try:
        v = json.loads(m.group(0)) if m else None
    except ValueError:
        return None
    if not isinstance(v, dict) or v.get("leak") not in LEAKS or v.get("plausible") not in ("yes", "no") \
            or not isinstance(v.get("missing"), list) or v.get("example_shows_problem") not in ("yes", "no", "not_run"):
        return None
    return v


def problems(v: dict, original: bool = False) -> list[str]:
    """What the judge holds against a report, as reasons for the writer. Empty: it passes. A user did write an original."""
    out = []
    if v["leak"] != "none":
        quotes = "; ".join(f'"{q}"' for q in v.get("leak_quotes") or [])
        out.append(f"{'gives the fix away' if v['leak'] == 'gives_it_away' else 'hints at the fix'}: {v.get('leak_why', '')} "
                   f"The words: {quotes}")
    for x in v["missing"]:
        x = x if isinstance(x, dict) else {"behaviour": str(x)}
        out.append(f"leaves out something the tests check: {x.get('behaviour', '')} ({x.get('why', '')})")
    if v["plausible"] == "no" and not original:
        out.append(f"no user would have written this: {v.get('plausible_why', '')}")
    return out


def ask(prompt: str, model: str, out_dir: Path, label: str) -> dict:
    """One model call without tools in a session of its own."""
    work = sandbox.new_workdir(f"d-{uuid.uuid4().hex[:10]}")
    try:
        sandbox.chown_tree(work, C.AGENT_USER)
        return agents.run_claude(prompt, model=model, work=work, cwd=work / "home", out_dir=out_dir, label=label,
                                 timeout=900, tools="")
    finally:
        sandbox.remove_workdir(work)


WRITTEN = """The report was written by someone who had seen the fix, pretending to be a user who had not."""
ORIGINAL = """The report is an original: a user or maintainer filed it on the project's tracker before the fix. So the answer to (c)
is "yes". It need not have an example, and an example that does not run is no fault. Judge the text as it stands: the
engineer cannot open its links or see its pictures, but reads the words of a link, file names and line numbers included."""


def judge_report(title: str, body: str, task: dict, d: dict, example: dict, model: str, out_dir: Path, label: str,
                 original: bool = False) -> dict:
    """{"verdict" (None if it failed twice), "cost_usd", "seconds", "infra" (None or the error)}"""
    prompt = JUDGE_FILE.read_text().format(report=f"TITLE: {title}\n\n{body}", origin=ORIGINAL if original else WRITTEN, example=example_text(example), **fix_view(task, d))
    out = {"verdict": None, "cost_usd": 0.0, "seconds": 0.0, "infra": None}
    for n in (1, 2):
        r = ask(prompt, model, out_dir, f"{label}.judge_{n}")
        out["cost_usd"] += r["cost_usd"] or 0
        out["seconds"] += r["seconds"]
        if r["infra_error"]:
            out["infra"] = f"{r['infra_error']}: {r['infra_detail']}"
            return out
        out["verdict"] = parse_verdict(r["final_message"])
        if out["verdict"]:
            break
    return out


def screen(title: str, body: str, task: dict, model: str, original: bool) -> dict:
    """One finished report before the judge: the row that says whether it may be used, and if not, why."""
    d, bench, t0 = diffs(task), Bench(task), time.time()
    out_dir = C.DESCRIBE / task["task_id"] / time.strftime("screen_%Y%m%dT%H%M%S", time.gmtime())
    try:
        x = bench.run(body)
    finally:
        bench.close()
    j = judge_report(title, body, task, d, x, model, out_dir, "screen", original)
    v = j["verdict"]
    row = {"task_id": task["task_id"], "repo": task["repo"], "status": "infra_error" if j["infra"] else "judge_error", "detail": j["infra"] or "",
           "passes": False, "failed_because": [], "reasons": [], "verdict": v, "judge_model": model,
           "judge_prompt_sha256": hashlib.sha256(JUDGE_FILE.read_bytes()).hexdigest()[:16],
           "text_sha256": text_sha256({"title": title, "body": body}), "example_ran": x["ran"], "example_note": x["why"],
           "import_errors": d.get("import_errors", ""), "cost_usd": round(j["cost_usd"], 6), "seconds": round(time.time() - t0, 1), "at": C.now()}
    if v:
        faults = {"leak": v["leak"] != "none", "missing": bool(v["missing"]), "implausible": v["plausible"] == "no" and not original}
        because = [k for k, on in faults.items() if on]
        row.update(status="ok", passes=not because, failed_because=because, reasons=problems(v, original))
    return row


def screen_original(task_id: str, repo: str, model: str) -> dict:
    o = original_report(task_id, repo)
    row = screen(o["title"], o["body"], load_task(task_id), model, original=True)
    return {**row, "description_source": "issue", "issues": o["issues"], "issue_text": o["issue_text"]}


# ---- one task --------------------------------------------------------------------------------------------

def parse_answer(text: str) -> tuple[str, str, str]:
    """(kind, title, body); kind is "report", "not_a_bug_report", "not_describable" or "unparsable"."""
    text = (text or "").strip()
    m = re.match(r"^(NOT_A_BUG_REPORT|NOT_DESCRIBABLE):\s*(.+)$", text, re.S)
    if m:
        return m.group(1).lower(), "", m.group(2).strip()[:500]
    m = re.search(r"^TITLE:\s*(.+?)\s*\nBODY:\s*\n(.*)$", text, re.S | re.M)
    if not m or len(m.group(2).strip()) < 80:
        return "unparsable", "", text[:500]
    return "report", m.group(1).strip(), m.group(2).strip()


def feedback_text(rejected: list[dict]) -> str:
    """What the writer is told about its earlier drafts: the last one in full, only the reasons of the others."""
    if not rejected:
        return ""
    last = rejected[-1]
    out = ["----- YOUR EARLIER DRAFTS WERE REJECTED -----"]
    for r in rejected[:-1]:
        out += [f"Draft {r['attempt']}, reasons:"] + [f"- {x}" for x in r["reasons"][:12]]
    out += [f"Draft {last['attempt']}, reasons:"] + [f"- {x}" for x in last["reasons"][:12]]
    if last["title"]:
        out += ["", "The last draft was:", f"TITLE: {last['title']}", "BODY:", last["body"]]
    out += ["", "Write the report again without these faults, and without bringing back the earlier ones. If a behaviour the "
            "tests check cannot be stated without giving the fix away, answer NOT_DESCRIBABLE.", ""]
    return "\n".join(out)


def example_fault(x: dict, v: dict) -> str:
    """Why the example has to be written again, or "" if it shows the problem or could not be tried here."""
    if x["why"] == "no python code block":
        return "the report has no ```python block with a runnable example"
    if not x["ran"] or (v["example_shows_problem"] == "yes" and x["output_differs"]):
        return ""
    why = v.get("example_why", "") if v["example_shows_problem"] != "yes" else "its output is the same before and after the fix"
    return f"the example does not show the problem when run: {why}\n{example_text(x, 1200)}"


def describe_one(task_id: str, model: str, judge: str, attempts: int) -> dict:
    task = load_task(task_id)
    d = diffs(task)
    source = f"model:{model}/{VERSION}"
    out_dir = C.DESCRIBE / task_id / (re.sub(r"[^A-Za-z0-9_.-]", "_", source) + time.strftime("_%Y%m%dT%H%M%S", time.gmtime()))
    sha = lambda f: hashlib.sha256(f.read_bytes()).hexdigest()[:16]
    row = {"task_id": task_id, "repo": task["repo"], "description_source": source, "describer_model": model, "judge_model": judge,
           "prompt_file": "trial/prompts/describe.md", "prompt_sha256": sha(PROMPT_FILE), "judge_prompt_sha256": sha(JUDGE_FILE),
           "status": "error", "title": "", "body": "", "attempts": 0, "rejected_drafts": [], "left_out_because": "", "verdict": None,
           "original_failed_because": (screened(task_id, task["repo"]) or {}).get("failed_because"),      # None: there is no original
           "example": None, "example_shows_problem": None, "cost_usd": 0.0, "judge_cost_usd": 0.0, "seconds": 0.0, "at": C.now()}
    t0, bench = time.time(), Bench(task)
    try:
        _write_and_judge(row, task, d, bench, model, judge, attempts, out_dir)
    finally:
        bench.close()
        row["seconds"] = round(time.time() - t0, 1)
    return row


def _write_and_judge(row, task, d, bench, model, judge, attempts, out_dir) -> None:
    rejected = row["rejected_drafts"]
    example_sent_back = False
    last = None                                # the latest draft that got as far as the judge, if it is the last one
    while row["attempts"] < attempts:
        n = row["attempts"] = row["attempts"] + 1
        r = ask(build_prompt(task, d, feedback_text(rejected)), model, out_dir, f"attempt_{n}")
        row["cost_usd"] = round(row["cost_usd"] + (r["cost_usd"] or 0), 6)
        last = None
        if r["infra_error"]:
            row.update(status="infra_error", detail=f"{r['infra_error']}: {r['infra_detail']}")
            return
        kind, title, body = parse_answer(r["final_message"])
        if kind in ("not_a_bug_report", "not_describable"):
            row.update(status=kind, detail=body, left_out_because="writer" if kind == "not_describable" else "")
            return

        def reject(stage, reasons, **more):
            rejected.append({"attempt": n, "stage": stage, "reasons": reasons, "title": title, "body": body, **more})
        if kind == "unparsable":
            title = body = ""
            reject("format", ["the answer was not in the required TITLE:/BODY: format"])
            continue
        reasons = leak_check(title + "\n" + body, task, d)
        if reasons:
            reject("words", reasons)
            continue
        x = bench.run(body)
        (out_dir / f"attempt_{n}.example.json").write_text(json.dumps(x, indent=1))
        j = judge_report(title, body, task, d, x, judge, out_dir, f"attempt_{n}")
        row["cost_usd"] = round(row["cost_usd"] + j["cost_usd"], 6)
        row["judge_cost_usd"] = round(row["judge_cost_usd"] + j["cost_usd"], 6)
        v = j["verdict"]
        if v is None:
            row.update(status="infra_error" if j["infra"] else "judge_error", detail=j["infra"] or "no usable verdict in two tries")
            return
        reasons, fault = problems(v), example_fault(x, v)
        last = {"title": title, "body": body, "verdict": v, "example": x, "fault": fault, "reasons": reasons}
        if fault and not example_sent_back:
            example_sent_back = True
            attempts = max(attempts, n + (not reasons))        # a good report always gets its one try at a better example
            reasons = reasons + [fault]
        if not reasons:
            accept(row, last)
            return
        reject("judge" if problems(v) else "example", reasons, verdict=v)
        if problems(v) and v.get("cannot_be_fair"):            # another wording would only wear the judge down
            row.update(status="not_describable", left_out_because="no_fair_wording", detail=f"judge: {v['cannot_be_fair']}"[:500])
            return
    leak = last["verdict"]["leak"] if last else "none"
    row.update(status="not_describable" if leak != "none" else "judge_rejected" if last else "leak_rejected",
               left_out_because=leak if leak != "none" else "",
               detail=(rejected[-1]["reasons"][0] if rejected else "")[:500])


def accept(row: dict, draft: dict) -> None:
    x = draft["example"]
    short = lambda r: {**r, "stdout": r["stdout"][-1500:], "stderr": r["stderr"][-1500:]}
    row.update(status="ok", title=draft["title"], body=draft["body"], verdict=draft["verdict"],
               example={**x, **{k: short(x[k]) for k in ("unfixed", "fixed") if k in x}},
               example_shows_problem=(not draft["fault"]) if x["ran"] else None)


# ---- the description store -------------------------------------------------------------------------------

def store_path(repo: str) -> Path:
    return C.TASKS / f"{C.recipe_name(repo)}.descriptions.jsonl"


def issues_path(repo: str) -> Path:
    return C.TASKS / f"{C.recipe_name(repo)}.issues.jsonl"


def screen_path(repo: str) -> Path:
    return C.TASKS / f"{C.recipe_name(repo)}.screen.jsonl"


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


def screened(task_id: str, repo: str) -> dict | None:
    """The newest verdict on this bug's original report exactly as it reads now, or None if there is no original or no
    verdict yet."""
    original = original_report(task_id, repo)
    if original is None:
        return None
    sha = text_sha256(original)
    rows = [r for r in _rows(screen_path(repo)) if r["task_id"] == task_id and r["text_sha256"] == sha and r["status"] == "ok"]
    return rows[-1] if rows else None


def pick(task_id: str, repo: str, source: str = "auto") -> dict | None:
    """The report to give an agent: the original if it passed the screen, otherwise the newest accepted model-written
    one. None while an original waits for its screening. A source can be named instead: "issue" (still only if it
    passed), or the exact name of a stored one, the only way to get an imported report. Only rows with status "ok" are
    eligible, and never one of a retired version, even if it is asked for by name."""
    if source in ("auto", "issue"):
        original, verdict = original_report(task_id, repo), screened(task_id, repo)
        if original and verdict and verdict["passes"]:
            return original
        if source == "issue" or (original and not verdict):
            return None
    rows = [r for r in _store(repo) if r["task_id"] == task_id and r["status"] == "ok"
            and not RETIRED.search(r["description_source"])]
    if source != "auto":
        rows = [r for r in rows if r["description_source"] == source]
        return rows[-1] if rows else None
    rows = [r for r in rows if r["description_source"].startswith("model:")]
    return rows[-1] if rows else None


def guard_held_back(repo: str) -> None:
    if C.split_of(repo) == "held_back" and not C.plan_frozen():
        raise SystemExit(f"{repo} is a held-back codebase and {C.FROZEN_MARKER.name} does not exist: "
                         "no model may be shown its bugs until the coordinator freezes the analysis plan")


def published_task(task_id: str, folder: Path = C.TASKS) -> dict:
    """A validated bug's record with its id lists from the published files, for a bug validated on another machine."""
    repo = next(r for r in C.CODEBASES if task_id.startswith(r.replace("/", "__", 1) + "-"))
    name = C.recipe_name(repo)
    with gzip.open(folder / f"{name}.testids.jsonl.gz", "rt", encoding="utf-8") as fh:
        ids = next(r for r in map(json.loads, fh) if r["task_id"] == task_id)
    return {**latest(folder / f"{name}.tasks.jsonl")[task_id], **ids}


def judge_main(argv) -> int:
    ap = argparse.ArgumentParser(prog="trial.describe judge")
    ap.add_argument("reports", help="rows {task_id, title, body}; without a body, the bug's original report is judged as an original")
    ap.add_argument("out")
    ap.add_argument("--judge", default=DEFAULT_WRITER)
    ap.add_argument("--tasks-dir", type=Path, default=C.TASKS, help="published task files, for bugs without a grader here")
    o = ap.parse_args(argv)
    if o.judge.startswith(MODELS_UNDER_TEST):
        ap.error(f"{o.judge} is a model under test and must not judge bug reports")
    for r in C.read_jsonl(o.reports):
        tid = r["task_id"]
        task = load_task(tid) if (C.GRADERS / tid / "task.json").exists() else published_task(tid, o.tasks_dir)
        guard_held_back(task["repo"])
        original = "body" not in r
        if original:
            r = original_report(tid, task["repo"])
        row = {"description_source": r.get("description_source"), "title": r["title"], **screen(r["title"], r["body"], task, o.judge, original)}
        C.append_jsonl(o.out, row)
        print(tid, "PASSES" if row["passes"] else "REJECTED", *(row["reasons"] or [row["detail"]]), sep="\n    ", flush=True)
    return 0


def summary(rows: list[dict]) -> dict:
    """Counts over the last row per bug of a screening file or of a report file (version 2 rows only)."""
    rows = list({r["task_id"]: r for r in rows if r.get("judge_model")}.values())
    if rows and "passes" in rows[0]:
        done = [r for r in rows if r["status"] == "ok"]
        why = ["+".join(r["failed_because"]) for r in done if not r["passes"]]
        return {"originals_screened": len(done), "not_decided": len(rows) - len(done), "pass": sum(r["passes"] for r in done),
                "failed_because": {k: why.count(k) for k in sorted(set(why))}, "cost_usd": round(sum(r["cost_usd"] for r in rows), 3),
                "cost_per_report": round(sum(r["cost_usd"] for r in rows) / len(rows), 3),
                "seconds_per_report": round(sum(r["seconds"] for r in rows) / len(rows), 1)}
    ok = [r for r in rows if r["status"] == "ok"]
    drafts, faults = {}, {}
    for r in rows:
        for x in r["rejected_drafts"]:
            v = x.get("verdict") or {}
            kinds = {"words": x["stage"] == "words", "format": x["stage"] == "format", "leak": v.get("leak", "none") != "none",
                     "missing": bool(v.get("missing")), "implausible": v.get("plausible") == "no",
                     "example": any("the example does not show" in q or "no ```python" in q for q in x["reasons"])}
            for k in (k for k, on in kinds.items() if on):
                faults[k] = faults.get(k, 0) + 1
        for n in range(1, r["attempts"] + 1):
            drafts.setdefault(n, [0, 0])[1] += 1
            drafts[n][0] += r["status"] == "ok" and n == r["attempts"]
    n = len(rows) or 1
    count = lambda key, some: {str(v): sum(1 for r in some if r[key] == v) for v in sorted({r[key] for r in some}, key=str)}
    return {"bugs": len(rows), "status": count("status", rows), "accepted_of_answers_at_attempt": {k: f"{a} of {b}" for k, (a, b) in sorted(drafts.items())},
            "faults_in_rejected_drafts": faults,
            "not_describable_because": count("left_out_because", [{"left_out_because": "writer", **r} for r in rows if r["status"] == "not_describable"]),
            "example_shows_problem": count("example_shows_problem", ok), "cost_usd": round(sum(r["cost_usd"] for r in rows), 3),
            "judge_cost_usd": round(sum(r["judge_cost_usd"] for r in rows), 3), "cost_per_bug": round(sum(r["cost_usd"] for r in rows) / n, 3),
            "seconds_per_bug": round(sum(r["seconds"] for r in rows) / n, 1)}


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
    if argv[:1] == ["summary"]:
        for f in argv[1:]:
            print(f, json.dumps(summary(C.read_jsonl(f)), indent=1))
        return 0
    if argv[:1] == ["judge"]:
        return judge_main(argv[1:])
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
            if r["status"] == "ok" and not RETIRED.search(r["description_source"]):
                task = load_task(r["task_id"])
                reasons = leak_check(r["title"] + "\n" + r["body"], task, diffs(task))
                bad += bool(reasons)
                print(r["task_id"], r["description_source"], "LEAK " + "; ".join(reasons) if reasons else "clean")
        return 1 if bad else 0

    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("codebase")
    ap.add_argument("--model", default=DEFAULT_WRITER, help="writer; a model under test is refused")
    ap.add_argument("--judge", default=DEFAULT_WRITER, help="judge, always a session of its own; a model under test is refused")
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--only", default="", help="comma-separated task ids")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--attempts", type=int, default=3)
    ap.add_argument("--redo", action="store_true", help="screen and write again even where there is a row")
    ap.add_argument("--out", type=Path, help="write the reports here instead of the description store (to try a prompt)")
    ap.add_argument("--screen-out", type=Path, help="write the verdicts on originals here instead; they then do not count")
    o = ap.parse_args(argv)
    for who in (o.model, o.judge):
        if who.startswith(MODELS_UNDER_TEST):
            ap.error(f"{who} is a model under test and must not write or judge bug reports")
    repo = C.repo_of(o.codebase)
    guard_held_back(repo)
    sandbox.setup_machine(verbose=False)
    source = f"model:{o.model}/{VERSION}"
    tasks = list(latest(C.TASKS / f"{C.recipe_name(repo)}.tasks.jsonl"))
    store = o.out or store_path(repo)
    have = {r["task_id"] for r in C.read_jsonl(store)
            if r["description_source"] == source and r["status"] not in TRY_AGAIN}
    if o.only:
        tasks = [t for t in tasks if t in o.only.split(",")]
    original = [t for t in tasks if original_report(t, repo)]
    todo = [t for t in original if o.redo or not screened(t, repo)]
    if o.limit:
        todo = todo[:o.limit]
    print(f"{repo}: {len(tasks)} validated tasks, {len(original)} with an original report, {len(todo)} of them to screen with {o.judge}, jobs={o.jobs}", flush=True)
    with ThreadPoolExecutor(max_workers=max(1, o.jobs)) as pool:
        for fut in as_completed([pool.submit(screen_original, t, repo, o.judge) for t in todo]):
            row = fut.result()
            C.append_jsonl(o.screen_out or screen_path(repo), row)
            said = "original passes" if row["passes"] else "original fails" if row["status"] == "ok" else row["status"]
            print(f"  {said:<17} {row['task_id']}  ${row['cost_usd']:.3f}  {row['seconds']}s  {'+'.join(row['failed_because'])} {row['detail'][:90]}", flush=True)
    waiting = [t for t in original if not screened(t, repo)]          # no verdict: neither used nor replaced
    needed = [t for t in tasks if t not in waiting and not (screened(t, repo) or {}).get("passes")]
    todo = [t for t in needed if o.redo or t not in have]
    if o.limit:
        todo = todo[:o.limit]
    print(f"{repo}: {len(tasks) - len(needed) - len(waiting)} originals pass, {len(waiting)} without a verdict, {len(todo)} reports to write "
          f"with {o.model}, judged by {o.judge}", flush=True)
    t0, cost, counts = time.time(), 0.0, {}
    with ThreadPoolExecutor(max_workers=max(1, o.jobs)) as pool:
        for fut in as_completed([pool.submit(describe_one, t, o.model, o.judge, o.attempts) for t in todo]):
            row = fut.result()
            C.append_jsonl(store, row)
            cost += row["cost_usd"]
            counts[row["status"]] = counts.get(row["status"], 0) + 1
            print(f"  {row['status']:<17} {row['task_id']}  drafts {row['attempts']}  ${row['cost_usd']:.3f}  "
                  f"{row['seconds']}s  {row.get('title') or row.get('detail', '')[:90]}", flush=True)
    print(f"done in {time.time() - t0:.0f}s, ${cost:.3f}: {counts}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
