"""Write a queue file for run_queue.py.

The trial's queue, exactly as ANALYSIS_PLAN.md section 2 fixes it:

    python -m trial.make_queue trial/results/development.queue.jsonl --plan --split development
    python -m trial.make_queue trial/results/held_back.queue.jsonl --plan --split held_back     # refused until frozen
                               [--phases A,B,C,D] [--secondary-n N] [--codebases NAME,...] [--description-source auto]

A small queue for trying the rig (the earlier interface, unchanged):

    python -m trial.make_queue OUT.jsonl --codebases pint,uncertainties --arms off,on --models claude-haiku-5-5
                               [--repeats 3] [--only TASK_ID,...] [--limit-per-codebase N]

The planned queue. Development has phase A only; held back has all four, run in this order:

    A  every eligible bug, claude-sonnet-5-6, arms off and on, repeat 1
    B  the secondary sample of bugs: claude-haiku-5-5 off and on, repeat 1
    C  as A, repeat 2
    D  as A, repeat 3

Nothing in the order is chosen by a person or by a result. A bug's place in a phase is the rank of
sha256("done-needs-proof-trial-v1:queue:<phase>:<task id>"); the secondary sample is the first N bugs by
sha256("...:queue:secondary-sample:<task id>"); which arm of a pair goes first is the parity of
sha256("...:queue:arm-order:<phase>:<task id>:<model>"). The two arms of a bug are always next to each other, so a
queue stopped at any row leaves a random subset of bugs with both arms run (plus at most one bug per worker cut
in half). Because each bug's rank depends only on its own id, validating more bugs later and building the queue
again inserts them without moving the others.

Eligible: validated by the cut-off in config.VALIDATED_BY, has a usable bug report, not one of the bugs agents already worked (prior_trial), and the
report was not written by a model that is under test in this queue. Of several such bugs whose fixes close the same
issue only the first by sha256("...:queue:shared-issue:<task id>") is used; the others are listed. If more than HELD_BACK_MAX held-back bugs are
eligible, the first HELD_BACK_MAX by sha256("...:queue:held-back-sample:<task id>") are used. Held-back codebases are
refused until the coordinator has created trial/ANALYSIS_PLAN_FROZEN, and while trial/skill_versions/WINNER_FROZEN.json
is missing or names a winner that shares these runs: skill_versions/make_stage.py then builds the three-arm queue. A manifest (what went in, what was left out and why, the
secondary sample, a hash of the queue) is written next to the queue.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

from . import config as C

PRIMARY_MODEL = "claude-sonnet-5-6"
SECONDARY_MODELS = ["claude-haiku-5-5"]
ARMS = ["off", "on"]
SECONDARY_N = {"development": 0, "held_back": 130}
HELD_BACK_MAX = 600                                       # the size ANALYSIS_PLAN.md section 8 was worked out for
PHASES = ["A", "B", "C", "D"]
PLAN_PHASES = {"development": ["A"], "held_back": PHASES}
QUEUE_SALT = C.SPLIT_SALT + "queue:"


def rank(tag: str, task_id: str) -> str:
    return hashlib.sha256(f"{QUEUE_SALT}{tag}:{task_id}".encode()).hexdigest()


def ordered(task_ids, tag: str) -> list[str]:
    return sorted(task_ids, key=lambda t: rank(tag, t))


def secondary_sample(task_ids, n: int) -> list[str]:
    return ordered(task_ids, "secondary-sample")[:n]


def held_back_sample(task_ids) -> list[str]:
    """The held-back bugs that are run: all of them, or the first HELD_BACK_MAX by hash if there are more."""
    return ordered(set(task_ids), "held-back-sample")[:HELD_BACK_MAX]


def refuse_held_back() -> None:
    """Held-back bugs need both freeze files and, for this two-arm queue, a record that no version of job 2 belongs in it."""
    if C.why_held_back_closed():
        raise SystemExit(f"the held-back queue cannot be built: {C.why_held_back_closed()}")
    w = json.loads(C.WINNER_FILE.read_text())
    if w["winner"] and w.get("model", PRIMARY_MODEL) == PRIMARY_MODEL:
        raise SystemExit(f"the two-arm held-back queue cannot be built: {C.WINNER_FILE.name} names {w['winner']}, "
                         "which runs beside off and on. Use python trial/skill_versions/make_stage.py final")


def in_time(records: list[dict], split: str) -> set[str]:
    """Bugs with a validation record from before the split's cut-off. A later re-validation does not remove a bug."""
    return {r["task_id"] for r in records if r["validated_at"] <= C.VALIDATED_BY[split]}         # both are UTC, same format


