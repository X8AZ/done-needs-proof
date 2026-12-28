"""Find the bug report each fix answers and fetch the reporter's own words from the public GH Archive.

    python -m trial.fetch_issues links                         # git only: which PR and issues each fix points to
    python -m trial.fetch_issues scan [--max-minutes 180] [--max-gb 700] [--workers 2]
                                      [--phases fix,opened,locate,sparse] [--sparse-from 2025-10]
    python -m trial.fetch_issues build                         # trial/tasks/CODEBASE.issues.jsonl, coverage, summary
    python -m trial.fetch_issues status

Why: the GitHub API and github.com pages cannot be reached from the trial machine. GH Archive publishes every
public GitHub event, one gzip JSON-lines file per hour, at https://data.gharchive.org. An IssuesEvent with action
"opened" carries the title and body exactly as first submitted.

How the right hours are found, cheapest first
    fix      the hour each fix reached the main branch (and the next hour if it landed at minute 55 or later).
             GitHub closes the linked issue at that moment, and the "closed" event carries the issue's number,
             text and exact opening time. Until October 2025 the pull request event also carries the body.
    opened   the hour each linked issue was opened, now known exactly.
    sparse   every hour from --sparse-from on, newest month first. From October 2025 the archive's files are small
             and miss many events, so any event about an issue or pull request there is worth having.
    locate   linked issues whose opening time is still unknown. Issue and pull request numbers share one rising
             sequence, so the nearest numbers seen on both sides, and merge dates in git, bracket it; the last commits
             of the pull requests numbered just above it say when in the bracket. Each round scans the likeliest hour; the numbers it shows narrow every bracket for the next round.
One hour is scanned once, for all 14 codebases together: curl | gunzip | grep (or rg), nothing stored but the matching
events. Every finished hour is one line in PRIVATE/issues/scanned.jsonl (bytes, seconds, events), so the step
resumes where it stopped and its cost can be re-counted.

Links, strongest first (field link_kind)
    closes            a closing keyword ("fixes #12") in the fix's commit message, the merge commit, another commit
                      of the same pull request, or the pull request's body; or the project's changelog entry for
                      the pull request names the issue
    closed_with_fix   GitHub closed the issue within 120 seconds of the fix reaching the main branch, the fix names no
                      issue itself, and no other commit landed within four minutes of it
    mentioned_and_closed   the fix mentions the issue without a closing keyword, and it was closed within 48 hours
    refers            the number is only mentioned. Kept in the file, never used as the bug report: a mention is
                      often a related discussion, and a wrong report would make the run meaningless
Numbers that belong to pull requests are removed with `git ls-remote refs/pull/*/head`.
"""
from __future__ import annotations

import argparse
import builtins
import gzip
import hashlib
import json
import re
import shutil
import subprocess
import sys
import threading
import time
from collections import Counter, defaultdict
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config as C

BASE = "https://storage.googleapis.com/data.gharchive.org"
DIR = C.PRIVATE / "issues"
LINKS, EVENTS, SCANNED, PRS = DIR / "links.jsonl", DIR / "events.jsonl", DIR / "scanned.jsonl", DIR / "pulls.json"
LANDINGS, HEADS = DIR / "landings.json", DIR / "heads.json"
MAINLINE = DIR / "mainline.json"
NEIGHBOURS = 40
SCOUT_CLONES = Path("/tmp/claude-0/s/518496990074/scratchpad/big-bets/work/trial/repos")
SUMMARY = C.TASKS / "issues.summary.json"

# Earlier names of the same repositories, as the archive recorded them at the time.
OLD_NAMES = {"pymc-devs/pymc3": "pymc-devs/pymc", "lebigot/uncertainties": "lmfit/uncertainties",
             "newville/lmfit-py": "lmfit/lmfit-py"}
NAMES = {**{r: r for r in C.CODEBASES}, **OLD_NAMES}
BY_LOWER = {k.lower(): v for k, v in NAMES.items()}

CLOSE_WORD = r"(?:fix(?:e[sd])?|close[sd]?|resolve[sd]?)"
REF = r"(?:(?<![\w/])#|(?<![\w/])gh-|https?://github\.com/{repo}/issues/|(?<![\w/]){repo}#)(\d{{1,6}})\b"
CLOSED_WITH_FIX_SECONDS = 120
KEEP = ("IssuesEvent", "IssueCommentEvent", "PullRequestEvent", "PullRequestReviewEvent",
        "PullRequestReviewCommentEvent")


# ---- text -> issue numbers -------------------------------------------------------------------------------

def clean_text(text: str) -> str:
    """Drop what a template wrote rather than a person: HTML comments, and lines that explain the syntax."""
    text = re.sub(r"<!--.*?-->", " ", text or "", flags=re.S)
    return "\n".join(x for x in text.splitlines()
                     if not re.search(r"#1234\b|#NNNN|#xxxx|automatically close|see https://\S*(closing-issues|blog/1506)", x, re.I))


def refs(text: str, repo: str) -> tuple[set[int], set[int]]:
    """(numbers after a closing keyword, all numbers mentioned) in one text."""
    text = clean_text(text)
    one = REF.format(repo=re.escape(repo))
    mentioned = {int(m) for m in re.findall(one, text, re.I)}
    closing = set()
    for m in re.finditer(rf"\b{CLOSE_WORD}\b\s*:?\s*(?:issues?\s*)?((?:{one}(?:\s*(?:,|and|&)\s*)?)+)", text, re.I):
        closing |= {int(x) for x in re.findall(one, m.group(1), re.I)}
    return closing, mentioned


# ---- step 1: links from git ------------------------------------------------------------------------------

def git(clone: Path, *args, check=True, timeout=600) -> str:
    return C.sh(["git", "-C", clone, *args], check=check, timeout=timeout).stdout


def clone_of(repo: str) -> Path:
    for p in (SCOUT_CLONES / repo.replace("/", "_", 1), C.clone_dir(repo)):
        if (p / ".git").exists():
            return p
    raise SystemExit(f"no clone of {repo}")


