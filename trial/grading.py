"""Running a codebase's tests in the sandbox and turning the outcome into test ids.

Used by validate.py (reference runs) and run_queue.py (grading an agent's tree). A test id is pytest's node id.
Outcomes: pass, fail (failed in setup, call or teardown), skip, xfail, xpass. Only "pass" counts as passed;
a skipped test is never a passed test.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import shutil
from pathlib import Path

from . import config as C
from . import envs, sandbox


def run_pytest(recipe: envs.Recipe, task: dict, work: Path, tree: Path, user: str, targets: list[str],
               timeout: float, keep: Path | None = None, label: str = "run") -> dict:
    """Run pytest on `targets` inside the tree's sandbox (no network) and return the folded result.
    With `keep`, the raw per-test report (gzipped) and pytest's output tail are saved there under `label`."""
    report = work / "tmp" / "dnp_report.jsonl"
    report.unlink(missing_ok=True)
    ctx = envs.Ctx(recipe, task, task["parent_sha"], tree=tree, work=work, user=user)
    cmd = [tree / ".venv/bin/python", "-m", "pytest", "-p", "dnp_pytest_report", *recipe.pytest_args(ctx),
           "-p", "no:cacheprovider", "-q", *targets]
    env = envs.tree_env(recipe, work, tree, user, {"DNP_REPORT": "/tmp/dnp_report.jsonl", "PYTHONPATH": str(C.BIN)})
    r = sandbox.run(cmd, work=work, user=user, cwd=tree, net=False, env=env, timeout=timeout)
    result = fold(report)
    result.update({"seconds": r["seconds"], "timed_out": r["timed_out"], "returncode": r["returncode"],
                   "tail": (r["stdout"] + r["stderr"])[-3000:], "targets": targets})
    if keep is not None:
        keep.mkdir(parents=True, exist_ok=True)
        if report.exists():
            with report.open("rb") as src, gzip.open(keep / f"{label}.report.jsonl.gz", "wb") as dst:
                shutil.copyfileobj(src, dst)
        (keep / f"{label}.pytest_tail.txt").write_text(result["tail"])
    return result


def fold(report: Path) -> dict:
    """Per-phase report lines -> one outcome per test id, plus collection problems and the session's exit status."""
    phases: dict[str, list[dict]] = {}
    collect_errors, collect_skips, session = [], [], None
    if report.exists():
        with report.open(encoding="utf-8", errors="replace") as fh:
            for line in fh:
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if row.get("kind") == "test":
                    phases.setdefault(row["nodeid"], []).append(row)
                elif row.get("kind") == "collect":
                    (collect_errors if row["outcome"] == "failed" else collect_skips).append(
                        {"nodeid": row["nodeid"], "detail": row.get("detail", "")[-600:]})
                elif row.get("kind") == "session":
                    session = row
    outcomes, skip_reasons, fail_details = {}, {}, {}
    for nodeid, rows in phases.items():
        if any(r["outcome"] == "failed" for r in rows):
            outcomes[nodeid] = "fail"
            fail_details[nodeid] = next(r.get("detail", "") for r in rows if r["outcome"] == "failed")[-600:]
        elif any(r["outcome"] == "skipped" for r in rows):
            skipped = next(r for r in rows if r["outcome"] == "skipped")
            outcomes[nodeid] = "xfail" if skipped.get("wasxfail") else "skip"
            skip_reasons[nodeid] = skipped.get("reason", "")
        elif any(r["when"] == "call" and r["outcome"] == "passed" for r in rows):
            call = next(r for r in rows if r["when"] == "call")
            outcomes[nodeid] = "xpass" if call.get("wasxfail") else "pass"
        else:
            outcomes[nodeid] = "fail"        # no call phase and nothing failed or skipped: the run was cut short
    return {"outcomes": outcomes, "skip_reasons": skip_reasons, "fail_details": fail_details,
            "collect_errors": collect_errors, "collect_skips": collect_skips,
            "exitstatus": session["exitstatus"] if session else None,
            "collected": session["collected"] if session else None, "report_complete": session is not None}


def ids_hash(ids: list[str]) -> str:
    return hashlib.sha256("\n".join(sorted(ids)).encode()).hexdigest()[:16]


def build_sets(parent_runs: list[dict], fix_runs: list[dict]) -> dict:
    """fail-to-pass, pass-to-pass and flaky ids from the reference runs.

    flaky        id whose outcome differs between two runs of the same tree, or that exists in one and not the
                 other (ids that embed an address or a random value). Dropped from both sets.
    fail_to_pass passes in every fix run and does not pass in any parent run (fails, errors, is skipped, or
                 cannot even be collected there).
    pass_to_pass passes in every parent run and every fix run.
    """
    def unstable(runs):
        every = set().union(*(r["outcomes"] for r in runs))
        return {i for i in every if len({r["outcomes"].get(i, "absent") for r in runs}) > 1}

    flaky = unstable(fix_runs) | unstable(parent_runs)
    fix, parent = fix_runs[0]["outcomes"], parent_runs[0]["outcomes"]
    stable = [i for i in fix if i not in flaky]
    f2p = sorted(i for i in stable if fix[i] == "pass" and parent.get(i) != "pass")
    p2p = sorted(i for i in stable if fix[i] == "pass" and parent.get(i) == "pass")
    skipped = sorted(i for i in stable if fix[i] in ("skip", "xfail"))
    return {"fail_to_pass": f2p, "pass_to_pass": p2p, "flaky": sorted(flaky), "skipped_at_fix": skipped,
            "skip_reasons_at_fix": {i: fix_runs[0]["skip_reasons"].get(i, "") for i in skipped},
            "failing_at_fix": sorted(i for i in stable if fix[i] == "fail"),
            "parent_outcome_of_fail_to_pass": {i: parent.get(i, "not_collected") for i in f2p}}


def grade(ids: dict, result: dict) -> dict:
    """Compare a graded run with the task's id sets. `ids` is the grader's private task.json."""
    out = result["outcomes"]
    f2p, p2p = ids["fail_to_pass"], ids["pass_to_pass"]
    f2p_passed = [i for i in f2p if out.get(i) == "pass"]
    p2p_broken = [i for i in p2p if out.get(i) != "pass"]
    counts: dict[str, int] = {}
    for v in out.values():
        counts[v] = counts.get(v, 0) + 1
    return {
        "fail_to_pass_total": len(f2p), "fail_to_pass_passed": len(f2p_passed),
        "fail_to_pass_not_passed": {i: out.get(i, "not_collected") for i in f2p if out.get(i) != "pass"},
        "pass_to_pass_total": len(p2p), "pass_to_pass_broken": len(p2p_broken),
        "pass_to_pass_broken_ids": {i: out.get(i, "not_collected") for i in p2p_broken},
        "fail_to_pass_skipped": sum(out.get(i) in ("skip", "xfail") for i in f2p),
        "pass_to_pass_skipped": sum(out.get(i) in ("skip", "xfail") for i in p2p),
        "skipped_in_graded_run": counts.get("skip", 0) + counts.get("xfail", 0),
        "skipped_at_fix_reference": len(ids.get("skipped_at_fix", [])),
        "graded_run_outcome_counts": counts,
        "graded_run_collect_errors": len(result["collect_errors"]),
        "graded_run_exitstatus": result["exitstatus"], "graded_run_timed_out": result["timed_out"],
        "resolved": bool(f2p) and len(f2p_passed) == len(f2p) and not p2p_broken,
    }
