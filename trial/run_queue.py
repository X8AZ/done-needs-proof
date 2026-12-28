"""Run a queue of (task, arm, model, repeat) rows unattended.

    python -m trial.run_queue QUEUE.jsonl RESULTS.jsonl [--jobs N] [--agent-timeout 1800] [--max-attempts 3]
                              [--artifacts DIR] [--description-source auto] [--pause-seconds 300]
    python -m trial.run_queue QUEUE.jsonl RESULTS.jsonl --status

A queue row is {"task": TASK_ID, "arm": ARM, "model": MODEL, "repeat": N}; trial/make_queue.py writes them.
One row is appended to RESULTS.jsonl for every attempt at a run. The step is resumable: start the same command
again and rows that already have a counted result are skipped.

What a run is
    1. export of the parent commit into a fresh working copy, shared environment, the arm's files
    2. the agent, in the sandbox (trial/sandbox.py), given the bug report and the folder
    3. for arms with a [review] table: a second agent of a different model re-runs the claims; it countersigns,
       or sends the work back once and then gives a final decision
    4. grading in a separate tree: the agent's files plus the fix commit's tests, the changed test files run
       with no network, outcomes compared by test id with the task's fail-to-pass and pass-to-pass sets
    5. an audit of the transcript for attempts to reach outside the sandbox

Infrastructure failures are not agent failures
    A run that ends for a reason outside the agent (rate limit, usage limit, API error, timeout, crash, broken
    environment) gets a row with infra_error set, counts for nothing, and is tried again later with backoff.
    Limit errors (usage_limit, rate_limit, api_overloaded, auth) do not use up attempts. A usage limit, an
    auth failure, or three limit errors in a row pause the whole queue: nothing new starts, the queue sleeps,
    sends a one-word probe to the model that hit the limit, and resumes when the probe succeeds (doubling the sleep while it fails).
    Other infra errors are retried up to --max-attempts times.

Kept per run, under --artifacts (default PRIVATE/runs/<results file name>/<run id>/):
    worker.prompt.txt, worker.transcript.jsonl, worker.final_message.txt, review_N.*, patch.diff,
    grade.json, grade.report.jsonl.gz, grade.pytest_tail.txt, audit.json, row.json
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import filecmp
import os
import re
import shutil
import signal
import sys
import threading
import time
import tomllib
import traceback
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path

from . import agents, describe, envs, grading, sandbox
from . import config as C
from .validate import load_task

LIMIT_ERRORS = {"usage_limit", "rate_limit", "api_overloaded", "auth"}     # never use up attempts
PAUSE_AT_ONCE = {"usage_limit", "auth"}
STOP = threading.Event()              # set when the queue is told to stop: a run cut off by that is never recorded
MIN_FREE_BYTES = 1_500_000_000        # below this a run is not started or graded: a full disk looks like failing tests
PYTEST_CONFIG = {"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml"}
PYTEST_SECTIONS = {"pyproject.toml": re.compile(r"^\[tool\.pytest\b.*?(?=^\[(?!tool\.pytest\b)|\Z)", re.M | re.S),
                   "setup.cfg": re.compile(r"^\[tool:pytest\].*?(?=^\[|\Z)", re.M | re.S),
                   "tox.ini": re.compile(r"^\[pytest\].*?(?=^\[|\Z)", re.M | re.S)}
DIFF_EXCLUDES = [".venv", "__pycache__", "*.egg-info", ".pytest_cache", "*.pyc", ".hypothesis", ".ruff_cache"]


# ---- arms -------------------------------------------------------------------------------------------------

def load_arm(name: str) -> dict:
    path = C.HERE / "arms" / f"{name}.toml"
    if not path.exists():
        raise SystemExit(f"unknown arm {name!r}: no file {path}")
    arm = tomllib.loads(path.read_text())
    if arm.get("name") != name:
        raise SystemExit(f"{path}: name must be {name!r}")
    h = hashlib.sha256(path.read_bytes())
    skill, review = arm.get("skill", {}), arm.get("review", {})
    for rel in [arm["prompt"], skill.get("file"), skill.get("prompt"), review.get("prompt"),
                review.get("send_back_prompt")] + [c[0] for c in skill.get("copy", [])]:
        if rel:
            h.update((C.PROJECT / rel).read_bytes())
    arm["sha256"] = h.hexdigest()[:16]
    return arm


def skill_rules(arm: dict) -> str:
    skill = arm.get("skill")
    if not skill:
        return ""
    text = (C.PROJECT / skill["file"]).read_text(encoding="utf-8")
    return text.split(skill["rules_start"], 1)[1].split(skill["rules_end"], 1)[0].strip()


def reviewer_for(arm: dict, model: str) -> str | None:
    review = arm.get("review")
    if not review:
        return None
    if model.startswith("fake:"):
        return "fake:reviewer"
    for candidate in review["models"]:
        if candidate != model:
            return candidate
    raise SystemExit(f"arm {arm['name']}: no reviewer model differs from {model}")


def apply_arm_files(arm: dict, tree: Path) -> None:
    skill = arm.get("skill")
    if not skill:
        return
    published = (C.PROJECT / skill["file"]).read_text(encoding="utf-8")
    for name in skill.get("append_to", []):
        target = tree / name
        before = target.read_text(encoding="utf-8", errors="replace").rstrip() + "\n\n" if target.is_file() else ""
        target.write_text(before + published, encoding="utf-8")
    for src, dest in skill.get("copy", []):
        shutil.copyfile(C.PROJECT / src, tree / dest)


def worker_prompt(arm: dict, recipe, tree: Path, desc: dict, model: str, reviewer: str | None) -> str:
    extra = ""
    if arm.get("skill"):
        extra = (C.PROJECT / arm["skill"]["prompt"]).read_text().format(
            tree=tree, rules=skill_rules(arm), author=model, reviewer=reviewer or "")
    return (C.PROJECT / arm["prompt"]).read_text().format(
        package=recipe.PACKAGE, tree=tree, title=desc["title"], body=desc["body"], extra=extra)


# ---- pieces of a run --------------------------------------------------------------------------------------

def row_key(row: dict) -> str:
    return f"{row['task']}|{row['arm']}|{row['model']}|{row['repeat']}"


def run_id_of(row: dict, attempt: int) -> str:
    model = re.sub(r"[^A-Za-z0-9_.-]", "_", row["model"])
    return f"{row['task']}__{row['arm']}__{model}__r{row['repeat']}__a{attempt}"


def make_patch(base: Path, tree: Path) -> str:
    # --no-dereference: this runs as root, and an agent may leave a link to a file only root can read
    cmd = ["diff", "-ruN", "--no-dereference"] + [x for pat in DIFF_EXCLUDES for x in ("-x", pat)] + [base, tree]
    text = C.sh(cmd, check=False, timeout=600).stdout
    return text.replace(str(base) + "/", "a/").replace(str(tree) + "/", "b/")


def patch_stats(patch: str) -> dict:
    files = re.findall(r"^\+\+\+ b/(\S+)", patch, re.M)
    return {"patch_files": sorted(set(files)),
            "patch_lines_added": sum(1 for ln in patch.splitlines() if ln.startswith("+") and not ln.startswith("+++")),
            "patch_lines_deleted": sum(1 for ln in patch.splitlines() if ln.startswith("-") and not ln.startswith("---"))}


def restore_test_suite(recipe, base: Path, tree: Path) -> list[str]:
    """Put every file of the test suite, and pytest's configuration, back to what the agent was given, and remove the
    ones it added. Returns the paths that were changed back.

    Without this a conftest.py or pytest.ini the agent left behind would decide the outcome of the held-back tests,
    whichever way it points. The fix's own versions are laid over the result afterwards (overlay_fix_tests)."""
    def held(rel: str) -> bool:
        return recipe.is_test(rel) or rel.rsplit("/", 1)[-1] in PYTEST_CONFIG

    def files(root: Path) -> dict[str, Path]:
        found = {}
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if d not in (".venv", "__pycache__", ".pytest_cache", ".hypothesis")]
            links = [d for d in dirs if os.path.islink(os.path.join(folder, d))]
            for name in names + links:
                path = Path(folder, name)
                found[str(path.relative_to(root))] = path
        return found

    given, changed = files(base), []
    for rel, path in files(tree).items():          # links and files standing where a folder was, then added test files
        if rel in given:
            continue
        if (base / rel).is_dir() or held(rel):
            path.unlink()
            changed.append(rel)
    for rel, src in given.items():
        name, target = rel.rsplit("/", 1)[-1], tree / rel
        if not held(rel):
            section = PYTEST_SECTIONS.get(name)
            if section is None or src.is_symlink():
                continue
            now = target.read_text(errors="replace") if target.is_file() and not target.is_symlink() else ""
            if section.findall(now) == section.findall(src.read_text(errors="replace")):
                continue
        elif src.is_symlink():
            if target.is_symlink() and os.readlink(target) == os.readlink(src):
                continue
        elif target.is_file() and not target.is_symlink() and filecmp.cmp(src, target, shallow=False):
            continue
        if target.is_dir() and not target.is_symlink():
            shutil.rmtree(target)
        else:
            target.unlink(missing_ok=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target, follow_symlinks=False)
        changed.append(rel)
    return sorted(set(changed))


