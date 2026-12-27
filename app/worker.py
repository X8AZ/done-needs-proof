"""One job, start to finish: fetch, compare, re-run in the box, perhaps ask the second vendor, post the check."""

from __future__ import annotations

import json
import logging
import re
import shutil
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

from app import pricing, rules
from app.github import CannotCheck, Checkout, GitHub, GitHubError
from app.review import Review, review
from app.runner import Job, Ran
from app.store import MAX_TRIES

log = logging.getLogger("done-check")


@dataclass
class Outcome:
    """conclusion: success, failure, neutral (this repository makes no claims), or cancelled (could not be checked:
    not a verdict on the change, but GitHub does not let a required check pass on it either)."""
    conclusion: str
    title: str
    lines: list = field(default_factory=list)       # plain sentences for the summary
    report: dict = field(default_factory=dict)      # the checker's own report
    review: Review | None = None


def decide(ran: Ran, refused: list, unapproved: list, opinion: Review, wanted: str) -> tuple[str, str, dict]:
    """(conclusion, title, report). The claims are judged first, and nothing after them can turn a failure around."""
    report, problems = {}, []
    if refused:
        problems.append("refused before running")
    elif ran.status == "limit":
        problems.append(ran.problem)
    else:
        try:
            report = json.loads(ran.stdout)
            n, total = report["counts"], report["total"]
        except (ValueError, KeyError, TypeError):
            problems.append("the checker refused to grade the claims file")
        else:
            if n["FAIL"]:
                problems.append(f"{n['FAIL']} of {total} claims failed")
            if n["UNVERIFIED"]:
                problems.append(f"{n['UNVERIFIED']} of {total} claims not verified")
            if not problems and (ran.exit != 0 or total < 1 or n["PASS"] != len(report["results"])):
                problems.append(f"the checker ended with exit code {ran.exit}")
    if unapproved:
        problems.append(f"{len(unapproved)} change(s) weaken a check and need approval")
    if wanted == "blocking" and not problems and opinion.status != "no_concerns":
        problems.append("the second-vendor review raised concerns" if opinion.status == "concerns"
                        else "the second-vendor review this repository requires did not happen")
    if problems:
        text = "; ".join(problems)
        return "failure", text[0].upper() + text[1:], report
    return "success", f"{report['total']} of {report['total']} claims were re-run and passed", report