def pair(task: str, model: str, repeat: int, phase: str) -> list[dict]:
    arms = list(ARMS)
    if int(rank(f"arm-order:{phase}", f"{task}:{model}"), 16) % 2:
        arms.reverse()
    return [{"task": task, "arm": arm, "model": model, "repeat": repeat, "phase": phase} for arm in arms]


def plan_rows(task_ids, secondary_n: int, phases=PHASES) -> list[dict]:
    """The planned queue for one split. Pure: depends only on the task ids, the sample size and the phases."""
    task_ids = sorted(set(task_ids))
    rows: list[dict] = []
    for phase in PHASES:
        if phase not in phases:
            continue
        if phase == "B":
            for task in ordered(secondary_sample(task_ids, secondary_n), "B"):
                for model in SECONDARY_MODELS:
                    rows += pair(task, model, 1, "B")
        else:
            repeat = {"A": 1, "C": 2, "D": 3}[phase]
            for task in ordered(task_ids, phase):
                rows += pair(task, PRIMARY_MODEL, repeat, phase)
    return rows


def describer_of(desc: dict) -> str | None:
    if desc.get("describer_model"):
        return desc["describer_model"]
    m = re.match(r"model:([^/]+)/", desc.get("description_source") or "")
    return m.group(1) if m else None


NO_REPORT = "no fair bug report: "


def why_no_report(task_id: str, repo: str) -> str:
    """The reason in the newest report row of a bug that has no report to show, e.g. "not_describable (hint)"."""
    from . import describe
    if describe.original_report(task_id, repo) and not describe.screened(task_id, repo):
        return NO_REPORT + "original not judged"
    rows = [r for r in describe._store(repo) if r["task_id"] == task_id and not describe.RETIRED.search(r["description_source"])]
    if not rows:
        return NO_REPORT + "none written"
    because = rows[-1].get("left_out_because")
    return NO_REPORT + rows[-1]["status"] + (f" ({because})" if because else "")


def reports_missing(left_out) -> dict:
    """{codebase: {reason: bugs}} for the bugs left out for want of a fair report (plan section 2)."""
    out: dict = {}
    for task, why in left_out:
        if why.startswith(NO_REPORT):
            out.setdefault(task.rsplit("-", 1)[0], Counter())[why[len(NO_REPORT):]] += 1
    return {k: dict(v) for k, v in out.items()}


def linked_issues() -> dict[str, set]:
    """{task: issues its fix closes}, whether or not the issue's text was found (tasks/issues.coverage.jsonl)."""
    return {r["task_id"]: {(r["repo"], i) for i in r["issues_linked"]} for r in C.read_jsonl(C.TASKS / "issues.coverage.jsonl")}


def one_bug_per_issue(tasks, issues: dict[str, set]) -> dict[str, str]:
    """{task left out: the bug used instead}. Bugs are taken in the order of the plan's hash; one that closes an issue
    already closed by a bug in use is left out, so that each reported problem counts once."""
    used_for, out = {}, {}
    for t in ordered(tasks, "shared-issue"):
        same = sorted(i for i in issues.get(t, ()) if i in used_for)
        if same:
            out[t] = used_for[same[0]]
        else:
            used_for.update(dict.fromkeys(issues.get(t, ()), t))
    return out


def report_kind(task_id: str, repo: str, desc: dict) -> str:
    from . import describe
    if not (desc.get("description_source") or "").startswith("model:"):
        return "original, passed the judge"
    v = describe.screened(task_id, repo)
    return f"written, original failed ({'+'.join(v['failed_because'])})" if v and not v["passes"] else "written, no original"


def reports_per_codebase(tasks: dict) -> dict:
    """{codebase: {kind of report: bugs}} for the bugs in use (plan section 2)."""
    out: dict = {}
    for t in tasks.values():
        out.setdefault(t["repo"], Counter())[t["_report_kind"]] += 1
    return {k: dict(sorted(v.items())) for k, v in sorted(out.items())}