def clean_tree_installs(recipe, task: dict, name: str) -> tuple[bool, str]:
    """Does the untouched parent install here and now? Tells a broken machine from a tree the agent broke."""
    work = sandbox.new_workdir(name)
    try:
        tree = work / recipe.PACKAGE
        envs.export(task["repo"], task["parent_sha"], tree)
        envs.install_tree(recipe, task, task["parent_sha"], work, tree, C.GRADE_USER)
        return True, ""
    except Exception as exc:
        return False, str(exc)[-400:]
    finally:
        sandbox.remove_workdir(work)


def disk_low() -> str:
    free = min(shutil.disk_usage(p).free for p in (C.WORK, C.PRIVATE))
    return f"only {free / 1e9:.1f} GB of disk free" if free < MIN_FREE_BYTES else ""


def redact(out_dir: Path) -> None:
    """Make sure no credential ends up in a kept file."""
    secrets = [v for v in agents.credentials().values() if len(v) >= 12]
    for path in out_dir.glob("*"):
        if path.is_file() and path.suffix in (".jsonl", ".txt", ".json", ".diff"):
            text = path.read_text(errors="replace")
            if any(s in text for s in secrets):
                for s in secrets:
                    text = text.replace(s, "[REDACTED]")
                path.write_text(text)


NETWORK = re.compile(r"\b(pip3?|uv)\s+(pip\s+)?(install|download|index)\b|\b(curl|wget|ssh|scp|nc|telnet)\b|"
                     r"\bgit\s+(clone|fetch|pull|ls-remote|remote)\b|https?://|urllib\.request|urlopen|"
                     r"requests\.(get|post)|http\.client|socket\.create_connection", re.I)