def check(settings, github: GitHub, pull: dict, runner, client, work: Path) -> Outcome:
    base_ref, number = pull["base"]["ref"], pull["number"]
    if not pricing.allowed(settings, github.repo, bool(pull["base"]["repo"].get("private"))):
        return Outcome("neutral", "Not checked: no plan covers this private repository",
                       ["Nothing was run. This is not a pass."])
    co = Checkout(github, work / "repo.git")
    base, head = co.fetch(base_ref, number)
    if head != pull["head"]["sha"]:
        raise GitHubError("the pull request moved while it was being fetched")
    tree = co.merge(base, head)
    old_files, new_files = co.files(base), co.files(tree)
    lines = [f"Graded: the result of merging {head[:12]} into {base_ref} at {base[:12]} (tree {tree[:12]}). "
             "Checker, previous claims and configuration come from the base branch."]
    if rules.CLAIMS not in new_files and rules.CLAIMS not in old_files:
        return Outcome("neutral", "This repository makes no claims yet",
                       [f"There is no {rules.CLAIMS} on {base_ref} or in this pull request. Nothing was run. This is not a pass."])
    try:
        config = rules.read_config(co.read(old_files, rules.CONFIG))
    except rules.BadConfig as exc:
        raise CannotCheck(str(exc)) from None

    raw_old, raw_new = co.read(old_files, rules.CLAIMS), co.read(new_files, rules.CLAIMS)
    approvers = github.approvers(pull)
    refused = rules.refused(new_files)
    weakened = rules.needs_approval(old_files, new_files, rules.claims_in(raw_old), rules.claims_in(raw_new),
                                    lambda path: co.read(new_files, path, skip_large=True))
    lines += [f"REFUSED: {p}." for p in refused]
    lines += [f"{'Approved' if approvers else 'NEEDS APPROVAL'}: {p}." for p in weakened]
    lines.append(f"Approved this exact commit, with write access, not the author: {', '.join(approvers) or 'nobody'}.")

    ran = Ran("ran")
    if not refused:
        folder = work / "job"
        co.export(base, old_files, folder / "base")
        co.export(tree, new_files, folder / "change")
        if rules.CLAIMS not in old_files:           # first claims ever: compare with an empty list
            (folder / "base" / rules.CLAIMS).write_text('{"claims": []}')
        (folder / "checker").mkdir()
        shutil.copyfile(settings.checker, folder / "checker/app.py")
        theirs = co.read(old_files, rules.CHECKER)
        if theirs is not None:
            (folder / "checker/base.py").write_bytes(theirs)
        minutes = min(settings.minutes, config["minutes"] or settings.minutes)
        ran = runner.run(Job(folder, approvers, config["require_review"], config["setup"], minutes))
        if ran.status == "broken":
            if ran.problem.startswith("set-up command failed"):
                raise CannotCheck(f"a set-up command of the base branch's {rules.CONFIG} failed, so no claim was run.\n"
                                  + ran.problem)
            raise RuntimeError(f"runner: {ran.problem}")
        lines.append(f"Ran for {ran.seconds:g} s on: {runner.describe()}." + (f" {ran.problem}." if ran.problem else ""))

    unapproved = [] if approvers else weakened
    wanted = config["ai_review"]
    opinion = Review("off")
    if wanted != "off":
        trailers = co.git("log", "--format=%an %ae %(trailers:key=Co-Authored-By,valueonly)", f"{base}..{head}",
                          network=True).decode("utf-8", "replace")
        authors = " ".join(str(c.get("author", "")) for c in rules.claims_in(raw_new).values())
        opinion = review(client, wanted, (raw_new or b"").decode("utf-8", "replace"), ran.stdout,
                         co.diff(base, tree).decode("utf-8", "replace"), f"{trailers} {authors}")
        lines.append(describe_review(opinion, wanted))
    conclusion, title, report = decide(ran, refused, unapproved, opinion, wanted)
    if ran.status == "ran" and not report and ran.stdout:
        lines.append("The checker said:\n" + ran.stdout[-3000:])
    if report:
        c = report.get("checker") or {}
        whose = "the base branch's own copy" if str(c.get("path")).endswith("base.py") else "the app's copy"
        lines.append(f"Checker: done_check {c.get('version')}, {whose}, sha256 {c.get('sha256')}.")
    return Outcome(conclusion, title, lines, report, opinion)


def describe_review(r: Review, wanted: str) -> str:
    who = f"{r.vendor} {r.model_answered or r.model_asked}"
    if r.status == "off":
        return f"Second-vendor review ({wanted}): not done, {r.problem}."
    told = (f"the change declares {', '.join(r.author_vendors)}" if r.author_vendors else
            "the change does not say which vendor's model wrote it, so independence is not shown")
    if r.status == "failed":
        return f"Second-vendor review ({wanted}) by {who}: no result, {r.problem}. ({told})"
    found = "".join(f"\n  - {f}" for f in r.findings)
    return (f"Second-vendor review ({wanted}) by {who} (asked for {r.model_asked}, answer {r.answer_id or 'without id'}; "
            f"{told}): {r.status.replace('_', ' ')}.{found}\n  This opinion does not change any claim's verdict.")


