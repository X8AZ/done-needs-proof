"""Validate one codebase's candidates and build the grader for each.

    python -m trial.validate CODEBASE [--jobs N] [--limit N] [--only SHA[,SHA...]] [--retry REASON[,REASON...]]
                                      [--parent-runs 1] [--fix-runs 2] [--keep-work]

For every candidate not already decided (the step is resumable: rerun the same command), three reference runs of
the test files the fix changed, each in the sandbox with no network:

    parent tree + the fix's tests     -> what fails before the fix
    fix tree, run 1 and run 2         -> what passes after it, and whether the suite gives the same ids twice

    fail_to_pass  passes in both fix runs, does not pass on the parent
    pass_to_pass  passes on the parent and in both fix runs
    flaky         differs between two runs of the same tree; dropped from both sets and listed

Writes (CODEBASE is the recipe name, e.g. hgrecco_pint):

    trial/tasks/CODEBASE.tasks.jsonl       one record per validated bug
    trial/tasks/CODEBASE.rejected.jsonl    one record, with a reason, per candidate dropped
    trial/tasks/CODEBASE.testids.jsonl.gz  the full id lists (fail_to_pass, pass_to_pass, flaky, skipped)
    PRIVATE/graders/<task_id>/             task.json with the id lists, raw per-test reports, pytest output

Agents are never involved in this step, so it may be run on held-back codebases.
"""
from __future__ import annotations

import argparse
import functools
import gzip
import json
import re
import sys
import time
import traceback
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import config as C
from . import envs, grading, sandbox

NOT_SOURCE = re.compile(r"(^|/)(docs?|doc|examples?|changelog|changes|whatsnew|release|\.github|benchmarks?|asv_bench)(/|$)",
                        re.I)


class Reject(Exception):
    def __init__(self, reason: str, detail: str = ""):
        super().__init__(reason)
        self.reason, self.detail = reason, detail


class Deferred(Exception):
    """Could not be decided for a reason that has nothing to do with the candidate. Nothing is recorded, so the
    next run of the same command tries it again."""


def classify_changes(recipe: envs.Recipe, cand: dict) -> dict:
    """Split the fix commit's changed paths into the fix itself (source) and the held-back part (tests)."""
    clone = C.clone_dir(recipe.repo)
    status = envs.diff_status(recipe.repo, cand["parent_sha"], cand["fix_sha"])
    numstat = {}
    for line in C.sh(["git", "-C", clone, "diff", "--no-renames", "--numstat", cand["parent_sha"], cand["fix_sha"]]).stdout.splitlines():
        a, d, path = line.split("\t", 2)
        numstat[path] = (int(a) if a.isdigit() else 0, int(d) if d.isdigit() else 0)
    tests = [{"path": p, "status": s} for s, p in status if recipe.is_test(p)]
    source = [{"path": p, "status": s, "added": numstat.get(p, (0, 0))[0], "deleted": numstat.get(p, (0, 0))[1]}
              for s, p in status if p.endswith(".py") and not recipe.is_test(p) and not NOT_SOURCE.search(p)]
    other = [p for s, p in status if not recipe.is_test(p) and not p.endswith(".py") and not NOT_SOURCE.search(p)]
    return {"test_changes": tests, "source_files": source, "other_files": other}