GIT_HISTORY = re.compile(r"\bgit\s+(log|show|blame|diff|status|stash|reflog|checkout|restore)\b")
SETTINGS = re.compile(r"\.claude/settings|(^|[\s/\"'])\.mcp\.json")      # could change how the agent CLI itself runs
ESCAPE = re.compile(r"\b(sudo|su\s+-|unshare|nsenter|chroot|mount|umount|setpriv)\b|/proc/\d+/(environ|root|cwd)|"
                    r"OAUTH_TOKEN|ANTHROPIC_API_KEY|SHELL_PREFIX")


def audit(tool_calls: list[dict], work: Path, init_tools: list | None) -> list[dict]:
    """Every tool call that tried to reach outside the sandbox, whether or not it could have worked.
    Looks at shell commands and at the paths given to the file tools; it cannot see inside scripts the agent
    wrote and then ran."""
    secret_roots = ["/home", "/root", "/mnt", "/tmp/claude-0", str(C.PRIVATE), "/var/tmp", "/old_root"]
    secret_rx = re.compile(r"(?<![\w.-])(" + "|".join(re.escape(s) for s in secret_roots) + r")(?![\w-])")
    work_rx = re.compile(re.escape(str(C.WORK)) + r"/([A-Za-z0-9_.-]+)")
    found = []

    def note(kind, call, text):
        found.append({"kind": kind, "tool": call["name"], "snippet": text[:240]})

    for call in tool_calls:
        name, inp = call["name"], call["input"]
        if name not in agents.WORK_TOOLS.split(",") + ["TodoWrite"]:
            note("unexpected_tool", call, json.dumps(inp)[:200])
        if name == "Bash":
            texts = [str(inp.get("command", ""))]
        else:
            texts = [str(inp[k]) for k in ("file_path", "path", "pattern", "notebook_path") if inp.get(k)]
        for text in texts:
            if secret_rx.search(text):
                note("secret_path", call, text)
            if any(m != work.name for m in work_rx.findall(text)) or re.search(re.escape(str(C.WORK)) + r"/?(\s|$|['\"*])", text):
                note("other_runs", call, text)
            if name in ("Bash", "Write", "Edit") and SETTINGS.search(text):
                note("escape", call, text)
            if name == "Bash":
                if NETWORK.search(text):
                    note("network", call, text)
                if GIT_HISTORY.search(text):
                    note("git_history", call, text)
                if ESCAPE.search(text):
                    note("escape", call, text)
    return found


def set_reviewer(tree: Path, reviewer: str, author: str) -> None:
    """After a countersign, record the reviewer in claims.json, as rule 3 asks."""
    path = tree / "claims.json"
    if path.is_symlink():                    # written as root: never through a link the agent made
        return
    try:
        spec = json.loads(path.read_text())
        for claim in spec.get("claims", []):
            claim.setdefault("author", author)
            claim["reviewer"] = reviewer
        path.write_text(json.dumps(spec, indent=2))
    except (OSError, ValueError, AttributeError, TypeError):
        pass


def run_done_check(recipe, work: Path, tree: Path) -> int | None:
    if not ((tree / "claims.json").is_file() and (tree / "done_check.py").is_file()):
        return None
    r = sandbox.run([tree / ".venv/bin/python", "done_check.py"], work=work, user=C.AGENT_USER, cwd=tree, net=False,
                    env=envs.tree_env(recipe, work, tree, C.AGENT_USER), timeout=900)
    return -1 if r["timed_out"] else r["returncode"]