def pull_numbers(repo: str) -> set[int]:
    cache = json.loads(PRS.read_text()) if PRS.exists() else {}
    if repo not in cache:
        out = C.sh(["git", "ls-remote", f"https://github.com/{repo}", "refs/pull/*/head"], timeout=300).stdout
        cache[repo] = sorted(int(x) for x in re.findall(r"refs/pull/(\d+)/head", out))
        PRS.write_text(json.dumps(cache))
    return set(cache[repo])


def changelog_links(repo: str) -> dict[int, set[int]]:
    """{pull request: issues} from changelogs that name both for each entry (xarray and MDAnalysis do)."""
    out = defaultdict(set)
    clone = clone_of(repo)
    if repo == "pydata/xarray":
        text = git(clone, "show", "HEAD:doc/whats-new.rst")
        for entry in re.split(r"\n(?=- )", text):
            for p in re.findall(r":pull:`(\d+)`", entry):
                out[int(p)] |= {int(i) for i in re.findall(r":issue:`(\d+)`", entry)}
    elif repo == "MDAnalysis/mdanalysis":
        text = git(clone, "show", "HEAD:package/CHANGELOG")
        for entry in re.split(r"\n(?= \* )", text):
            pulls = re.findall(r"\bPR:?\s*#?(\d+)", entry)
            issues = re.findall(r"\bissues?:?\s*#?(\d+)", entry, re.I)
            for p in pulls:
                out[int(p)] |= {int(i) for i in issues}
    return out


def landed_by(clone: Path, shas: list[str]) -> dict[str, dict]:
    """For each commit: the first-parent commit that brought it to the main branch, and its messages."""
    want, out = set(shas), {}
    fp = git(clone, "log", "--first-parent", "--since=2024-09-01", "--format=%H%x02%P%x02%cI%x02%B%x03", "HEAD")
    for chunk in fp.split("\x03"):
        parts = chunk.strip("\n").split("\x02")
        if len(parts) < 4:
            continue
        sha, parents, date, msg = parts[0], parts[1].split(), parts[2], parts[3]
        if sha in want:
            out[sha] = {"landed_sha": sha, "landed_at": date, "how": "direct", "merge_message": "", "sibling_messages": ""}
            want.discard(sha)
        if len(parents) > 1 and want:
            inner = git(clone, "rev-list", f"{parents[0]}..{sha}").split()
            hit = want & set(inner)
            if hit:
                sib = git(clone, "log", "--no-merges", "--format=%B", f"{parents[0]}..{sha}") if len(inner) <= 60 else ""
                for h in hit:
                    out[h] = {"landed_sha": sha, "landed_at": date, "how": "merge", "merge_message": msg, "sibling_messages": sib}
                want -= hit
    return out


def utc(ts: str) -> datetime:
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(timezone.utc)


def iso(d: datetime) -> str:
    return d.strftime("%Y-%m-%dT%H:%M:%SZ")


def cmd_links() -> int:
    DIR.mkdir(parents=True, exist_ok=True)
    cands = defaultdict(list)
    for r in C.read_jsonl(C.TASKS / "candidates.jsonl"):
        cands[r["repo"]].append(r)
    rows = []
    for repo, rs in cands.items():
        clone, prs = clone_of(repo), pull_numbers(repo)
        landed, log = landed_by(clone, [r["fix_sha"] for r in rs]), changelog_links(repo)
        for r in rs:
            msg = git(clone, "log", "-1", "--format=%B", r["fix_sha"])
            subject = msg.splitlines()[0] if msg.strip() else ""
            land = landed.get(r["fix_sha"]) or {"landed_sha": None, "landed_at": git(clone, "log", "-1", "--format=%cI", r["fix_sha"]).strip(),
                                                "how": "not on the main branch", "merge_message": "", "sibling_messages": ""}
            pulls = [int(x) for x in re.findall(r"\(#(\d+)\)", subject) if int(x) in prs]
            m = re.match(r"Merge pull request #(\d+)", land["merge_message"])
            if m:
                pulls.append(int(m.group(1)))
            closes, mentions = defaultdict(set), defaultdict(set)
            for where, text in (("commit message", msg), ("merge commit", land["merge_message"]),
                                ("commit of the same pull request", land["sibling_messages"])):
                c, a = refs(text, repo)
                for n in c - prs:
                    closes[n].add(where)
                for n in a - prs:
                    mentions[n].add(where)
            for p in pulls:
                for n in log.get(p, set()) - prs:
                    closes[n].add("changelog entry of the pull request")
            rows.append({"task_id": r["task_id"], "repo": repo, "fix_sha": r["fix_sha"], "landed_at": iso(utc(land["landed_at"])),
                         "landed_sha": land["landed_sha"], "how": land["how"], "pulls": sorted(set(pulls)),
                         "closes": {str(k): sorted(v) for k, v in sorted(closes.items())},
                         "mentions": {str(k): sorted(v) for k, v in sorted(mentions.items()) if k not in closes}})
        mine = [x for x in rows if x["repo"] == repo]
        print(f"{repo:<28} {len(mine):4d} fixes  with a PR {sum(bool(x['pulls']) for x in mine):4d}  "
              f"closes an issue (git) {sum(bool(x['closes']) for x in mine):4d}  only mentions "
              f"{sum(bool(x['mentions']) and not x['closes'] for x in mine):4d}  how {dict(Counter(x['how'] for x in mine))}", flush=True)
    LINKS.write_text("".join(json.dumps(x, sort_keys=True) + "\n" for x in rows))
    return 0


# ---- step 2: the archive ---------------------------------------------------------------------------------

def hour_key(d: datetime) -> str:
    return f"{d:%Y-%m-%d}-{d.hour}"


def key_time(h: str) -> datetime:
    y, m, d, hh = h.split("-")
    return datetime(int(y), int(m), int(d), int(hh), tzinfo=timezone.utc)


