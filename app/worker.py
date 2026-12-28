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

from app import history, pricing, rules
from app.github import CannotCheck, Checkout, GitHub, GitHubError, as_posted
from app.review import Review, review
from app.runner import Job, Ran
from app.store import MAX_TRIES

log = logging.getLogger("done-check")
MOST_LOGS = 100
MOST_SUMMARY = 64_000       # characters; as_posted cuts at 65,000, and the line about the history has to fit in between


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


def session_logs(co: Checkout, base: str, head: str) -> tuple[list[str], str]:
    """The fingerprints the team gave of its agents' session logs, in `Session-Log:` lines of the commit messages, newest
    first, and what to say about them. The logs themselves are never asked for."""
    given = co.git("log", "--format=%(trailers:key=Session-Log,valueonly)", f"{base}..{head}", network=True, most=1 << 20,
                   cut=True).decode("utf-8", "replace").split("\n")
    given = [g.strip().lower() for g in given if g.strip()]
    good = [g for g in given if re.fullmatch("[0-9a-f]{64}", g)][:MOST_LOGS]
    if not given:
        return [], ""
    return good, (f"Session logs: {len(good)} fingerprint(s) given in the commit messages are kept in the history; nobody here has "
                  "seen the logs." + f" {len(given) - len(good)} more were not usable or too many." * (len(given) > len(good)))


def check(settings, github: GitHub, pull: dict, runner, client, work: Path, facts: dict) -> Outcome:
    """`facts` is filled in on the way, so that the history has what is known even when this ends early."""
    base_ref, number = pull["base"]["ref"], pull["number"]
    if not pricing.allowed(settings, github.repo, bool(pull["base"]["repo"].get("private"))):
        return Outcome("neutral", "Not checked: no plan covers this private repository",
                       ["Nothing was run. This is not a pass."])
    co = Checkout(github, work / "repo.git")
    base, head = co.fetch(base_ref, number)
    if head != pull["head"]["sha"]:
        raise GitHubError("the pull request moved while it was being fetched")
    facts["base_commit"] = base
    facts["logs"], about_logs = session_logs(co, base, head)
    tree = facts["tree"] = co.merge(base, head)
    old_files, new_files = co.files(base), co.files(tree)
    lines = [f"Graded: the result of merging {head[:12]} into {base_ref} at {base[:12]} (tree {tree[:12]}). "
             "Checker, previous claims and configuration come from the base branch."] + [about_logs] * bool(about_logs)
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


def may_stamp(github: GitHub, public: bool) -> bool:
    """Whether this repository's rows may be covered by the outside stamp. Only its default branch is asked, whichever branch
    the pull request is for, and it is asked before the first row is written. What was stamped cannot be called back, so a
    setting that cannot be read counts as a no."""
    try:
        said = rules.read_config(github.on_default_branch(rules.CONFIG))["stamp_history"]
    except rules.BadConfig:
        return False
    return public if said is None else said