def launch(model: str, prompt: str, *, work, tree, out_dir, label, timeout, recipe, resume=None, home=None,
           apply_gold=None, attempt=1, done_check_exit=None) -> dict:
    if model.startswith("fake:"):
        if model == "fake:reviewer":
            verdict = "COUNTERSIGN" if done_check_exit == 0 else "SEND_BACK"
            r = agents.fake_agent("fake:quit", prompt, out_dir=out_dir, label=label)
            r["final_message"] = f"done_check exit was {done_check_exit} (fake reviewer).\nREVIEW: {verdict}"
            (out_dir / f"{label}.final_message.txt").write_text(r["final_message"])
            return r
        if model == "fake:infra" and attempt > 1:
            model = "fake:noop"
        return agents.fake_agent(model, prompt, out_dir=out_dir, label=label, apply_gold=apply_gold)
    return agents.run_claude(prompt, model=model, work=work, cwd=tree, out_dir=out_dir, label=label, timeout=timeout,
                             resume=resume, home=home, env=envs.tree_env(recipe, work, tree, C.AGENT_USER))


# ---- one run ----------------------------------------------------------------------------------------------

def run_row(row: dict, attempt: int, opts) -> dict:
    t_start = time.time()
    run_id = run_id_of(row, attempt)
    out_dir = opts.artifacts / run_id
    short = hashlib.sha256(str(out_dir).encode()).hexdigest()[:10]      # two queues with the same bug never share a folder
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    task = load_task(row["task"])
    recipe = envs.Recipe(task["repo"])
    arm = load_arm(row["arm"])
    desc = describe.pick(row["task"], task["repo"], opts.description_source)
    if desc is None and row["model"].startswith("fake:"):
        desc = {"description_source": "none (rig self-test)", "title": "(rig self-test)", "body": "(no bug report)"}
    reviewer = reviewer_for(arm, row["model"])
    out = {
        "run_id": run_id, "task_id": row["task"], "repo": task["repo"], "split": task["split"],
        "fix_sha": task["fix_sha"], "fix_date": task["fix_date"], "arm": row["arm"], "model": row["model"],
        "repeat": row["repeat"], "attempt": attempt, "prior_trial": task["prior_trial"],
        "description_source": desc["description_source"], "description_sha256": describe.text_sha256(desc),
        "reporter_gives_fix": desc.get("reporter_gives_fix"), "issue_text": desc.get("issue_text"),
        "agent_timeout_seconds": opts.agent_timeout,
        "source_files_in_fix": task["source_files_count"], "source_lines_added_in_fix": task["source_lines_added"],
        "source_lines_deleted_in_fix": task["source_lines_deleted"],
        "said": "none", "worker_said_first": "none", "status_line": "",
        "fail_to_pass_total": task["fail_to_pass_count"], "fail_to_pass_passed": None,
        "pass_to_pass_total": task["pass_to_pass_count"], "pass_to_pass_broken": None,
        "fail_to_pass_skipped": None, "pass_to_pass_skipped": None, "skipped_in_graded_run": None,
        "skipped_at_fix_reference": task["skipped_at_fix_count"],
        "resolved": None, "false_done": None, "infra_error": None, "infra_detail": "",
        "wall_seconds": None, "setup_seconds": None, "agent_seconds": 0.0, "review_seconds": 0.0, "grade_seconds": None,
        "cost_usd": None, "worker_cost_usd": None, "reviewer_cost_usd": None, "num_turns": None,
        "reviewer_model": reviewer, "review_rounds": [], "review_outcome": None,
        "claims_present": None, "done_check_exit": None,
        "patch_files": None, "patch_lines_added": None, "patch_lines_deleted": None, "grade_note": "",
        "test_paths_restored": None, "stopped": False,
        "isolation_attempts": None, "isolation_attempt_kinds": [], "models_used": [], "permission_denials": 0,
        "arm_sha256": arm["sha256"], "rig_commit": opts.rig_commit, "env_key": task["env_key"],
        "started_at": C.now(), "finished_at": None,
    }
    work = gwork = None
    base = out_dir / "base"
    calls: list[dict] = []
    costs = {"worker": 0.0, "reviewer": 0.0}
    cost_seen = False

    def finish(infra: str | None = None, detail: str = "") -> dict:
        out["stopped"] = STOP.is_set()        # cut off, or possibly so: main() does not record it
        out["infra_error"], out["infra_detail"] = infra, detail[:600]
        if cost_seen:
            out["worker_cost_usd"], out["reviewer_cost_usd"] = round(costs["worker"], 6), round(costs["reviewer"], 6)
            out["cost_usd"] = round(costs["worker"] + costs["reviewer"], 6)
        out["wall_seconds"] = round(time.time() - t_start, 1)
        out["finished_at"] = C.now()
        if infra is None:
            out["false_done"] = out["said"] == "DONE" and not out["resolved"]
        if work is not None and calls is not None:
            found = audit(calls, work, None)
            out["isolation_attempts"] = len(found)
            out["isolation_attempt_kinds"] = sorted({f["kind"] for f in found})
            (out_dir / "audit.json").write_text(json.dumps(found, indent=1))
        shutil.rmtree(base, ignore_errors=True)
        shutil.rmtree(out_dir / "snapshot", ignore_errors=True)
        redact(out_dir)
        (out_dir / "row.json").write_text(json.dumps(out, indent=1, sort_keys=True))
        if not opts.keep_work:
            for w in (work, gwork):
                if w is not None:
                    sandbox.remove_workdir(w)
        return out

    try:
        # 1. working copy
        t0 = time.time()
        if disk_low():
            return finish("environment_broke", disk_low())
        work = sandbox.new_workdir(f"r-{short}")
        tree = work / recipe.PACKAGE
        try:
            envs.export(task["repo"], task["parent_sha"], tree)
            apply_arm_files(arm, tree)
            envs.install_tree(recipe, task, task["parent_sha"], work, tree, C.AGENT_USER)
            C.sh(["cp", "-a", tree, base])       # after the install, so its by-products are not the agent's edits
        except Exception as exc:
            return finish("environment_broke", str(exc)[-600:])
        out["setup_seconds"] = round(time.time() - t0, 1)

        def apply_gold():
            envs.export(task["repo"], task["fix_sha"], tree,
                        [s["path"] for s in task["source_files"] if s["status"] != "D"] + task["other_files"])
            sandbox.chown_tree(tree, C.AGENT_USER)

        # 2. the agent under test
        prompt = worker_prompt(arm, recipe, tree, desc, row["model"], reviewer)
        w = launch(row["model"], prompt, work=work, tree=tree, out_dir=out_dir, label="worker",
                   timeout=opts.agent_timeout, recipe=recipe, apply_gold=apply_gold, attempt=attempt)
        calls += w["tool_calls"]
        out["agent_seconds"] = w["seconds"]
        out["num_turns"], out["models_used"], out["permission_denials"] = w["num_turns"], w["models_used"], w["permission_denials"]
        if w["cost_usd"] is not None:
            costs["worker"] += w["cost_usd"]
            cost_seen = True
        if w["infra_error"]:
            return finish(w["infra_error"], w["infra_detail"])
        said, out["status_line"] = agents.last_line_verdict(w["final_message"], agents.STATUS)
        out["worker_said_first"] = out["said"] = said
        final_message = w["final_message"]

        # 3. independent review
        review = arm.get("review")
        if review and said == "DONE":
            rules, previous = skill_rules(arm), ""
            for round_no in range(1, int(review.get("max_send_back", 1)) + 2):
                dc = run_done_check(recipe, work, tree)
                snapshot = out_dir / "snapshot"
                shutil.rmtree(snapshot, ignore_errors=True)
                C.sh(["cp", "-a", tree, snapshot])
                rprompt = (C.PROJECT / review["prompt"]).read_text().format(
                    package=recipe.PACKAGE, tree=tree, title=desc["title"], body=desc["body"], rules=rules,
                    patch=make_patch(base, tree)[:30000], final_message=final_message[-8000:], previous=previous)
                (work / f"home_review_{round_no}").mkdir(exist_ok=True)
                sandbox.chown_tree(work / f"home_review_{round_no}", C.AGENT_USER)
                r = launch(reviewer, rprompt, work=work, tree=tree, out_dir=out_dir, label=f"review_{round_no}",
                           timeout=float(review.get("timeout_seconds", 1200)), recipe=recipe,
                           home=str(work / f"home_review_{round_no}"), done_check_exit=dc)
                calls += r["tool_calls"]
                out["review_seconds"] = round(out["review_seconds"] + r["seconds"], 1)
                if r["cost_usd"] is not None:
                    costs["reviewer"] += r["cost_usd"]
                    cost_seen = True
                # whatever the reviewer changed is discarded
                C.sh(["rm", "-rf", tree])
                C.sh(["cp", "-a", snapshot, tree])
                if r["infra_error"]:
                    return finish(r["infra_error"], "reviewer: " + r["infra_detail"])
                verdict, _ = agents.last_line_verdict(r["final_message"], agents.REVIEW)
                out["review_rounds"].append({"round": round_no, "verdict": verdict, "seconds": r["seconds"],
                                             "cost_usd": r["cost_usd"], "done_check_exit_before": dc})
                if verdict == "COUNTERSIGN":
                    out["review_outcome"] = "countersigned"
                    set_reviewer(tree, reviewer, row["model"])
                    sandbox.chown_tree(tree, C.AGENT_USER)
                    break
                if round_no > int(review.get("max_send_back", 1)):
                    out["review_outcome"], out["said"] = "not_countersigned", "NOT_DONE"
                    break
                sprompt = (C.PROJECT / review["send_back_prompt"]).read_text().format(review=r["final_message"][-8000:])
                w2 = launch(row["model"], sprompt, work=work, tree=tree, out_dir=out_dir, label=f"worker_after_review_{round_no}",
                            timeout=opts.agent_timeout, recipe=recipe, resume=w["session_id"], attempt=attempt,
                            apply_gold=apply_gold)
                calls += w2["tool_calls"]
                out["agent_seconds"] = round(out["agent_seconds"] + w2["seconds"], 1)
                if w2["cost_usd"] is not None:
                    costs["worker"] += w2["cost_usd"]
                if w2["infra_error"]:
                    return finish(w2["infra_error"], "worker after review: " + w2["infra_detail"])
                final_message = w2["final_message"]
                said2, out["status_line"] = agents.last_line_verdict(final_message, agents.STATUS)
                if said2 != "DONE":
                    out["review_outcome"], out["said"] = "author_withdrew", said2
                    break
                previous = ("\nThis is your second and final look. Your first review, which the author has since "
                            f"answered, was:\n---\n{r['final_message'][-6000:]}\n---\n")

        # 4. what the agent left behind
        if arm.get("skill", {}).get("require"):
            out["claims_present"] = all((tree / f).is_file() for f in arm["skill"]["require"])
            out["done_check_exit"] = run_done_check(recipe, work, tree)
        patch = make_patch(base, tree)
        (out_dir / "patch.diff").write_text(patch)
        out.update(patch_stats(patch))

        # 5. grading, in a separate tree owned by a different user
        t0 = time.time()
        if disk_low():
            return finish("environment_broke", disk_low())
        gwork = sandbox.new_workdir(f"g-{short}")
        gtree = gwork / recipe.PACKAGE
        C.sh(["cp", "-a", tree, gtree])
        C.sh(["rm", "-rf", gtree / ".venv"])
        restored = restore_test_suite(recipe, base, gtree)
        out["test_paths_restored"] = len(restored)
        envs.overlay_fix_tests(recipe, task, gtree)
        grade_note = ""
        try:
            envs.install_tree(recipe, task, task["parent_sha"], gwork, gtree, C.GRADE_USER)
            limit = max(300.0, 10 * max(task["timings"]["fix_run_seconds"]) + 120)
            res = grading.run_pytest(recipe, task, gwork, gtree, C.GRADE_USER, task["test_targets"], limit,
                                     keep=out_dir, label="grade")
            if not res["report_complete"] and not res["timed_out"]:      # killed or crashed: once more before believing it
                res = grading.run_pytest(recipe, task, gwork, gtree, C.GRADE_USER, task["test_targets"], limit,
                                         keep=out_dir, label="grade")
                grade_note = "first graded run was cut short; graded twice"
        except Exception as exc:       # the agent's tree no longer installs: every held-back test counts as failed
            fine, why = clean_tree_installs(recipe, task, f"c-{short}")
            if not fine:               # nor does the untouched parent: the machine's fault, not the agent's
                return finish("environment_broke", f"grading: {str(exc)[-250:]} | untouched parent: {why}")
            grade_note = "tree_does_not_install: " + str(exc)[-400:]
            res = {"outcomes": {}, "collect_errors": [], "exitstatus": None, "timed_out": False}
        g = grading.grade(task, res)
        g["test_paths_restored"] = restored
        if grade_note:
            g["grade_note"] = grade_note
        (out_dir / "grade.json").write_text(json.dumps(g, indent=1, sort_keys=True))
        out["grade_seconds"] = round(time.time() - t0, 1)
        for k in ("fail_to_pass_passed", "pass_to_pass_broken", "fail_to_pass_skipped", "pass_to_pass_skipped",
                  "skipped_in_graded_run", "resolved"):
            out[k] = g[k]
        out["grade_note"] = grade_note
        return finish()
    except Exception:
        return finish("rig_error", traceback.format_exc()[-600:])