def fenced(text: str) -> str:
    """As a literal block. Claims, output and file names are the author's text: no link, image, mention or heading of
    theirs may take effect in our report."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "?", text)[:60_000]
    fence = "`" * max(4, 1 + max((len(m) for m in re.findall(r"`+", text)), default=0))
    return f"{fence}text\n{text}\n{fence}"


def render(o: Outcome) -> tuple[str, str]:
    """(summary, text) for the check run."""
    rows = [f"{r['verdict']:<11} {r['id']}: {r.get('claim', '')}" + (f"\n            {r['detail']}" if r.get("detail") else "")
            for r in o.report.get("results", [])]
    summary = fenced("\n".join(rows + [""] * bool(rows) + o.lines))
    details = [f"{r['id']}\n  runs: {r['cmd']}\n  exit: {r.get('exit')}\n  stdout: {r.get('stdout_tail', '')}\n"
               f"  stderr: {r.get('stderr_tail', '')}" for r in o.report.get("results", []) if "cmd" in r]
    return summary + "\n\nA pass means each check reproduces, can fail, and was not quietly weakened. It does not mean the " \
        "check is a good test of its sentence: that is still review.", fenced("\n\n".join(details)) if details else ""


def process(settings, store, job: dict, runner, client) -> Outcome | None:
    """Do one job and post its result. Every way out either posts a finished check or puts the job back."""
    github = GitHub(settings, job["installation"], job["repo"])
    work = Path(tempfile.mkdtemp(dir=store.work))
    pull, t0 = None, time.monotonic()
    try:
        pull = github.pull(job["pr"])
        if pull["state"] != "open":
            store.done(job)
            return None
        head, base_ref = pull["head"]["sha"], pull["base"]["ref"]
        if job.get("head") != head:
            # The base branch is part of the name. Check runs belong to a commit, not a pull request, so without it a
            # pass earned against a branch with no claims would count for the same commit against the main one.
            store.note_check(job, github.start_check(f"done-check ({base_ref})", head, "Fetching and re-running."), head)
        try:
            outcome = check(settings, github, pull, runner, client, work)
        except CannotCheck as exc:
            outcome = Outcome("cancelled", "Could not be checked", [str(exc)])
    except Exception as exc:
        log.exception("job %s#%s, try %s", job["repo"], job["pr"], job["tries"])
        if job["tries"] < MAX_TRIES:
            store.retry(job, 20 * job["tries"])
            return None
        if not job.get("check_id"):
            store.done(job)
            return None
        # The reason stays in our log: it may describe our machine, and the check run may be public.
        outcome = Outcome("cancelled", "Could not be checked: a problem on our side",
                          [f"{MAX_TRIES} tries failed ({type(exc).__name__}). This is not a verdict on the change. "
                           "Use Re-run to try again."])
    finally:
        shutil.rmtree(work, ignore_errors=True)
    summary, text = render(outcome)
    try:
        github.finish_check(job["check_id"], outcome.conclusion, outcome.title, summary, text)
    except GitHubError:
        log.exception("could not post the result of %s#%s", job["repo"], job["pr"])
        store.retry(job, 60) if job["tries"] < MAX_TRIES else store.done(job)
        return outcome
    counts = outcome.report.get("counts", {})
    r = outcome.review or Review("off")
    store.record(at=time.time(), repo=job["repo"], pr=job["pr"], head=job["head"],
                 base=(pull or {}).get("base", {}).get("ref", ""), conclusion=outcome.conclusion,
                 seconds=round(time.monotonic() - t0, 1), claims=outcome.report.get("total", 0),
                 failed=counts.get("FAIL", 0), unverified=counts.get("UNVERIFIED", 0), review=r.status,
                 review_vendor=r.vendor, review_model=r.model_answered or r.model_asked)
    store.done(job)
    return outcome


def loop(settings, store, runner, client, wake, stop) -> None:
    while not stop.is_set():
        job = store.take()
        if job is None:
            wake.wait(2)
            wake.clear()
        else:
            try:
                process(settings, store, job, runner, client)
            except Exception:                       # one strange pull request must not end the checking of all others
                log.exception("job %s#%s ended badly", job["repo"], job["pr"])
                store.retry(job, 60) if job["tries"] < MAX_TRIES else store.done(job)