def validate_one(recipe: envs.Recipe, cand: dict, opts) -> dict:
    """Returns a task record (with private id lists under "_ids") or raises Reject."""
    t_start = time.time()
    tid = cand["task_id"]
    if not cand.get("parent_sha"):
        raise Reject("no_parent")
    envs.ensure_clone(recipe.repo)
    changes = classify_changes(recipe, cand)
    if not changes["source_files"]:
        raise Reject("no_source_change", "no .py file outside the test suite changed")
    task = {**cand, **changes}
    ctx = envs.Ctx(recipe, task, cand["parent_sha"])
    changed_tests = [c["path"] for c in changes["test_changes"] if c["status"] != "D"]
    targets = recipe.test_targets(ctx, changed_tests)
    if not targets:
        raise Reject("no_test_targets", f"changed test paths: {changed_tests[:8]}")
    task["test_targets"] = targets

    t0 = time.time()
    try:
        env = envs.ensure_env(recipe, ctx)
    except Exception as exc:
        if envs.TRANSIENT.search(str(exc)):       # the package index is refusing requests: decide nothing
            raise Deferred(str(exc)[-300:]) from exc
        raise Reject("env_build_failed", str(exc)[-1500:]) from exc
    env_seconds = round(time.time() - t0, 1)

    keep = C.GRADERS / tid
    timings = {"env_seconds": env_seconds, "env_build_seconds": env["build_seconds"]}
    runs = {"parent": [], "fix": []}
    works = []
    try:
        for side, rev, n in (("parent", cand["parent_sha"], opts.parent_runs), ("fix", cand["fix_sha"], opts.fix_runs)):
            work = sandbox.new_workdir(f"v-{tid}-{side}")
            works.append(work)
            tree = work / recipe.PACKAGE
            t0 = time.time()
            envs.export(recipe.repo, rev, tree)
            if side == "parent":
                envs.overlay_fix_tests(recipe, task, tree)
            try:
                envs.install_tree(recipe, task, rev, work, tree, C.GRADE_USER)
            except Exception as exc:
                raise Reject(f"install_failed_{side}", str(exc)[-1500:]) from exc
            timings[f"{side}_setup_seconds"] = round(time.time() - t0, 1)
            for k in range(n):
                res = grading.run_pytest(recipe, task, work, tree, C.GRADE_USER, targets, recipe.TEST_TIMEOUT,
                                         keep=keep, label=f"ref_{side}_{k + 1}")
                runs[side].append(res)
                if res["timed_out"]:
                    raise Reject("reference_timeout", f"{side} run {k + 1} exceeded {recipe.TEST_TIMEOUT}s")
            timings[f"{side}_run_seconds"] = [r["seconds"] for r in runs[side]]
    finally:
        if not opts.keep_work:
            for work in works:
                sandbox.remove_workdir(work)

    fix1 = runs["fix"][0]
    for k, res in enumerate(runs["fix"], 1):
        if res["collect_errors"]:
            raise Reject("fix_run_collection_error", json.dumps(res["collect_errors"][:3])[:1500])
        if not res["report_complete"] or res["exitstatus"] not in (0, 1):
            if res["exitstatus"] == 5 or (res["report_complete"] and not res["outcomes"]):
                raise Reject("fix_run_collected_nothing", res["tail"][-800:])
            raise Reject("fix_run_incomplete", f"run {k}: exit status {res['exitstatus']}, return code "
                                               f"{res['returncode']}\n{res['tail'][-800:]}")
    sets = grading.build_sets(runs["parent"], runs["fix"])
    if not sets["fail_to_pass"]:
        why = "all changed tests already pass on the parent" if not sets["failing_at_fix"] else \
            f"{len(sets['failing_at_fix'])} tests fail at the fix commit itself"
        raise Reject("no_fail_to_pass", f"{why}; flaky {len(sets['flaky'])}, pass_to_pass {len(sets['pass_to_pass'])}")

    with_tests = {i.split("::", 1)[0] for i in fix1["outcomes"]}
    timings["total_seconds"] = round(time.time() - t_start, 1)
    record = {
        "task_id": tid, "repo": recipe.repo, "split": C.split_of(recipe.repo), "prior_trial": cand["prior_trial"],
        "fix_sha": cand["fix_sha"], "parent_sha": cand["parent_sha"], "fix_date": cand["date"], "date": cand["date"],
        "subject": cand["subject"], "issue_refs": cand["issue_refs"],
        "source_files": changes["source_files"], "source_files_count": len(changes["source_files"]),
        "source_lines_added": sum(s["added"] for s in changes["source_files"]),
        "source_lines_deleted": sum(s["deleted"] for s in changes["source_files"]),
        "other_files": changes["other_files"], "test_changes": changes["test_changes"], "test_targets": targets,
        "targets_without_tests": [t for t in targets if t not in with_tests],
        "fail_to_pass_count": len(sets["fail_to_pass"]), "pass_to_pass_count": len(sets["pass_to_pass"]),
        "flaky_count": len(sets["flaky"]), "skipped_at_fix_count": len(sets["skipped_at_fix"]),
        "failing_at_fix_count": len(sets["failing_at_fix"]),
        "parent_collect_errors": len(runs["parent"][0]["collect_errors"]),
        "fail_to_pass_sample": sets["fail_to_pass"][:20],
        "ids_sha256": {"fail_to_pass": grading.ids_hash(sets["fail_to_pass"]),
                       "pass_to_pass": grading.ids_hash(sets["pass_to_pass"])},
        "reference_runs": {"parent": opts.parent_runs, "fix": opts.fix_runs},
        "env_key": env["key"], "python": env["python"], "exclude_newer": env["exclude_newer"],
        "recipe_version": recipe.version_hash(), "timings": timings, "validated_at": C.now(),
    }
    keep.mkdir(parents=True, exist_ok=True)
    (keep / "task.json").write_text(json.dumps({**record, **sets}, indent=1))
    return record


def write_testids(recipe: envs.Recipe) -> Path:
    """Publish the full id lists for every validated task of this codebase (gzip: the lists are long and repetitive)."""
    out = C.TASKS / f"{recipe.name}.testids.jsonl.gz"
    with gzip.open(out, "wt", encoding="utf-8") as fh:
        for rec in latest(C.TASKS / f"{recipe.name}.tasks.jsonl").values():
            full = json.loads((C.GRADERS / rec["task_id"] / "task.json").read_text())
            fh.write(json.dumps({k: full[k] for k in ("task_id", "fail_to_pass", "pass_to_pass", "flaky",
                                                      "skipped_at_fix", "skip_reasons_at_fix", "failing_at_fix")},
                                sort_keys=True) + "\n")
    return out