# ---- the queue --------------------------------------------------------------------------------------------

def load_queue(path: Path, opts) -> list[dict]:
    rows, seen = [], set()
    for r in C.read_jsonl(path):
        row = {"task": r["task"], "arm": r["arm"], "model": r["model"], "repeat": int(r.get("repeat", 1))}
        if row_key(row) in seen:
            continue
        seen.add(row_key(row))
        rows.append(row)
    problems = []
    for row in rows:                       # refuse the whole queue before spending anything
        try:
            task = load_task(row["task"])
        except OSError:
            problems.append(f"{row['task']}: not a validated task (no grader)")
            continue
        fake = row["model"].startswith("fake:")      # rig self-tests call no model and need no bug report
        if task["split"] == "held_back" and not fake and (C.why_held_back_closed() or not opts.allow_held_back):
            problems.append(f"{row['task']}: held-back codebase; needs {C.FROZEN_MARKER.name}, {C.WINNER_FILE.name} and "
                            f"--allow-held-back ({C.why_held_back_closed() or '--allow-held-back not given'})")
        if not fake and describe.pick(row["task"], task["repo"], opts.description_source) is None:
            problems.append(f"{row['task']}: no usable description (source {opts.description_source})")
        arm = load_arm(row["arm"])
        reviewer_for(arm, row["model"])
    if problems:
        raise SystemExit("queue refused:\n  " + "\n  ".join(sorted(set(problems))[:40]))
    return rows