def compact(e: dict) -> dict | None:
    """What is kept of one event: no names of people, only a salted hash that says "same person"."""
    repo = BY_LOWER.get(e.get("repo", {}).get("name", "").lower())
    if not repo or e.get("type") not in KEEP:
        return None
    p = e["payload"]
    pr = p.get("pull_request")
    obj = p.get("issue") or pr
    if not isinstance(obj, dict) or "number" not in obj:
        return None

    def who(u):
        login = (u or {}).get("login")
        return hashlib.sha256(f"dnp-reporter:{login}".encode()).hexdigest()[:12] if login else None
    row = {"id": e.get("id"), "type": e["type"], "action": p.get("action"), "at": e["created_at"], "repo": repo,
           "number": obj["number"], "is_pr": bool(pr) or "pull_request" in obj, "created_at": obj.get("created_at"),
           "closed_at": obj.get("closed_at"), "by": who(obj.get("user") or (e.get("actor") if p.get("action") == "opened" else None))}
    if "title" in obj:
        row.update(title=obj["title"], body=obj.get("body"))
    if e["type"] == "PullRequestEvent":
        row.update(merged_at=obj.get("merged_at"), merge_commit_sha=obj.get("merge_commit_sha"))
    return row


def gunzip_command() -> str:
    """igzip (pip install isal, looked for in PRIVATE/issues/venv) is five times faster; gzip gives the same bytes."""
    py = DIR / "venv" / "bin" / "python"
    return f"{py} -I -m isal.igzip -dc" if py.exists() else "gzip -dc"


SEARCH = "rg -a -N --no-config -F" if shutil.which("rg") else "LC_ALL=C grep -F"      # same lines, rg is faster


def scan_hour(hour: str) -> dict:
    pats = " ".join(f"""-e '"name":"{n}"'""" for n in NAMES)
    sizes = DIR / "tmp" / f"{hour}.size"
    sizes.parent.mkdir(exist_ok=True)
    cmd = (f"set -o pipefail; curl -sS --fail --retry 3 --max-time 300 -w '%{{stderr}}SIZE %{{size_download}} %{{http_code}}\\n' "
           f"'{BASE}/{hour}.json.gz' 2>'{sizes}' | {gunzip_command()} | {{ {SEARCH} {pats} || [ $? = 1 ]; }}")
    t0 = time.time()
    p = subprocess.run(["bash", "-c", cmd], capture_output=True)
    note = sizes.read_text(errors="replace") if sizes.exists() else ""
    sizes.unlink(missing_ok=True)
    m = re.search(r"SIZE (\d+) (\d+)", note)
    size, code = (int(m.group(1)), m.group(2)) if m else (0, "?")
    events = []
    for line in p.stdout.splitlines():
        try:
            row = compact(json.loads(line))
        except (ValueError, KeyError, TypeError):
            continue
        if row:
            events.append({**row, "hour": hour})
    status = "ok" if p.returncode == 0 else ("missing" if code == "404" else "error")
    return {"hour": hour, "status": status, "http": code, "bytes": size, "seconds": round(time.time() - t0, 2),
            "events": events, "detail": "" if status == "ok" else (note + p.stderr.decode(errors="replace"))[-200:]}


def landed_alone(links: list[dict]) -> set[str]:
    """Fixes with no other commit reaching the main branch within four minutes, so that an issue closed at that
    moment can only belong to them. Two pull requests merged together, or one rebased as several commits, fail this."""
    if not MAINLINE.exists():
        MAINLINE.write_text(json.dumps({repo: [x.split() for x in git(clone_of(repo), "log", "--first-parent", "--since=2024-09-01",
                                                                      "--format=%H %ct", "HEAD").splitlines()] for repo in C.CODEBASES}))
    main, out = json.loads(MAINLINE.read_text()), set()
    for x in links:
        t = utc(x["landed_at"]).timestamp()
        if x["landed_sha"] and not any(abs(int(ct) - t) <= 2 * CLOSED_WITH_FIX_SECONDS and sha != x["landed_sha"] for sha, ct in main[x["repo"]]):
            out.add(x["task_id"])
    return out


def lacking(r: dict) -> bool:
    """The archive has no file for this hour, and had had a day to publish it when it was asked for."""
    return r["status"] == "missing" and utc(r["at"]) - key_time(r["hour"]) > timedelta(days=1)


class Store:
    """Everything harvested so far, indexed for planning."""

    def __init__(self):
        self.links = C.read_jsonl(LINKS)
        self.done = {r["hour"] for r in C.read_jsonl(SCANNED) if r["status"] == "ok" or lacking(r)}
        self.tries = Counter(r["hour"] for r in C.read_jsonl(SCANNED) if r["status"] == "error")
        self.located = Counter()               # hours spent on one issue in the locate phase of this process
        self.ids, self.by_num, self.closed = set(), defaultdict(list), defaultdict(list)
        self.landed_alone = landed_alone(self.links)
        self.prs = {k: set(v) for k, v in json.loads(PRS.read_text()).items()}
        for e in C.read_jsonl(EVENTS):
            self.add(e)

    def add(self, e):
        if e["id"] in self.ids:
            return
        self.ids.add(e["id"])
        self.by_num[(e["repo"], e["number"])].append(e)
        if not e["is_pr"] and e.get("closed_at"):
            self.closed[e["repo"]].append((e["closed_at"], e["number"]))

    def created(self, repo, n):
        for e in self.by_num.get((repo, n), ()):
            if e.get("created_at"):
                return e["created_at"]
            if e["type"] in ("IssuesEvent", "PullRequestEvent") and e["action"] == "opened":
                return e["at"]
        return None

    def opened_event(self, repo, n):
        for e in self.by_num.get((repo, n), ()):
            if e["type"] == "IssuesEvent" and e["action"] == "opened":
                return e
        return None

    def linked(self, x) -> tuple[dict[int, dict], dict[int, set]]:
        """(issues this fix answers {number: {kind, evidence}}, issues it only mentions)."""
        repo, prs = x["repo"], self.prs[x["repo"]]
        found = {int(n): {"kind": "closes", "evidence": set(v)} for n, v in x["closes"].items()}
        mentions = {int(n): set(v) for n, v in x["mentions"].items()}
        for p in x["pulls"]:
            for e in self.by_num.get((repo, p), ()):
                if e.get("body"):
                    c, a = refs((e.get("title") or "") + "\n" + e["body"], repo)
                    for n in c - prs:
                        found.setdefault(n, {"kind": "closes", "evidence": set()})["evidence"].add("body of the pull request")
                    for n in a - prs - set(found):
                        mentions.setdefault(n, set()).add("body of the pull request")
        t = utc(x["landed_at"])
        stated = bool(found)
        for closed_at, n in self.closed[repo]:
            if n not in prs and abs((utc(closed_at) - t).total_seconds()) <= CLOSED_WITH_FIX_SECONDS:
                # timing alone counts only if the fix names no issue itself and nothing else landed around then
                if n in found or (not stated and x["task_id"] in self.landed_alone):
                    found.setdefault(n, {"kind": "closed_with_fix", "evidence": set()})["evidence"].add("closed when the fix landed")
            if n in mentions and n not in found and -3600 <= (utc(closed_at) - t).total_seconds() <= 48 * 3600:
                found[n] = {"kind": "mentioned_and_closed", "evidence": mentions[n] | {"closed within two days of the fix"}}
        # an issue opened after the fix landed cannot be the report it answers
        for n in list(found):
            c = self.created(repo, n)
            if c and utc(c) > t:
                del found[n]
        return found, {n: v for n, v in mentions.items() if n not in found}