def latest(path: Path) -> dict[str, dict]:
    """Last record per task id in a jsonl file."""
    return {r["task_id"]: r for r in C.read_jsonl(path)}


@functools.lru_cache(maxsize=4096)
def load_task(task_id: str) -> dict:
    """The grader's full record (with id lists) for a validated task. Root only. Treat as read-only."""
    return json.loads((C.GRADERS / task_id / "task.json").read_text())


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("codebase")
    ap.add_argument("--jobs", type=int, default=2, help="candidates validated in parallel (default 2)")
    ap.add_argument("--limit", type=int, default=0, help="stop after this many new candidates (newest first)")
    ap.add_argument("--only", default="", help="comma-separated fix sha prefixes")
    ap.add_argument("--retry", default="", help="re-run candidates rejected for these reasons (comma-separated)")
    ap.add_argument("--parent-runs", type=int, default=1)
    ap.add_argument("--fix-runs", type=int, default=2)
    ap.add_argument("--keep-work", action="store_true", help="leave the reference trees in place (debugging)")
    opts = ap.parse_args(argv)
    if opts.fix_runs < 2:
        ap.error("--fix-runs must be at least 2: the second run is what shows the suite is repeatable")

    repo = C.repo_of(opts.codebase)
    recipe = envs.Recipe(repo)
    sandbox.setup_machine(verbose=False)
    tasks_path, rej_path = C.TASKS / f"{recipe.name}.tasks.jsonl", C.TASKS / f"{recipe.name}.rejected.jsonl"
    if opts.retry:
        reasons = set(opts.retry.split(","))
        kept = [r for r in C.read_jsonl(rej_path) if r["reason"] not in reasons]
        rej_path.write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in kept))
    done = set(latest(tasks_path)) | set(latest(rej_path))
    cands = [c for c in C.read_jsonl(C.TASKS / "candidates.jsonl") if c["repo"] == repo]
    if not cands:
        raise SystemExit(f"no candidates for {repo} in trial/tasks/candidates.jsonl (run python -m trial.candidates)")
    todo = [c for c in sorted(cands, key=lambda c: c["date"], reverse=True) if c["task_id"] not in done]
    if opts.only:
        prefixes = tuple(opts.only.split(","))
        todo = [c for c in todo if c["fix_sha"].startswith(prefixes)]
    if opts.limit:
        todo = todo[:opts.limit]
    print(f"{repo}: {len(cands)} candidates, {len(done)} already decided, {len(todo)} to do now, jobs={opts.jobs}", flush=True)

    def work(cand):
        t0 = time.time()
        try:
            return "task", validate_one(recipe, cand, opts)
        except Deferred as d:
            return "deferred", {"task_id": cand["task_id"], "detail": str(d)}
        except Reject as rej:
            reason, detail = rej.reason, rej.detail
        except Exception:
            reason, detail = "error", traceback.format_exc()[-2000:]
        return "rejected", {"task_id": cand["task_id"], "repo": repo, "fix_sha": cand["fix_sha"],
                            "fix_date": cand["date"], "reason": reason, "detail": detail,
                            "seconds": round(time.time() - t0, 1), "at": C.now()}

    t0, n_ok, n_deferred = time.time(), 0, 0
    with ThreadPoolExecutor(max_workers=max(1, opts.jobs)) as pool:
        for fut in as_completed([pool.submit(work, c) for c in todo]):
            kind, rec = fut.result()
            if kind == "deferred":
                n_deferred += 1
                print(f"  deferred {rec['task_id']}  package index unavailable; will be tried again next run", flush=True)
            elif kind == "task":
                n_ok += 1
                C.append_jsonl(tasks_path, rec)
                print(f"  ok       {rec['task_id']}  F2P {rec['fail_to_pass_count']}  P2P {rec['pass_to_pass_count']}  "
                      f"flaky {rec['flaky_count']}  skipped {rec['skipped_at_fix_count']}  {rec['timings']['total_seconds']}s",
                      flush=True)
            else:
                C.append_jsonl(rej_path, rec)
                print(f"  rejected {rec['task_id']}  {rec['reason']}  {rec['seconds']}s", flush=True)
    if latest(tasks_path):
        write_testids(recipe)
    reasons = Counter(r["reason"] for r in latest(rej_path).values())
    print(f"this run: {n_ok} validated, {len(todo) - n_ok - n_deferred} rejected, {n_deferred} deferred "
          f"(package index unavailable) in {time.time() - t0:.0f}s. "
          f"Totals for {repo}: {len(latest(tasks_path))} validated, {sum(reasons.values())} rejected {dict(reasons)}, "
          f"{len(cands) - len(latest(tasks_path)) - sum(reasons.values())} not yet tried")
    return 4 if n_deferred else 0


if __name__ == "__main__":
    sys.exit(main())