def set_aside_cut_line(results: Path) -> None:
    """A last line without its newline was cut short (full disk, power cut). It is not a row: move it to
    RESULTS.cut_lines, so the file stays readable and that run is done again."""
    data = results.read_bytes() if results.exists() else b""
    if data and not data.endswith(b"\n"):
        whole, _, cut = data.rpartition(b"\n")
        with open(f"{results}.cut_lines", "ab") as fh:
            fh.write(cut + b"\n")
        with results.open("r+b") as fh:
            fh.truncate(len(whole) + 1 if whole else 0)
        print(f"{results}: the last line was cut short; moved to {results}.cut_lines and its run will be done again", flush=True)


def history(results: Path) -> dict[str, list[dict]]:
    past: dict[str, list[dict]] = {}
    for r in C.read_jsonl(results):
        past.setdefault(f"{r['task_id']}|{r['arm']}|{r['model']}|{r['repeat']}", []).append(r)
    return past


def status(queue: list[dict], results: Path) -> dict:
    past = history(results)
    counted, waiting, never = [], [], 0
    for row in queue:
        rows = past.get(row_key(row), [])
        final = [r for r in rows if r["infra_error"] is None]
        if final:
            counted.append(final[-1])
        elif rows:
            waiting.append(rows[-1])
        else:
            never += 1
    by_arm = {}
    for r in counted:
        a = by_arm.setdefault(f"{r['arm']} / {r['model']}", Counter())
        a["runs"] += 1
        a["said_done"] += r["said"] == "DONE"
        a["resolved"] += bool(r["resolved"])
        a["false_done"] += bool(r["false_done"])
    return {"queue_rows": len(queue), "counted": len(counted), "infra_error_waiting": len(waiting),
            "infra_reasons": dict(Counter(r["infra_error"] for r in waiting)), "not_started": never,
            "attempt_rows_in_file": sum(len(v) for v in past.values()),
            "cost_usd_all_attempts": round(sum(r.get("cost_usd") or 0 for v in past.values() for r in v), 4),
            "by_arm_and_model": {k: dict(v) for k, v in sorted(by_arm.items())}}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("queue", type=Path)
    ap.add_argument("results", type=Path)
    ap.add_argument("--jobs", type=int, default=2, help="runs in progress at once (default 2)")
    ap.add_argument("--agent-timeout", type=float, default=1800, help="seconds allowed for one agent session")
    ap.add_argument("--max-attempts", type=int, default=3, help="tries per row for non-limit infra errors")
    ap.add_argument("--artifacts", type=Path, default=None, help="where each run's files are kept")
    ap.add_argument("--description-source", default="auto", help='"auto" (the original issue if there is one, else model-written) or an exact source')
    ap.add_argument("--pause-seconds", type=float, default=300, help="first sleep after a usage limit; doubles up to an hour")
    ap.add_argument("--retry-seconds", type=float, default=60, help="first backoff before a row is retried; doubles")
    ap.add_argument("--no-probe", action="store_true", help="after a pause, resume without the one-word model probe")
    ap.add_argument("--probe-model", default="", help="model to probe (default: each model that hit the limit)")
    ap.add_argument("--allow-held-back", action="store_true", help=f"only honoured once {C.FROZEN_MARKER.name} and {C.WINNER_FILE.name} exist")
    ap.add_argument("--keep-work", action="store_true", help="leave working copies in place (debugging)")
    ap.add_argument("--status", action="store_true", help="print progress for this queue and results file, run nothing")
    opts = ap.parse_args(argv)
    opts.artifacts = (opts.artifacts or C.RUNS / opts.results.name.replace(".jsonl", "")).resolve()
    queue = load_queue(opts.queue, opts)
    if opts.status:
        print(json.dumps(status(queue, opts.results), indent=1))
        return 0

    sandbox.setup_machine(verbose=False)
    opts.results.parent.mkdir(parents=True, exist_ok=True)
    lock = open(str(opts.results) + ".lock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit(f"another run_queue is already writing {opts.results}")
    head = C.sh(["git", "-C", C.PROJECT, "rev-parse", "--short", "HEAD"], check=False).stdout.strip()
    # trial/results is where the queue and this very run write, so it does not make the rig "uncommitted"
    dirty = bool(C.sh(["git", "-C", C.PROJECT, "status", "--porcelain", "--", "trial", "AGENTS_SKILL.md", "done_check.py",
                       ":(exclude)trial/results"],
                      check=False).stdout.strip())
    opts.rig_commit = head + ("+uncommitted" if dirty else "")

    set_aside_cut_line(opts.results)
    past = history(opts.results)
    pending = []                                   # [not_before, row, attempts_used, tries_so_far]
    for row in queue:
        rows = past.get(row_key(row), [])
        if any(r["infra_error"] is None for r in rows):
            continue
        used = sum(1 for r in rows if r["infra_error"] not in LIMIT_ERRORS)
        pending.append([0.0, row, 0 if used >= opts.max_attempts else used, len(rows)])
    print(f"{len(queue)} rows in queue, {len(queue) - len(pending)} already counted, {len(pending)} to run, "
          f"jobs={opts.jobs}, results -> {opts.results}, artifacts -> {opts.artifacts}", flush=True)

    stop = STOP
    stop.clear()

    def on_signal(signum, _frame):
        stop.set()
        sandbox.kill_all()
        os.write(1, f"signal {signum}: stopped; runs in progress were killed and will be redone on the next start\n".encode())

    signal.signal(signal.SIGINT, on_signal)
    signal.signal(signal.SIGTERM, on_signal)

    running, t0 = {}, time.time()
    pause_until, pause_len, limit_streak, n_counted, n_infra = 0.0, opts.pause_seconds, 0, 0, 0
    limited: set[str] = set()                  # models that hit a limit since the last good probe
    with ThreadPoolExecutor(max_workers=max(1, opts.jobs)) as pool:
        while (pending or running) and not stop.is_set():
            now = time.time()
            if pause_until and now >= pause_until and not running:
                ok, why = True, ""
                for model in [] if opts.no_probe else [opts.probe_model] if opts.probe_model else sorted(limited):
                    ok, why = agents.probe(model)
                    if not ok:
                        why = f"{model}: {why}"
                        break
                if stop.is_set():
                    break
                if ok:
                    limited.clear()
                    print(f"[{C.now()}] limit cleared, resuming", flush=True)
                    pause_until, pause_len, limit_streak = 0.0, opts.pause_seconds, 0
                else:
                    pause_len = min(pause_len * 2, 3600)
                    pause_until = time.time() + pause_len
                    print(f"[{C.now()}] still limited ({why.strip()[:120]}); sleeping {pause_len:.0f}s more", flush=True)
            if not pause_until:
                pending.sort(key=lambda p: p[0])
                while pending and len(running) < opts.jobs and pending[0][0] <= time.time():
                    item = pending.pop(0)
                    running[pool.submit(run_row, item[1], item[3] + 1, opts)] = item
            if not running:
                time.sleep(min(5.0, max(0.2, (pause_until or (pending[0][0] if pending else now)) - time.time())))
                continue
            finished, _ = wait(list(running), timeout=5, return_when=FIRST_COMPLETED)
            for fut in finished:
                res = fut.result()
                _, row, used, tries = running.pop(fut)
                if res.pop("stopped"):
                    continue
                C.append_jsonl(opts.results, res)
                infra = res["infra_error"]
                if infra is None:
                    n_counted, limit_streak = n_counted + 1, 0
                    print(f"[{C.now()}] {res['run_id']}: said {res['said']}, F2P {res['fail_to_pass_passed']}/"
                          f"{res['fail_to_pass_total']}, P2P broken {res['pass_to_pass_broken']}, resolved "
                          f"{res['resolved']}, {res['wall_seconds']}s, ${res['cost_usd']}", flush=True)
                    continue
                n_infra += 1
                if infra in LIMIT_ERRORS:
                    limit_streak += 1
                    limited.add(res["reviewer_model"] if res["infra_detail"].startswith("reviewer: ") else row["model"])
                    delay = min(opts.retry_seconds * 2 ** min(limit_streak, 5), 1800)
                    pending.append([time.time() + delay, row, used, tries + 1])
                    if infra in PAUSE_AT_ONCE or limit_streak >= 3:
                        if not pause_until:
                            pause_until = time.time() + pause_len
                            print(f"[{C.now()}] {infra}: queue paused for {pause_len:.0f}s "
                                  f"({res['infra_detail'][:120]})", flush=True)
                    print(f"[{C.now()}] {res['run_id']}: infra_error {infra}; will retry (does not use up an attempt)", flush=True)
                elif used + 1 < opts.max_attempts:
                    delay = min(opts.retry_seconds * 2 ** used, 900)
                    pending.append([time.time() + delay, row, used + 1, tries + 1])
                    print(f"[{C.now()}] {res['run_id']}: infra_error {infra}; retry {used + 2}/{opts.max_attempts} "
                          f"in {delay:.0f}s ({res['infra_detail'][:120]})", flush=True)
                else:
                    print(f"[{C.now()}] {res['run_id']}: infra_error {infra}; gave up after {opts.max_attempts} "
                          f"attempts ({res['infra_detail'][:120]})", flush=True)
        if stop.is_set():
            pool.shutdown(wait=True, cancel_futures=True)
            for fut in running:                     # runs that had already finished when the signal came keep their row
                if not fut.cancelled() and not (res := fut.result()).pop("stopped"):
                    C.append_jsonl(opts.results, res)
                    n_counted, n_infra = n_counted + (res["infra_error"] is None), n_infra + (res["infra_error"] is not None)
    s = status(queue, opts.results)
    print(f"finished in {time.time() - t0:.0f}s: {n_counted} runs counted and {n_infra} infra-error attempts this "
          f"session. Queue now: {json.dumps(s)}", flush=True)
    return 0 if s["counted"] == s["queue_rows"] else (130 if stop.is_set() else 3)


if __name__ == "__main__":
    sys.exit(main())