def plan_fix(s: Store, o) -> list[str]:
    hours = []
    for x in s.links:
        t = utc(x["landed_at"])
        hours.append(hour_key(t))
        if t.minute >= 55:
            hours.append(hour_key(t + timedelta(hours=1)))
    return sorted(set(hours), key=key_time, reverse=True)


def plan_opened(s: Store, o) -> list[str]:
    hours = set()
    for x in s.links:
        for n in s.linked(x)[0]:
            c = s.created(x["repo"], n)
            if c and not s.opened_event(x["repo"], n) and utc(c).year >= 2015:
                t = utc(c)
                hours.add(hour_key(t))
                if t.minute == 59 and t.second >= 55:
                    hours.add(hour_key(t + timedelta(hours=1)))
    return sorted(hours, key=key_time, reverse=True)


def plan_sparse(s: Store, o) -> list[str]:
    now = datetime.now(timezone.utc)
    if o.sparse_months:
        out = []
        for ym in o.sparse_months.split(","):
            t = datetime(*map(int, ym.split("-")), 1, tzinfo=timezone.utc)
            while f"{t:%Y-%m}" == ym and t < now:
                out.append(hour_key(t))
                t += timedelta(hours=1)
        return out
    y, m = map(int, o.sparse_from.split("-"))
    start, t = datetime(y, m, 1, tzinfo=timezone.utc), max(utc(x["landed_at"]) for x in s.links)
    out = []
    while t >= start:
        out.append(hour_key(t))
        t -= timedelta(hours=1)
    return out


def landings() -> dict[str, list[tuple[int, datetime]]]:
    """{repo: [(n, t)]}: pull request n was on the main branch by t, so every number below n was given out before t."""
    if not LANDINGS.exists():
        out = {}
        for repo in C.CODEBASES:
            log = git(clone_of(repo), "log", "--first-parent", "--since=2015-01-01", "--format=%cI%x02%s", "HEAD")
            out[repo] = [(int(m.group(1) or m.group(2)), date) for date, _, subj in (x.partition("\x02") for x in log.splitlines())
                         if (m := re.search(r"^Merge pull request #(\d+)|\(#(\d+)\)\s*$", subj))]
        LANDINGS.write_text(json.dumps(out))
    return {k: [(n, utc(t)) for n, t in v] for k, v in json.loads(LANDINGS.read_text()).items()}


def push_dates(wanted: dict[str, set[int]]) -> dict[str, dict[int, datetime]]:
    """{repo: {n: date of the last commit pushed to pull request n}} for the pull requests numbered just above the
    wanted issues. Most pull requests are opened minutes after their last commit, so the earliest of these dates is
    close above the time the issue was opened (median 6 hours for sympy, 16 for xarray, on issues with known times)."""
    cache = json.loads(HEADS.read_text()) if HEADS.exists() else {}
    prs = json.loads(PRS.read_text())
    for repo, ns in wanted.items():
        have = cache.setdefault(repo, {})
        need = sorted(p for p in prs[repo] if str(p) not in have and any(n < p <= n + NEIGHBOURS for n in ns))
        if not need:
            continue
        d = DIR / "heads" / repo.replace("/", "_", 1)
        if not d.exists():
            C.sh(["git", "init", "-q", "--bare", d])
        for i in range(0, len(need), 400):
            C.sh(["git", "-C", d, "fetch", "-q", "--depth=1", "--filter=tree:0", "--no-tags", f"https://github.com/{repo}",
                  *[f"+refs/pull/{p}/head:refs/p/{p}" for p in need[i:i + 400]]], timeout=900)
        for line in git(d, "for-each-ref", "--format=%(refname:lstrip=2) %(committerdate:iso-strict)", "refs/p").splitlines():
            n, date = line.split()
            have[n] = date
    HEADS.write_text(json.dumps(cache))
    return {repo: {int(n): utc(t) for n, t in v.items()} for repo, v in cache.items()}


def brackets(s: Store) -> list[dict]:
    """For each linked issue with an unknown opening time: the hours it can have been opened in, and a best guess."""
    known, hi_git, out, seen = defaultdict(list), landings(), [], set()
    for (repo, n) in s.by_num:
        c = s.created(repo, n)
        if c:
            known[repo].append((n, utc(c)))
    for v in known.values():
        v.sort()
    for x in s.links:
        repo = x["repo"]
        for n in s.linked(x)[0]:
            if s.created(repo, n) or (repo, n) in seen:
                continue
            seen.add((repo, n))
            below, above = [k for k in known[repo] if k[0] < n][-1:], [k for k in known[repo] if k[0] > n][:1]
            if not below:
                out.append({"repo": repo, "issue": n, "lo": None, "hi": None, "guess": None})
                continue
            (n0, lo) = below[0]
            n1, hi = above[0] if above else (None, utc(x["landed_at"]))
            guess = lo + (hi - lo) * ((n - n0) / (n1 - n0)) if n1 else hi
            hi = min([hi, utc(x["landed_at"])] + [t for m, t in hi_git[repo] if m > n and t > lo])
            out.append({"repo": repo, "issue": n, "lo": lo, "hi": hi, "guess": min(guess, hi)})
    wanted = defaultdict(set)
    for b in out:
        wanted[b["repo"]].add(b["issue"])
    pushed = push_dates(wanted)
    for b in out:
        near = [t for n, t in pushed.get(b["repo"], {}).items() if b["issue"] < n <= b["issue"] + NEIGHBOURS]
        if b["lo"] and near and b["lo"] <= min(near) <= b["hi"]:
            b["guess"] = min(near)
    return out