SAME_ISSUE = "closes the same issue as "


def eligible(repos: list[str], description_source: str, models_under_test: set[str], *,
             allow_describer_under_test: bool = False, include_prior_trial: bool = False):
    """({task_id: task record}, [(task_id or codebase, reason left out)]) from the published task and report files."""
    from . import describe
    from .validate import latest
    tasks, left_out = {}, []
    for repo in repos:
        path = C.TASKS / f"{C.recipe_name(repo)}.tasks.jsonl"
        records = latest(path)
        if not records:
            left_out.append((repo, "no validated task (codebase not validated yet)"))
        on_time = in_time(C.read_jsonl(path), C.split_of(repo))
        for tid, task in sorted(records.items()):
            if tid not in on_time:
                left_out.append((tid, f"validated after the cut-off {C.VALIDATED_BY[C.split_of(repo)]}"))
                continue
            if task.get("prior_trial") and not include_prior_trial:
                left_out.append((tid, "prior_trial: already worked by agents in the 2026-12-26 mini trial"))
                continue
            desc = describe.pick(tid, repo, description_source)
            if desc is None:
                left_out.append((tid, why_no_report(tid, repo)))
                continue
            who = describer_of(desc)
            if who in models_under_test and not allow_describer_under_test:
                left_out.append((tid, f"bug report written by {who}, a model under test in this queue"))
                continue
            tasks[tid] = {**task, "_description_source": desc["description_source"], "_describer": who,
                          "_report_kind": report_kind(tid, repo, desc)}
    for tid, other in sorted(one_bug_per_issue(tasks, linked_issues()).items()):
        left_out.append((tid, SAME_ISSUE + other))
        del tasks[tid]
    return tasks, left_out