def fenced(text: str) -> str:
    """As a literal block. Claims, output and file names are the author's text: no link, image, mention or heading of
    theirs may take effect in our report."""
    text = re.sub(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", "?", text)
    text = re.sub("`{101,}", lambda m: f"[{len(m[0])} backticks]", text)[:60_000]        # or the fence would fill the report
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


def history_note(settings, row: dict, mark: str) -> str:
    """The last paragraph of a check. Whoever keeps it can later show that the row was changed or taken out."""
    n, book = row["seq"], row["book"]
    what = f"row {n} (started)" if row["kind"] == "started" else f"row {n} ({row['body']['conclusion']}; started in row {row['body']['run']})"
    if book == "private":
        after = ("Rows of this repository get no outside stamp (a private one has to ask for it, a public one can refuse), so only this "
                 "line protects it.")
    elif settings.stamper_on():
        after = "It is not stamped yet: until a later stamp is in a Bitcoin block, only this line protects it."
    else:
        after = "This history has no outside stamp, so only this line protects it."
    return f"{history.NOTE}{what} of the app's {book} history, fingerprint `{book}:{n}:{mark}`. {after}"


def process(settings, store, job: dict, runner, client) -> Outcome | None:
    """Do one job and post its result. Every way out either posts a finished check or puts the job back."""
    github = GitHub(settings, job["installation"], job["repo"])
    work = Path(tempfile.mkdtemp(dir=store.work))
    pull, t0, facts = None, time.monotonic(), {}
    try:
        pull = github.pull(job["pr"])
        if pull["state"] != "open":
            store.done(job)
            return None
        head, base_ref = pull["head"]["sha"], pull["base"]["ref"]
        stamped = may_stamp(github, pull["base"]["repo"].get("private") is False)
        # Before any code is fetched or run: from here on this try cannot end without leaving a second row.
        note = history_note(settings, *store.started(job, stamped, head=head, base=base_ref))
        if job.get("head") != head:
            # The base branch is part of the name. Check runs belong to a commit, not a pull request, so without it a
            # pass earned against a branch with no claims would count for the same commit against the main one.
            store.note_check(job, github.start_check(f"done-check ({base_ref})", head,
                                                      "Fetching and re-running." + note), head)
        try:
            outcome = check(settings, github, pull, runner, client, work, facts)
        except CannotCheck as exc:
            outcome = Outcome("cancelled", "Could not be checked", [str(exc)])
    except Exception as exc:
        log.exception("job %s#%s, try %s", job["repo"], job["pr"], job["tries"])
        if job["tries"] < MAX_TRIES:
            store.retry(job, 20 * job["tries"], type(exc).__name__)
            return None
        if not job.get("check_id"):
            store.done(job, type(exc).__name__)
            return None
        # The reason stays in our log: it may describe our machine, and the check run may be public.
        outcome = Outcome("cancelled", "Could not be checked: a problem on our side",
                          [f"{MAX_TRIES} tries failed ({type(exc).__name__}). This is not a verdict on the change. "
                           "Use Re-run to try again."])
    finally:
        shutil.rmtree(work, ignore_errors=True)
    counts = {"total": outcome.report.get("total"), **outcome.report.get("counts", {})}
    counts = {k: v if type(v) is int and 0 <= v < 1 << 31 else 0 for k, v in counts.items()}    # the base branch's checker wrote them
    tally = dict(conclusion=outcome.conclusion, claims=counts["total"], failed=counts.get("FAIL", 0),
                 unverified=counts.get("UNVERIFIED", 0))
    summary, text = render(outcome)
    posted = as_posted(outcome.title, summary[:MOST_SUMMARY], text)
    # The verdict is in the history before anyone sees it. Without a started row (the last try never got that far) there is
    # nothing to record: nothing was fetched or run.
    row = store.verdict(job, history.evidence(outcome.conclusion, **posted), facts.get("logs", []), **tally,
                        **{k: facts[k] for k in ("base_commit", "tree") if k in facts})
    if row is None and "run" in job:                # started, but somebody else has closed it: nobody may see a verdict
        log.error("the run of %s#%s was closed in the history by something else; its result is not posted", job["repo"], job["pr"])
        if job["tries"] < MAX_TRIES:
            store.retry(job, 20 * job["tries"])
            return None
        outcome = Outcome("cancelled", "Could not be checked: a problem on our side")
        tally = dict(conclusion="cancelled", claims=0, failed=0, unverified=0)
        posted = {"summary": "How this run ended could not be written into the app's history, so the result is not shown. This is not a "
                             "verdict on the change. Use Re-run to try again.", "text": ""}
    try:
        github.finish_check(job["check_id"], outcome.conclusion, outcome.title,
                            posted["summary"] + (history_note(settings, *row) if row else ""), posted["text"])
    except GitHubError:
        log.exception("could not post the result of %s#%s", job["repo"], job["pr"])
        store.not_posted(row[0]) if row else None
        store.retry(job, 60) if job["tries"] < MAX_TRIES else store.done(job)
        return outcome
    r = outcome.review or Review("off")
    store.record(at=time.time(), repo=job["repo"], pr=job["pr"], head=job["head"],
                 base=(pull or {}).get("base", {}).get("ref", ""), seconds=round(time.monotonic() - t0, 1), **tally, review=r.status,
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
            except Exception as exc:                # one strange pull request must not end the checking of all others
                log.exception("job %s#%s ended badly", job["repo"], job["pr"])
                why = type(exc).__name__
                store.retry(job, 60, why) if job["tries"] < MAX_TRIES else store.done(job, why)