def plan_locate(s: Store, o) -> list[str]:
    """One hour per unlocated issue per round: the unscanned hour of its bracket nearest to the guess, looking back in
    time first, because the guess is usually a little late. Every scanned hour adds known numbers for all codebases, which narrows the brackets for the next round. Issues
    whose bracket lies wholly after --locate-until are left to the sparse phase: there most events are missing."""
    picks = []
    y, m = map(int, o.locate_until.split("-"))
    until = datetime(y, m, 1, tzinfo=timezone.utc)
    for b in brackets(s):
        if not b["lo"] or b["lo"] >= until or b["lo"].year < 2015 or s.located[(b["repo"], b["issue"])] >= o.hours_per_issue:
            continue
        lo, hi, g = (d.replace(minute=0, second=0, microsecond=0) for d in (b["lo"], b["hi"], b["guess"]))
        width = int((hi - lo).total_seconds() // 3600) + 1
        if sum(hour_key(lo + timedelta(hours=k)) not in s.done for k in range(width)) > o.max_bracket:
            continue
        for k in range(width):
            h = next((hour_key(t) for t in (g - timedelta(hours=k), g + timedelta(hours=k)) if lo <= t <= hi and hour_key(t) not in s.done
                      and s.tries[hour_key(t)] < 3), None)
            if h:
                picks.append(h)
                s.located[(b["repo"], b["issue"])] += 1
                break
    return list(dict.fromkeys(picks))


PLANS = {"fix": plan_fix, "opened": plan_opened, "sparse": plan_sparse, "locate": plan_locate}


def cmd_scan(o) -> int:
    s = Store()
    t0, gb0 = time.time(), 0.0
    stop, lock = "", threading.Lock()
    log = lambda m: print(f"{C.now()} {m}", flush=True)
    log(f"start: {len(s.links)} fixes, {len(s.done)} hours already scanned; gunzip: {gunzip_command()}")
    for phase in o.phases.split(","):
        for round_ in range(1, {"opened": 4, "locate": o.hours_per_issue + 1}.get(phase, 2)):        # new events can reveal new hours
            todo = [h for h in PLANS[phase](s, o) if h not in s.done and s.tries[h] < 3]
            log(f"phase {phase} round {round_}: {len(todo)} hours to scan")
            if not todo:
                break
            it, running, n = iter(todo), set(), 0
            with ThreadPoolExecutor(max_workers=o.workers) as pool:
                while True:
                    stop = ("time budget" if (time.time() - t0) / 60 >= o.max_minutes else
                            "gigabyte budget" if gb0 >= o.max_gb else "stop file" if (DIR / "STOP").exists() else "")
                    while not stop and len(running) < o.workers:
                        h = next(it, None)
                        if h is None:
                            break
                        running.add(pool.submit(scan_hour, h))
                    if not running:
                        break
                    finished, running = wait(running, return_when=FIRST_COMPLETED)
                    for f in finished:
                        r = f.result()
                        events = r.pop("events")
                        with EVENTS.open("a", encoding="utf-8") as fh:
                            fh.writelines(json.dumps(e, sort_keys=True) + "\n" for e in events)
                        C.append_jsonl(SCANNED, {**r, "events": len(events), "phase": phase, "at": C.now()})
                        for e in events:
                            s.add(e)
                        (s.done.add(r["hour"]) if r["status"] != "error" else s.tries.update([r["hour"]]))
                        gb0 += r["bytes"] / 1e9
                        n += 1
                        if r["status"] != "ok":
                            log(f"  {r['hour']}: {r['status']} {r['detail'][:120]!r}")
                        if n % 100 == 0:
                            log(f"  {phase} {n}/{len(todo)}  {gb0:.1f} GB  {(time.time() - t0) / 60:.1f} min  {len(s.ids)} events")
            log(f"phase {phase} round {round_} ended: {n} hours, {gb0:.1f} GB so far, {(time.time() - t0) / 60:.1f} min")
            if stop:
                log(f"stopped: {stop}")
                return 0
    log("all planned phases finished")
    return 0


# ---- step 3: what goes into the repository ---------------------------------------------------------------

# Wording that offers a fix. Together with the code matches of describe.leak_check it sets reporter_gives_fix.
OFFERS_FIX = [
    ("a heading that announces a fix", r"^\s*(?:#+|\*\*)\s*(?:(?!describe|other|alternative)\w+\s+){0,2}(?:fix|solution|patch|resolution)(?:es|s)?\b(?!\s+you'd)"),
    ("a suggested fix in words", r"\b(?:suggest(?:ed|ion)|propos(?:ed|al)|possible|potential|recommended|simple|easy|obvious|minimal|likely|"
                                 r"one[- ]line)\s+(?:\w+\s+)?(?:fix|solution|patch|change)\b"),
    ("says what would fix it", r"\b(?:the\s+)?(?:fix|solution)\s+(?:is|would be|could be|should be|might be|may be|seems)\b"),
    ("says what would fix it", r"\b(?:can|could|would|should|might|may|is|be)\s+(?:be\s+)?(?:easily\s+)?(?:fixed|solved|resolved)\s+(?:by|with|if)\b"),
    ("says what the code should be instead", r"\bshould\s+(?:probably\s+|instead\s+|just\s+)?be\s+(?:changed|replaced|rewritten|modified)\b"),
    ("says a change of the code fixes it", r"\b(?:chang|replac|add|remov|modify|patch)ing\b[^.\n]{0,120}\b(?:fix(?:e[sd])?|(?:re)?solve[sd]?)\b"),
    ("contains a diff", r"^```(?:diff|patch)|^(?:@@ -\d+|diff --git|\+\+\+ [ab]/)"),
]
CODE_MATCH = ("added source line quoted", "run of 8 tokens", "name introduced by the fix")


def code_matches(text: str, d: dict) -> list[str]:
    """The fix's own code in the report. Stricter than describe.leak_check, which exists to reject a model's draft and
    may be wrong for free: here code that was already in the unfixed files or that the tests need does not count
    (reporters paste the code they ran), nor do ordinary words that the fix uses in a comment."""
    from .describe import IDENT, NGRAM, TOKEN, _added_removed, _squash
    added, tests = _added_removed(d["source"])[0], _added_removed(d["tests"])[0]
    old, report, out = _squash(d["parent_source_text"]), _squash(text), []
    in_tests = {_squash(x) for x in tests}
    for line in added:
        q = _squash(line)
        if len(q) >= 15 and re.search(r"[(\[=]", q) and not q.startswith("#") and q not in old and q not in in_tests and q in report:
            out.append(f"added source line quoted verbatim: {q[:80]}")

    def grams(lines):
        for line in lines:
            toks = TOKEN.findall(line)
            for i in range(len(toks) - NGRAM + 1):
                g = tuple(toks[i:i + NGRAM])
                if sum(bool(IDENT.fullmatch(t)) for t in g) >= 3:
                    yield g
    new = set(grams(added)) - set(grams(d["parent_source_text"].splitlines())) - set(grams(tests))
    hit = next((g for g in grams(text.splitlines()) if g in new), None)
    if hit:
        out.append("run of 8 tokens shared with an added source line: " + " ".join(hit)[:80])
    code = "\n".join(re.sub(r"(?:^|\s)#.*", "", x) for x in added)
    names = {i for i in IDENT.findall(code) if len(i) >= 5} - set(IDENT.findall(d["parent_source_text"])) - set(IDENT.findall("\n".join(tests)))
    names -= set(dir(builtins))
    for n in sorted(names):
        code_like = re.search(r"\w_\w|[a-z][A-Z]|^_", n)
        defined = re.search(rf"\b(?:def|class)\s+{n}\b|^\s*(?:self\.)?{n}\s*(?::[^=\n]*)?=(?!=)", code, re.M)
        used = rf"(?<!\w){n}(?!\w)" if code_like else rf"[`.]{n}\b|(?<!\w){n}(?:\(|\s?=)" if defined else None
        if used and re.search(used, text):
            out.append(f"name introduced by the fix: {n}")
    return out


def gives_fix(text: str, code_reasons: list[str]) -> list[str]:
    """Why this report is counted as giving the fix away: the fix's own code, or wording that offers a fix. A
    suggestion counts whether or not it is the one the maintainers adopted."""
    why = list(code_reasons)
    for label, pat in OFFERS_FIX:
        m = re.search(pat, text, re.I | re.M)
        if m:
            why.append(f"{label}: {' '.join(m.group(0).split())[:100]!r}")
    return why


PRIVATE = [
    # the account name in a home folder, in the forms reporters paste: /home/x, /Users/x, C:\\Users\\x, C:/Users/x
    (re.compile(r"((?:/home/|/Users/))(?!(?:user|runner|USER)(?![\w.-]))[A-Za-z0-9][\w.-]*"), r"\1user"),
    (re.compile(r"([A-Za-z]:(?:\\{1,4}|/)Users(?:\\{1,4}|/))(?!Public(?!\w))(?:[^\\/:*?\"<>|\r\n']{1,40}(?=\\|/)|[\w.-]+)", re.I), r"\1user"),
    (re.compile(r"\b[\w.+-]+@[\w-]+(?:\.[\w-]+)*\.(?:com|org|net|edu|gov|io|ac|uk|de|fr|ch|nl|eu|ca|au|jp|cn|in|br|it|es|se|no|dk|fi|at|be|pl|cz|ru|us|me|info)\b", re.I),
     "user@example.org"),
]


def anonymise(text: str) -> tuple[str, int]:
    """(text, replacements). Account names in home folders and email addresses are replaced before anything is stored:
    these reports are kept in a public repository, and neither matters to the bug."""
    n = 0
    for pat, repl in PRIVATE:
        text, k = pat.subn(repl, text or "")
        n += k
    return text, n


def fix_link_edits(text: str, repo: str, pulls: list[int], shas: list[str]) -> list[dict]:
    """References to the fixing pull request or commit, to be cut from what an agent is shown. The stored title and
    body stay as the archive has them, apart from anonymise(); describe.py applies these edits and nothing else."""
    pats = []
    for n in pulls:
        pats += [rf"https?://github\.com/{re.escape(repo)}/pull/{n}\b(?:/\w+)?(?:#[\w-]+)?", rf"(?<![\w/])(?:{re.escape(repo)})?#{n}\b",
                 rf"(?<![\w/])gh-{n}\b"]
    for sha in shas:
        pats.append(rf"(?:https?://github\.com/{re.escape(repo)}/commit/)?\b{sha[:7]}[0-9a-f]*\b")
    found = dict.fromkeys(m.group(0) for p in pats for m in re.finditer(p, text or "", re.I))
    return [{"find": f, "replace": "[link removed]", "why": "points to the fix"} for f in sorted(found, key=len, reverse=True)]


def fix_view(repo: str, x: dict, parent: str) -> tuple[dict, dict]:
    """(task-like record, diffs) for describe.leak_check, from git alone, so it works before a bug is validated."""
    from .mine_tasks import TEST
    clone = clone_of(repo)
    names = git(clone, "diff", "--no-renames", "--name-status", parent, x["fix_sha"]).splitlines()
    files = [tuple(n.split("\t", 1)) for n in names if "\t" in n]
    code = [(st, p) for st, p in files if p.endswith((".py", ".pyx", ".pxd", ".pyi", ".c", ".h", ".lark"))]
    src, tests = [(st, p) for st, p in code if not TEST.search(p)], [(st, p) for st, p in code if TEST.search(p)]

    def diff(paths):
        return git(clone, "diff", "--no-renames", parent, x["fix_sha"], "--", *paths) if paths else ""
    before = "".join(git(clone, "show", f"{parent}:{p}", check=False) for st, p in src if st != "A")
    task = {"source_files": [{"path": p, "status": st} for st, p in src], "test_changes": [{"path": p, "status": st} for st, p in tests]}
    return task, {"source": diff([p for _, p in src]), "tests": diff([p for _, p in tests]), "message": "", "parent_source_text": before}


def prefetch(repo: str, pairs: list[tuple[str, str]]) -> None:
    """The clones hold no file contents: ask for all the blobs these diffs need in a few requests."""
    clone, want = clone_of(repo), set()
    for parent, sha in pairs:
        for line in git(clone, "diff", "--no-renames", "--raw", "--abbrev=40", parent, sha).splitlines():
            _, _, a, b, _ = line.split("\t")[0].split()
            want |= {h for h in (a, b) if set(h) != {"0"}}
    p = subprocess.run(["git", "--no-lazy-fetch", "-C", str(clone), "cat-file", "--batch-check"], input="\n".join(sorted(want)),
                       capture_output=True, text=True)
    missing = [w.split()[0] for w in p.stdout.splitlines() if w.endswith(" missing")] if p.returncode == 0 else sorted(want)
    for i in range(0, len(missing), 2000):
        C.sh(["git", "-C", clone, "-c", "fetch.negotiationAlgorithm=noop", "fetch", "origin", "--no-tags", "--no-write-fetch-head",
              "--recurse-submodules=no", "--filter=blob:none", "--stdin"], input="\n".join(missing[i:i + 2000]) + "\n", timeout=1800)


def issue_file(repo: str) -> Path:
    return C.TASKS / f"{C.recipe_name(repo)}.issues.jsonl"


def text_of(s: Store, repo: str, n: int) -> dict | None:
    """The issue's text: as first submitted if the archive has the "opened" event, else its earliest later copy."""
    e = s.opened_event(repo, n)
    if e and e.get("title"):
        return {"title": e["title"], "body": e.get("body") or "", "text_source": "opened_event", "text_as_of": e["at"], "source_hour": e["hour"]}
    later = sorted((e for e in s.by_num.get((repo, n), ()) if e.get("title") and not e["is_pr"]), key=lambda e: e["at"])
    if later:
        e = later[0]
        return {"title": e["title"], "body": e.get("body") or "", "text_source": "later_copy", "text_as_of": e["at"], "source_hour": e["hour"]}
    return None


def why_missing(s: Store, repo: str, n: int, unscanned: dict) -> str:
    c = s.created(repo, n)
    if not c:
        left = unscanned.get((repo, n))
        if left == 0:
            return "every hour it can have been opened in was scanned, and the archive has no event for it"
        return ("opening time not found: its bracket still has unscanned hours (budget)" if left
                else "opening time cannot be bracketed (number out of sequence, or older than any number seen)")
    if utc(c).year < 2015:
        return "opened before 2015 (the archive has no issue text then)"
    return ("its hour was scanned but the archive has no event for it" if hour_key(utc(c)) in s.done else "its hour was not scanned")


def cmd_build() -> int:
    from . import describe
    s = Store()
    cands = {r["task_id"]: r for r in C.read_jsonl(C.TASKS / "candidates.jsonl")}
    by_repo = defaultdict(list)
    for x in s.links:
        by_repo[x["repo"]].append(x)
    coverage, totals, unscanned = [], {}, {}
    for b in brackets(s):
        if b["lo"] and b["lo"] <= b["hi"]:
            t0 = b["lo"].replace(minute=0, second=0, microsecond=0)
            unscanned[(b["repo"], b["issue"])] = sum(hour_key(t0 + timedelta(hours=k)) not in s.done
                                                     for k in range(int((b["hi"] - t0).total_seconds() // 3600) + 1))
    for repo, xs in sorted(by_repo.items(), key=lambda kv: kv[0].lower()):
        rows, need = [], []
        for x in xs:
            found, mentions = s.linked(x)
            author = next((e["by"] for p in x["pulls"] for e in s.by_num.get((repo, p), ()) if e.get("by") and e["is_pr"]), None)
            got = 0
            missing = {}
            for n, link in sorted(found.items()):
                t = text_of(s, repo, n)
                if not t:
                    missing[str(n)] = why_missing(s, repo, n, unscanned)
                    continue
                (title, k1), (body, k2) = anonymise(t["title"]), anonymise(t["body"])
                t = {**t, "title": title, "body": body, "private_details_replaced": k1 + k2}
                created = s.created(repo, n)
                by = next((e["by"] for e in s.by_num[(repo, n)] if e.get("by")), None)
                rows.append({"task_id": x["task_id"], "repo": repo, "issue": n, "url": f"https://github.com/{repo}/issues/{n}",
                             "link_kind": link["kind"], "link_evidence": sorted(link["evidence"]), "opened_at": created, **t,
                             "hours_open_before_fix": round((utc(x["landed_at"]) - utc(created)).total_seconds() / 3600, 1) if created else None,
                             "reporter_wrote_the_fix": (by == author) if by and author else None,
                             "edits_title": fix_link_edits(t["title"], repo, x["pulls"], [x["fix_sha"]] + [x["landed_sha"]] * bool(x["landed_sha"])),
                             "edits_body": fix_link_edits(t["body"], repo, x["pulls"], [x["fix_sha"]] + [x["landed_sha"]] * bool(x["landed_sha"]))})
                got += 1
            if got:
                need.append(x)
            status = "report_found" if got else ("issue_linked_but_no_text" if found else "only_mentions" if mentions else "no_issue_linked")
            coverage.append({"task_id": x["task_id"], "repo": repo, "split": cands[x["task_id"]]["split"], "fix_month": x["landed_at"][:7],
                             "status": status, "issues_linked": sorted(found), "issues_with_text": got, "missing": missing,
                             "mentioned_only": sorted(mentions), "pulls": x["pulls"]})
        prefetch(repo, [(cands[x["task_id"]]["parent_sha"], x["fix_sha"]) for x in need])
        sharing = Counter(r["issue"] for r in rows)
        for r in rows:
            r["bugs_sharing_this_issue"] = sharing[r["issue"]]       # several candidates can be commits of one pull request
        views = {}
        for x in need:
            views[x["task_id"]] = fix_view(repo, x, cands[x["task_id"]]["parent_sha"])
        for r in rows:
            text = r["title"] + "\n" + r["body"]
            reasons = describe.leak_check(text, *views[r["task_id"]])
            r["gives_fix_reasons"] = gives_fix(text, code_matches(text, views[r["task_id"]][1]))
            r["reporter_gives_fix"] = bool(r["gives_fix_reasons"])
            r["other_leak_notes"] = [q for q in reasons if not q.startswith(CODE_MATCH)]
        issue_file(repo).write_text("".join(json.dumps(r, sort_keys=True) + "\n" for r in rows))
        mine = [c for c in coverage if c["repo"] == repo]
        hit = {r["task_id"] for r in rows}
        totals[repo] = {"candidates": len(mine), "with_original_report": len(hit), "share": round(len(hit) / len(mine), 3),
                        "text_as_first_opened": len(hit - {r["task_id"] for r in rows if r["text_source"] != "opened_event"}),
                        "reporter_gives_fix": len({r["task_id"] for r in rows if r["reporter_gives_fix"]}),
                        "report_shared_with_another_bug": len({r["task_id"] for r in rows if r["bugs_sharing_this_issue"] > 1}),
                        "issue_linked_but_no_text": sum(c["status"] == "issue_linked_but_no_text" for c in mine),
                        "only_mentions": sum(c["status"] == "only_mentions" for c in mine),
                        "no_issue_linked": sum(c["status"] == "no_issue_linked" for c in mine)}
        print(repo, json.dumps(totals[repo]), flush=True)
    (C.TASKS / "issues.coverage.jsonl").write_text("".join(json.dumps(c, sort_keys=True) + "\n" for c in coverage))
    scanned = C.read_jsonl(SCANNED)
    with gzip.GzipFile(C.TASKS / "issues.scanned_hours.jsonl.gz", "wb", mtime=0) as fh:
        fh.write("".join(json.dumps({k: r[k] for k in ("hour", "status", "bytes", "seconds", "events", "phase", "at")}) + "\n" for r in scanned).encode())
    everything = {k: sum(t[k] for t in totals.values()) for k in next(iter(totals.values())) if k != "share"}
    everything["share"] = round(everything["with_original_report"] / everything["candidates"], 3)
    summary = {"written": C.now(), "total": everything, "codebases": totals,
               "issues_linked_without_text_by_reason": dict(Counter(v for c in coverage for v in c["missing"].values())),
               "archive": {"hours_the_archive_lacks_by_month": dict(sorted(Counter(r["hour"][:7] for r in scanned if lacking(r)).items())),
                           "hours_ok": sum(r["status"] == "ok" for r in scanned), "hours_missing": sum(lacking(r) for r in scanned),
                           "hours_error_attempts": sum(r["status"] == "error" for r in scanned),
                           "gigabytes": round(sum(r["bytes"] for r in scanned) / 1e9, 1),
                           "stream_minutes_summed_over_workers": round(sum(r["seconds"] for r in scanned) / 60, 1),
                           "by_phase": {ph: {"hours": sum(r["phase"] == ph for r in scanned),
                                             "gigabytes": round(sum(r["bytes"] for r in scanned if r["phase"] == ph) / 1e9, 1)}
                                        for ph in dict.fromkeys(r["phase"] for r in scanned)}}}
    SUMMARY.write_text(json.dumps(summary, indent=1) + "\n")
    print(json.dumps(everything), json.dumps(summary["archive"]), json.dumps(summary["issues_linked_without_text_by_reason"]), sep="\n")
    return 0


def cmd_status() -> int:
    s, scanned = Store(), C.read_jsonl(SCANNED)
    linked = {x["task_id"]: s.linked(x)[0] for x in s.links}
    repo_of = {x["task_id"]: x["repo"] for x in s.links}
    print(f"hours {len(scanned)}  {sum(r['bytes'] for r in scanned) / 1e9:.1f} GB  events {len(s.ids)}")
    for repo in C.CODEBASES:
        ts = [t for t in linked if repo_of[t] == repo]
        print(f"{repo:<28} {len(ts):4d} fixes  linked {sum(bool(linked[t]) for t in ts):4d}  "
              f"with text {sum(any(text_of(s, repo, n) for n in linked[t]) for t in ts):4d}  "
              f"as opened {sum(any(s.opened_event(repo, n) for n in linked[t]) for t in ts):4d}")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("links", "build", "status"):
        sub.add_parser(name)
    p = sub.add_parser("scan")
    p.add_argument("--max-minutes", type=float, default=180)
    p.add_argument("--max-gb", type=float, default=700)
    p.add_argument("--workers", type=int, default=2, choices=(1, 2))
    p.add_argument("--phases", default="fix,opened,locate,opened,sparse,opened")
    p.add_argument("--sparse-from", default="2025-10")
    p.add_argument("--sparse-months", default="", help="comma-separated YYYY-MM: scan these months instead, in this order")
    p.add_argument("--hours-per-issue", type=int, default=30, help="locate: hours scanned per issue at most")
    p.add_argument("--max-bracket", type=int, default=100000, help="locate: leave out issues with more unscanned hours than this")
    p.add_argument("--locate-until", default="2026-04")
    o = ap.parse_args(argv)
    if o.cmd == "links":
        return cmd_links()
    if o.cmd == "scan":
        return cmd_scan(o)
    return cmd_build() if o.cmd == "build" else cmd_status()


if __name__ == "__main__":
    sys.exit(main())