def write_queue(out: Path, rows: list[dict]) -> str:
    text = "".join(json.dumps(r) + "\n" for r in rows)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text)
    return hashlib.sha256(text.encode()).hexdigest()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--plan", action="store_true", help="build the trial's planned queue for one split")
    ap.add_argument("--split", choices=["development", "held_back"], help="with --plan")
    ap.add_argument("--phases", default="", help="with --plan: which phases to write (default: those the plan has for the split)")
    ap.add_argument("--secondary-n", type=int, default=None, help="with --plan: bugs in the secondary sample "
                    f"(default {SECONDARY_N['development']} development, {SECONDARY_N['held_back']} held-back)")
    ap.add_argument("--codebases", default="", help="with --plan: only these codebases of the split; otherwise required")
    ap.add_argument("--arms", default="")
    ap.add_argument("--models", default="")
    ap.add_argument("--repeats", type=int, default=1)
    ap.add_argument("--only", default="")
    ap.add_argument("--limit-per-codebase", type=int, default=0)
    ap.add_argument("--description-source", default="auto")
    ap.add_argument("--allow-describer-under-test", action="store_true",
                    help="queue bugs whose report was written by a model under test (a deviation from the plan)")
    ap.add_argument("--include-prior-trial", action="store_true", help="queue the four lmfit bugs agents already worked "
                    "(the analysis leaves them out whatever is queued)")
    o = ap.parse_args(argv)

    if o.plan:
        if not o.split or o.arms or o.models or o.only or o.limit_per_codebase:
            raise SystemExit("--plan needs --split and takes none of --arms, --models, --only, --limit-per-codebase")
        if o.split == "held_back":
            refuse_held_back()
        repos = [r for r in C.split_order() if C.split_of(r) == o.split]
        if o.codebases:
            chosen = [C.repo_of(n) for n in o.codebases.split(",")]
            wrong = [r for r in chosen if C.split_of(r) != o.split]
            if wrong:
                raise SystemExit(f"not {o.split} codebases: {', '.join(wrong)}")
            repos = [r for r in repos if r in chosen]
        phases = [p for p in o.phases.split(",") if p] or PLAN_PHASES[o.split]
        if set(phases) - set(PHASES):
            raise SystemExit(f"unknown phase in {o.phases!r}; phases are {','.join(PHASES)}")
        under_test = {PRIMARY_MODEL, *SECONDARY_MODELS}
        tasks, left_out = eligible(repos, o.description_source, under_test,
                                   allow_describer_under_test=o.allow_describer_under_test,
                                   include_prior_trial=o.include_prior_trial)
        if o.split == "held_back":
            chosen = set(held_back_sample(tasks))
            left_out += [(t, f"beyond the first {HELD_BACK_MAX} held-back bugs by hash") for t in sorted(set(tasks) - chosen)]
            tasks = {t: r for t, r in tasks.items() if t in chosen}
        n = SECONDARY_N[o.split] if o.secondary_n is None else o.secondary_n
        rows = plan_rows(tasks, n, phases)
        digest = write_queue(o.out, rows)
        sample = secondary_sample(tasks, n)
        manifest = {
            "written": C.now(), "queue": str(o.out), "queue_sha256": digest, "rows": len(rows), "split": o.split,
            "phases": phases, "rows_per_phase": dict(Counter(r["phase"] for r in rows)),
            "rows_per_arm_and_model": dict(Counter(f"{r['arm']} / {r['model']}" for r in rows)),
            "eligible_bugs": len(tasks), "eligible_bugs_per_codebase": dict(Counter(t["repo"] for t in tasks.values())),
            "secondary_sample_size_asked": n, "secondary_sample": sample,
            "secondary_sample_per_codebase": dict(Counter(tasks[t]["repo"] for t in sample)),
            "description_sources": dict(Counter(t["_description_source"] for t in tasks.values())),
            "reports_per_codebase": reports_per_codebase(tasks),
            "report_writers": dict(Counter(str(t["_describer"]) for t in tasks.values())),
            "left_out": [{"what": w, "reason": why} for w, why in left_out],
            "left_out_by_reason": dict(Counter(SAME_ISSUE + "a bug in use" if why.startswith(SAME_ISSUE)
                                               else re.sub(r"written by \S+ a model", "written by a model", why) for _, why in left_out)),
            "left_out_without_a_fair_report_per_codebase": reports_missing(left_out),
            "deviations": [d for d, on in (("--allow-describer-under-test", o.allow_describer_under_test),
                                           ("--include-prior-trial", o.include_prior_trial),
                                           (f"--secondary-n {n}", o.secondary_n is not None),
                                           (f"--codebases {o.codebases}", bool(o.codebases)),
                                           (f"--phases {o.phases}", phases != PLAN_PHASES[o.split])) if on],
            "order_rule": f'sha256("{QUEUE_SALT}<phase>:<task id>"); see trial/make_queue.py',
        }
        mpath = o.out.with_name(o.out.name.removesuffix(".jsonl") + ".manifest.json")
        mpath.write_text(json.dumps(manifest, indent=1) + "\n")
        for why, k in sorted(manifest["left_out_by_reason"].items()):
            print(f"left out {k}: {why}", file=sys.stderr)
        print(f"{len(rows)} rows -> {o.out} ({len(tasks)} bugs, {len(sample)} in the secondary sample, "
              f"{manifest['rows_per_phase']}); manifest -> {mpath}")
        return 0

    # ---- a small queue for trying the rig ----
    if not (o.codebases and o.arms and o.models):
        raise SystemExit("give --plan --split SPLIT, or all of --codebases, --arms and --models")
    from . import describe
    from .validate import latest
    rows, skipped = [], []
    for name in o.codebases.split(","):
        repo = C.repo_of(name)
        if C.split_of(repo) == "held_back":
            refuse_held_back()
        n = 0
        for tid, task in sorted(latest(C.TASKS / f"{C.recipe_name(repo)}.tasks.jsonl").items()):
            if o.only and tid not in o.only.split(","):
                continue
            if describe.pick(tid, repo, o.description_source) is None:
                skipped.append((tid, "no usable description"))
                continue
            if o.limit_per_codebase and n >= o.limit_per_codebase:
                break
            n += 1
            for repeat in range(1, o.repeats + 1):
                for model in o.models.split(","):
                    for arm in o.arms.split(","):
                        rows.append({"task": tid, "arm": arm, "model": model, "repeat": repeat})
    rows.sort(key=lambda r: (r["repeat"], r["task"], r["model"], r["arm"]))
    write_queue(o.out, rows)
    for tid, why in skipped:
        print(f"left out {tid}: {why}", file=sys.stderr)
    print(f"{len(rows)} rows -> {o.out} ({len(skipped)} tasks left out)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
