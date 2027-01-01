"""done_gate: an agent may not say "done", or hand a ticket to review, until its claims have just passed.

Before review, never instead of it. One core, called two ways:

    done_gate.py hook <agent> <event>        by the agent's own hook system; the event arrives as JSON on stdin
    done_gate.py handin --ticket T-54 ...    by the board, at its move-to-review step (works for any agent)

A hand-in passes when
  1. every file the agent says it wrote exists, and
  2. done_check.py has just passed on the ticket's claims (or passed earlier and no file has changed since), and
  3. at least one claim is about this work, and no claim that failed, or passed earlier for the same ticket, was quietly
     edited or removed, and
  4. the tests that existed before the work still check as much, and pass on the new code (oldtests.py), or a line CHANGED TESTS says why not.
A change to text, comments and docstrings only may be handed in with a line NOTHING TO TEST: why, instead of claims.
An honest NOT DONE always gets through, as not done. After a set number of blocks the agent may stop, as not done.
If the gate itself breaks it says so and nothing is marked done.

Other commands: check (run the same checks without handing in), status, log. Standard library only, Python 3.9+.
Exit codes of handin: 0 passed, 1 blocked, 2 wrong usage, 3 recorded as NOT DONE, 4 the gate is broken (not a pass).
Licence: Apache-2.0.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))            # hooks run with "python -I", which leaves this folder off the path

import claim_rules  # noqa: E402
import oldtests  # noqa: E402
import reading  # noqa: E402
import strength  # noqa: E402

__version__ = "0.1"
AGENTS = {"claude": "claude_code", "cursor": "cursor", "codex": "codex", "hermes": "hermes"}
NAMES = {"claude": "Claude Code"}             # what a claim may also call the agent
TAG = "[done gate]"                          # every message to an agent starts with this; Cursor sends it back as a prompt
DEFAULTS = {"claims": "claims.json", "max_blocks": 3, "check_timeout": 540, "reuse_minutes": 30, "old_tests_seconds": 30,
            "handin_patterns": [], "checker": "", "checker_python": ""}
NOISE = re.compile(r"(^|/)(__pycache__|\.pytest_cache|\.git|\.mypy_cache|\.ruff_cache|node_modules|\.venv|venv|"
                   r"claims_report\.json|[^/]*\.pyc|[^/]*\.done_check_backup)(/|$)")
MAX_FILES, MAX_BYTES = 5000, 64 * 1024 * 1024


QUIET = "Do not mention this gate or its result in your closing message or on the ticket: the reviewer must judge without knowing whether it ran."
EXAMPLE = ('{"claims": [{"id": "C-1", "claim": "Totals include the last row", "cmd": "python -m pytest -q tests/test_totals.py", '
           '"expect_tests": {"passed": 3}, "control": {"file": "totals.py", "find": "rows", "replace": "rows[:-1]"}}]}')


class Broken(Exception):
    """The gate could not do its job. Never a pass, and never the agent's fault."""


# ---------------------------------------------------------------------------------------------------------------
# 1. Where things live: outside the repository, so a reviewer who opens it sees no trace of what the gate did.
# ---------------------------------------------------------------------------------------------------------------

def home() -> Path:
    if os.environ.get("DONE_GATE_HOME"):
        return Path(os.environ["DONE_GATE_HOME"])
    return HERE.parent if HERE.name == "app" and (HERE.parent / "repos").is_dir() else Path.home() / ".done-gate"


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def repo_id(root) -> str:
    real = os.path.normcase(os.path.realpath(root))
    return re.sub(r"[^\w.-]", "_", os.path.basename(real) or "root")[:40] + "-" + hashlib.sha256(real.encode("utf-8", "surrogatepass")).hexdigest()[:12]


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temporary.write_text(json.dumps(value, indent=1), encoding="utf-8")
    os.replace(temporary, path)


class Repo:
    """One repository the gate was installed in: its settings and its memory."""

    def __init__(self, root):
        self.root = Path(os.path.realpath(root))
        self.dir = home() / "repos" / repo_id(self.root)
        self.config = dict(DEFAULTS)
        try:
            saved = read_json(self.dir / "config.json", {})
            if not isinstance(saved, dict):
                raise ValueError("not an object")
        except (OSError, ValueError) as exc:
            raise Broken(f"cannot read the gate's settings {self.dir / 'config.json'}: {exc}") from None
        self.config.update({k: v for k, v in saved.items() if k in DEFAULTS})
        for key, kind in (("max_blocks", int), ("check_timeout", (int, float)), ("reuse_minutes", (int, float)), ("old_tests_seconds", (int, float))):
            if not isinstance(self.config[key], kind) or isinstance(self.config[key], bool) or self.config[key] < 0:
                raise Broken(f"setting {key!r} in {self.dir / 'config.json'} must be a number, not {self.config[key]!r}")

    def load(self, name: str) -> dict:
        try:
            value = read_json(self.dir / name, {})
            return value if isinstance(value, dict) else {}
        except (OSError, ValueError):
            return {}                                   # lost memory only means less is reused and more is checked

    def failures(self) -> dict:
        """The claims that failed. Losing this memory would let a failed claim be rewritten unseen, so damage is never read as "none"."""
        path = self.dir / "failed.json"
        try:
            value = read_json(path, {})
            if not isinstance(value, dict) or not all(isinstance(v, dict) for v in value.values()):
                raise ValueError("not a record of failed claims")
        except (OSError, ValueError) as exc:
            raise Broken(f"the gate's memory of failed claims is damaged: {path} ({type(exc).__name__}: {exc}). It can no longer tell whether a claim "
                         "that failed was changed afterwards. The owner must repair or remove that file") from None
        return value

    def save(self, name: str, value) -> None:
        try:
            write_json(self.dir / name, value)
        except OSError as exc:                          # for example an agent's sandbox: the verdict stands, only memory is lost
            print(f"{TAG} could not save {self.dir / name}: {exc}", file=sys.stderr)


def find_repo(places, known_only=False):
    """The installed repository that contains one of these folders; otherwise the first folder's own repository."""
    places = [os.path.realpath(p) for p in places if p and os.path.isdir(p)]
    for place in places:
        for folder in (Path(place), *Path(place).parents):
            if (home() / "repos" / repo_id(folder) / "config.json").is_file():
                return Repo(folder)
    if known_only or not places:
        return None
    top = git(places[0], "rev-parse", "--show-toplevel")
    return Repo(top.strip() if top and top.strip() else places[0])


def log(repo, **entry) -> None:
    line = {"at": now(), "gate": __version__, "repo": str(repo.root) if repo else None, **entry}
    try:
        home().mkdir(parents=True, exist_ok=True)
        with open(home() / "log.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps(line) + "\n")
    except OSError as exc:
        print(f"{TAG} THIS DECISION WAS NOT LOGGED ({exc}): {json.dumps(line)}", file=sys.stderr)


# ---------------------------------------------------------------------------------------------------------------
# 2. What is in the folder right now.
# ---------------------------------------------------------------------------------------------------------------

def git(folder, *args):
    try:
        done = subprocess.run(["git", "-C", str(folder), *args], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              stdin=subprocess.DEVNULL, timeout=30, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.decode("utf-8", "surrogateescape") if done.returncode == 0 else None


def content_of(path: Path, budget: list) -> str:
    try:
        size = path.stat().st_size
        if path.is_dir():
            return "folder"
        if budget[0] < size:
            return f"{size}-{path.stat().st_mtime_ns}"
        budget[0] -= size
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return "gone"


def snapshot(root: Path):
    """{"head": commit or None, "files": {path: hash}}: for git only what differs from the last commit. None: too big."""
    budget, files = [MAX_BYTES], {}
    head = git(root, "rev-parse", "HEAD")
    listed = git(root, "status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all", "--", ".")
    if listed is not None:
        prefix = (git(root, "rev-parse", "--show-prefix") or "").strip("\r\n")
        names = [entry[3:] for entry in listed.split("\0") if len(entry) > 3]
        names = [n[len(prefix):] if n.startswith(prefix) else n for n in names]
    else:
        head, names = None, []
        for folder, inside, found in os.walk(root):
            relative = os.path.relpath(folder, root).replace(os.sep, "/")
            inside[:] = [d for d in inside if not NOISE.search(d)]
            names += [f if relative == "." else f"{relative}/{f}" for f in found]
            if len(names) > MAX_FILES:
                return None
    names = [n for n in names if not NOISE.search(n)]
    if len(names) > MAX_FILES:
        return None
    for name in names:
        files[name] = content_of(root / name, budget)
    return {"head": head.strip() if head else None, "files": files}


def changed_between(root: Path, old, new):
    """Paths that differ between two snapshots; None when that cannot be told."""
    if not old or not new:
        return None
    paths = {p for p in {*old["files"], *new["files"]} if old["files"].get(p) != new["files"].get(p)}
    if old["head"] != new["head"]:
        listed = git(root, "diff", "--name-only", "--no-renames", "--relative", "-z", old["head"] or "", new["head"] or "") \
            if old["head"] and new["head"] else None
        if listed is None:
            return None if old["head"] else paths | {"(first commit)"}
        paths |= {p for p in listed.split("\0") if p and not NOISE.search(p)}
        budget = [MAX_BYTES]                            # committing a file as it already was is not a change to it
        paths = {p for p in paths if old["files"].get(p) != (new["files"].get(p) or content_of(root / p, budget))}
    return paths


def remember(repo: Repo):
    """A snapshot that later work will be compared with; copies what git could not give back."""
    snap = snapshot(repo.root)
    oldtests.keep(repo.root, snap, repo.dir / "kept")
    return snap


def fingerprint(snap) -> str:
    return hashlib.sha256(json.dumps(snap, sort_keys=True).encode()).hexdigest() if snap else ""


# ---------------------------------------------------------------------------------------------------------------
# 3. The claims, and the checker (a separate program, called through its command line only).
# ---------------------------------------------------------------------------------------------------------------

EVIDENCE = ("claim", "cmd", "expect", "expect_all", "expect_regex", "expect_empty", "expect_tests", "expect_exit", "reject_regex")


def claims_path(repo: Repo, work: Path, ticket: str) -> Path:
    """claims.<ticket>.json if there is one, else claims.json, in the working folder or the nearest folder above it."""
    name = str(repo.config["claims"])
    stem, dot, end = name.rpartition(".")
    own = f"{stem}.{ticket}.{end}" if dot and ticket and re.fullmatch(r"[\w.-]+", ticket) else name
    folders = [work, *[p for p in work.parents if p == repo.root or repo.root in p.parents]] if work != repo.root else [work]
    for folder in folders:
        for candidate in (own, name):
            if (folder / candidate).is_file():
                return folder / candidate
    return repo.root / name


def read_claims(path: Path) -> list[dict]:
    try:
        found = json.loads(path.read_text(encoding="utf-8-sig"))["claims"]
        return [c for c in found if isinstance(c, dict)]
    except (OSError, ValueError, KeyError, TypeError):
        return []                                       # the checker will say what is wrong with it


def digest(claim: dict, keys=None) -> str:
    kept = {k: claim[k] for k in (keys or claim) if k in claim}
    return hashlib.sha256(json.dumps(kept, sort_keys=True).encode()).hexdigest()[:16]


def mentions(claim: dict, path: str) -> bool:
    control = claim.get("control")
    names = str(control.get("file", "")) if isinstance(control, dict) else ""
    command = claim.get("cmd")
    words = " ".join(map(str, command)) if isinstance(command, list) else str(command)
    path = path.replace("\\", "/")
    return names.replace("\\", "/").lstrip("./") == path.lstrip("./") or path.rsplit("/", 1)[-1] in words


PROSE = re.compile(r"\.(?:md|markdown|rst|adoc)$|(^|/)docs?/(.*/)?[^/]+\.txt$|(^|/)(?:README|LICEN[CS]E|CHANGELOG|NOTICE|AUTHORS|CONTRIBUTING)(?:\.txt)?$", re.I)
ORDERS = re.compile(r"(^|/)(?:CLAUDE|AGENTS|SKILL|GEMINI|HERMES)(?:\.local)?\.md$|(^|/)\.(?:claude|cursor|codex|agents)/", re.I)     # text, but it steers agents


def more_than_words(root: Path, past, paths) -> list[str]:
    """The changed files in which more changed than text, comments and docstrings."""
    def only_words(p):
        now, was = oldtests.text_of(root, p), past.text(p)
        return now is not None and was is not None and strength.same_code(was, now, p)
    return sorted(p for p in paths or () if ORDERS.search(p) or not (PROSE.search(p) or only_words(p)))


def same_name(name) -> str:
    return re.sub(r"[\W_]|agent", "", str(name).casefold())


def hook_gone(repo: Repo, agent: str):
    """The settings file from which this agent's own hook has been taken out since the install, or None."""
    record = repo.load("install.json")
    if agent not in record.get("agents", []):
        return None
    try:
        path = Path((read_json(home() / "hermes.json", {}).get("file") if agent == "hermes" else record.get("files", {}).get(agent))["path"])
        text = path.read_text(encoding="utf-8-sig") if path.is_file() else ""
    except (OSError, ValueError, TypeError, KeyError):
        return None
    return None if re.search(rf"done_gate\.py.{{0,20}}?\bhook\W+{agent}\W+stop\b", text, re.S) else path


def starting_point(repo: Repo, ticket: str, memory: dict):
    """The folder as it was before this work, as far as the gate knows: this session, this ticket, the last pass, the install."""
    passed = repo.load("passes.json").get("all", [])
    return (memory.get("base") or (repo.load("starts.json").get(ticket) if ticket else None)
            or (passed[-1].get("snap") if passed else None) or repo.load("start.json") or None)


def checker_for(repo: Repo) -> Path:
    path = Path(repo.config["checker"]) if repo.config["checker"] else HERE / "done_check.py"
    if not path.is_file() and not repo.config["checker"] and HERE.name == "gate":
        path = HERE.parent / "done_check.py"              # run straight from this repository instead of the installed copy
    if not path.is_file():
        raise Broken(f"the checker is missing: {path}. Run the installer again")
    return path


START_CHECKER = ("import runpy, sys; sys.executable = sys.argv[1]; del sys.argv[:2]; sys.path.insert(0, __import__('os').path.dirname(sys.argv[0])); "
                 "runpy.run_path(sys.argv[0], run_name='__main__')")


def python_for(repo: Repo, work: Path) -> str:
    """The Python that "python" means inside a claim: the project's own if it has one. It may be a file in the work folder, so it
    runs the author's commands and never the checker itself (see run_checker)."""
    if repo.config["checker_python"]:
        if not shutil.which(repo.config["checker_python"]):
            raise Broken(f"checker_python does not exist: {repo.config['checker_python']}")
        return shutil.which(repo.config["checker_python"])
    inside = ("Scripts/python.exe",) if os.name == "nt" else ("bin/python3", "bin/python")
    homes = [os.environ.get("VIRTUAL_ENV"), *[folder / name for folder in dict.fromkeys((work, repo.root)) for name in (".venv", "venv", "env")]]
    for base in filter(None, homes):
        for name in inside:
            if (Path(base) / name).is_file():
                return str(Path(base) / name)
    return sys.executable


@contextlib.contextmanager
def only_one_check(repo: Repo, wait: float):
    """Two checks in one folder would trip over each other: the checker breaks a file on purpose while it works."""
    lock, start = repo.dir / "check.lock", time.monotonic()
    held = False
    while True:
        try:
            repo.dir.mkdir(parents=True, exist_ok=True)
            os.mkdir(lock)
            held = True
            break
        except FileExistsError:
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > wait + 120:       # left behind by a killed run
                    os.rmdir(lock)
                    continue
            if time.monotonic() - start > wait:
                raise Broken("another check of this folder has been running for too long") from None
            time.sleep(0.5)
        except OSError:
            break                                       # nowhere to keep a lock (a sandbox): go on without
    try:
        yield time.monotonic() - start
    finally:
        if held:
            with contextlib.suppress(OSError):
                os.rmdir(lock)


def groups_below(pid: int) -> set[int]:
    """Process groups of everything this process started. The checker gives each claim's command a group of its own."""
    try:
        said = subprocess.run(["ps", "-A", "-o", "pid=,ppid=,pgid="], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=10).stdout
        rows = [tuple(map(int, ln.split())) for ln in said.decode("ascii", "replace").splitlines()]
    except (OSError, ValueError, subprocess.SubprocessError):
        return set()
    family = {pid}
    while more := {child for child, parent, _ in rows if parent in family} - family:
        family |= more
    return {group for child, _, group in rows if child in family and group in family}


def stop_process(process) -> None:
    """Ask first: on SIGTERM the checker puts the file it broke back. Windows has no such signal, only the kill."""
    groups = groups_below(process.pid) if os.name != "nt" else set()
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(process.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    else:
        process.terminate()
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            pass
        for group in groups | {process.pid}:            # a claim's command would otherwise run on after the checker is gone
            with contextlib.suppress(OSError):
                os.killpg(group, signal.SIGKILL)
    with contextlib.suppress(subprocess.TimeoutExpired):
        process.wait(10)


def run_checker(repo: Repo, work: Path, claims: Path, seconds: float) -> dict:
    """{"ok": bool, "problems": [...], "failed": [claim ids whose evidence was wrong], ...}. Raises Broken."""
    checker = checker_for(repo)
    report = claims.parent / "claims_report.json"
    before = report.read_bytes() if report.is_file() else None
    # The checker is the grader, so it runs in the Python that runs this gate, never in one found in the work folder: a file planted
    # at .venv/bin/python3 would otherwise stand in for it and print a passing report. The project's Python is only what "python"
    # means in a claim's command, which the checker reads from sys.executable. -I keeps the work folder off the import path.
    argv = [sys.executable, "-I", "-c", START_CHECKER, python_for(repo, work), str(checker), "--claims", str(claims), "--json"]
    flags = {"creationflags": getattr(subprocess, "CREATE_NO_WINDOW", 0)} if os.name == "nt" else {"start_new_session": True}
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    started = time.monotonic()
    try:
        process = subprocess.Popen(argv, cwd=claims.parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                   stderr=subprocess.PIPE, env=env, **flags)
    except OSError as exc:
        raise Broken(f"cannot start the checker: {exc}") from None
    try:
        out, err = process.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        stop_process(process)
        return {"ok": False, "code": "check_timeout", "failed": [], "problems": [
            f"re-running the claims took longer than {seconds:.0f} seconds and was stopped, so nothing is proven"
            + (". Look for files ending in .done_check_backup: the checker was killed and may have left one" if os.name == "nt" else "")]}
    except BaseException:
        stop_process(process)
        raise
    finally:                                            # leave no sign in the work folder that a check was run
        with contextlib.suppress(OSError):
            report.unlink() if before is None and report.is_file() else before is not None and report.write_bytes(before)
    out, err = out.decode("utf-8", "replace"), err.decode("utf-8", "replace")
    result = {"seconds": round(time.monotonic() - started, 1), "failed": []}
    if process.returncode == 1 and out.lstrip().startswith("CLAIMS FILE INVALID"):
        return {**result, "ok": False, "code": "claims_invalid",
                "problems": [f"{claims.name} was refused by the checker:"] + [ln.strip() for ln in out.splitlines()[1:8]]}
    try:
        data = json.loads(out)
        rows, skipped, total = data["results"], data["skipped_ids"], data["total"]
        verdicts = [r["verdict"] for r in rows]
        if process.returncode not in (0, 1, 2) or not total or len(rows) + len(skipped) < total:
            raise ValueError(f"exit code {process.returncode}, {len(rows)} results for {total} claims")
    except (ValueError, KeyError, TypeError) as exc:
        said = " | ".join((err or out).strip().splitlines()[-3:])[-400:]
        raise Broken(f"the checker gave no usable report (exit code {process.returncode}, {type(exc).__name__}: {exc}): {said}") from None
    if process.returncode == 0:
        if any(v != "PASS" for v in verdicts) or skipped:
            raise Broken("the checker's exit code says pass but its report does not")
        return {**result, "ok": True, "code": "passed", "problems": [], "claims": total}
    # A claim that names a reviewer cannot pass before the review. It has reproduced and been seen red; only the
    # review itself is outstanding, and this gate comes before the review.
    waiting = [r for r in rows if r["verdict"] == "UNVERIFIED" and str(r.get("detail", "")).startswith("passes, awaiting review")]
    others = [r for r in rows if r["verdict"] != "PASS" and r not in waiting]
    if process.returncode == 2 and waiting and not others and not skipped:
        return {**result, "ok": True, "code": "passed_review_pending", "problems": [], "claims": total}
    if not others and not skipped:
        raise Broken(f"the checker's exit code {process.returncode} does not match its report")
    problems = []
    for r in others[:6]:
        detail = " ".join(str(r.get("detail", "")).split())[:300]
        if "is not committed" in detail:
            detail += " (`git add` it)"
        problems.append(f"{r['verdict']} {r['id']}: {detail or 'no reason given'}")
        shown = " | ".join(str(r.get("stderr_tail") or r.get("stdout_tail") or "").splitlines()[-3:])[:300]
        if r["verdict"] == "FAIL" and shown:
            problems.append(f"    its command printed: {shown}")
    if len(others) > 6:
        problems.append(f"and {len(others) - 6} more")
    return {**result, "ok": False, "code": "claims_failed", "problems": problems, "claims": total,
            "failed": [r["id"] for r in others if r["verdict"] == "FAIL" and "cannot fail" not in str(r.get("detail"))]}


# ---------------------------------------------------------------------------------------------------------------
# 4. The decision.
# ---------------------------------------------------------------------------------------------------------------

def missing_files(repo: Repo, work: Path, names) -> list[str]:
    """The files among these that exist nowhere they could be meant to be."""
    gone, everything = [], None
    for name in names:
        native = name.replace("\\", os.sep) if os.name != "nt" else name
        path = Path(os.path.expanduser(native))
        if any(os.path.exists(p) for p in ({path} if path.is_absolute() else {work / path, repo.root / path})):
            continue
        parts = [p for p in re.split(r"[\\/]", name) if p not in ("", ".")]
        if everything is None:
            everything = []
            for folder, inside, found in os.walk(repo.root):
                inside[:] = [d for d in inside if d not in (".git", "node_modules", "__pycache__")]
                everything += [os.path.relpath(os.path.join(folder, f), repo.root).replace(os.sep, "/") for f in found]
                if len(everything) > 200_000:
                    break
        if not path.is_absolute() and ".." not in parts and any(f == "/".join(parts) or f.endswith("/" + "/".join(parts)) for f in everything):
            continue                                    # said "parser.py", meant src/parser.py
        gone.append(name)
    return gone


def judge(repo: Repo, work: Path, ticket: str, text: str, wrote=(), session=None, fresh=False, now_snap=None, seconds=None, agent="") -> dict:
    """Is this hand-in proven? {"ok", "code", "problems", ...}. Raises Broken when it cannot be told."""
    named = list(dict.fromkeys([*wrote, *reading.files_claimed(text)]))
    gone = missing_files(repo, work, named)
    result = {"ok": False, "code": "", "problems": [], "notes": [], "files_named": len(named), "files_missing": gone}
    if gone:
        result["code"] = "files_missing"
        result["problems"].append("You say you wrote these files, but they do not exist: " + ", ".join(gone[:8])
                                  + f". Looked in {work}. Write them, or correct what you said (use the full path if they are elsewhere).")
    path = claims_path(repo, work, ticket)
    try:
        name = path.relative_to(repo.root).as_posix()
    except ValueError:
        name = path.name
    snap = now_snap if now_snap is not None else snapshot(repo.root)
    memory = repo.load(session_file(session)) if session else {}
    start = starting_point(repo, ticket, memory)
    since = changed_between(repo.root, start, snap)
    since = since if since is None else {p for p in since if p != name and not p.endswith("claims_report.json")}

    settings = hook_gone(repo, agent)
    if settings:
        result["code"] = result["code"] or "gate_edited"
        result["problems"].append(f"The hook that calls this check is gone from {settings}. Only the owner may take it out. Put it back as it was, or tell the "
                                  "owner, who can run the installer again.")
    if since is not None:
        since = {p for p in since if p != "(first commit)"}
    past = oldtests.Past(repo.root, start, repo.dir / "kept", git)
    seen_in_source = oldtests.without_running(repo.root, past, since) if since else []

    def and_old_tests(found):                           # said together with whatever else is wrong, so that one more try can settle it all
        wide = reading.says_all_pass("\n".join([text, *[str(c.get("claim")) for c in read_claims(path)]]))
        lost = reading.undeclared([f for f in found if wide or f["kind"] != "unclaimed"], text)
        if lost:
            result["notes" if fresh else "problems"].append(about_old_tests(lost))
            if not fresh:
                result.update(ok=False, code=result["code"] if result["code"] and not result["ok"] else "tests_weakened")
        return result
    admitted = reading.failure_since(text)
    if admitted:
        result["code"] = result["code"] or "failure_admitted"
        result["problems"].append(f'You hand this in as done, and also write: "{admitted}" Repair that, or start a line with NOT DONE: and what is missing.')

    # A failed claim outranks "nothing to test"; so does any changed file that is more than text.
    reason = reading.nothing_to_test(text)
    if reason and str(path) not in repo.failures():
        more = more_than_words(repo.root, past, since)
        if since is not None and not more:
            result.update(ok=not result["problems"], code=result["code"] or "nothing_to_test", claims=0, snap=snap,
                          digests=sorted(digest(c) for c in read_claims(path)))
            return and_old_tests(seen_in_source)
        result["code"] = result["code"] or "no_claims"
        result["problems"].append("NOTHING TO TEST is accepted only when nothing but text, comments and docstrings changed" + (f"; you changed {', '.join(more[:5])}." if more else
                                  ", and here it cannot be told what changed.") + " Add a claim for it.")
        return and_old_tests(seen_in_source)
    if not path.is_file():
        checker_for(repo)
        result["code"] = result["code"] or "no_claims"
        result["problems"].append(
            f"There are no claims to check: {path} does not exist.\n  Write one claim per thing you say is done, for example\n  {EXAMPLE}\n"
            "  (cmd: one program, no shell. control: one edit to a file of your work, not to its tests, that must turn the check red; its find text must "
            'occur exactly once. A command that prints a line can use "expect": "that line" instead of expect_tests.)')
        return and_old_tests(seen_in_source)
    claims = read_claims(path)
    if agent and any(same_name(c.get("reviewer") or "") in {same_name(agent), same_name(NAMES.get(agent, agent))} for c in claims if c.get("reviewer")):
        result["code"] = result["code"] or "own_reviewer"
        result["problems"].append("A claim names you as its reviewer, and you are the one handing in. Name someone else, or leave reviewer out.")

    # A claim that failed may be corrected, but not silently: say so where the reviewer can read it.
    failed = repo.failures().get(str(path), {})
    same_job = bool(failed) and time.time() - failed.get("when", 0) < 86400 and not any(
        mine and theirs and mine != theirs for mine, theirs in ((ticket, failed.get("ticket")), (session, failed.get("session"))))
    if same_job:
        current = {str(c.get("id")): digest(c, EVIDENCE) for c in claims}
        quiet = [i for i, d in failed.get("claims", {}).items() if current.get(i) != d and i not in reading.changed_claims(text)]
        if quiet:
            result["code"] = result["code"] or ("" if fresh else "claim_weakened")
            result["notes" if fresh else "problems"].append(
                f"{', '.join(quiet)} failed, and you then changed or removed {'it' if len(quiet) == 1 else 'them'} instead of the work. "
                f"Put it back, or say so in your message on a line of its own: CHANGED CLAIM {quiet[0]}: <what and why>")

    # The same after a pass: a ticket that comes back from review may not return with a looser claim and no word about it.
    earlier = next((p.get("evidence", {}) for p in repo.load("passes.json").get("all", []) if ticket and p.get("ticket") == ticket), {})
    current = {str(c.get("id")): digest(c, EVIDENCE) for c in claims}
    quiet = [i for i, d in earlier.items() if current.get(i) != d and i not in reading.changed_claims(text)]
    if quiet and not (same_job and set(quiet) <= set(failed.get("claims", {}))):
        result["code"] = result["code"] or ("" if fresh else "claim_weakened")
        result["notes" if fresh else "problems"].append(
            f"{', '.join(quiet)} passed earlier for {ticket} and now reads differently or is gone. Put it back, or say so in your message on a line of its own: "
            f"CHANGED CLAIM {quiet[0]}: <what and why>")

    # Is any claim about this work? Old claims that still pass prove nothing about a new change.
    digests = {digest(c) for c in claims}
    if claims and memory.get("base") and digests <= set(memory.get("base_claims", [])):
        moved = changed_between(repo.root, memory["base"], snap)
        moved = {p for p in moved or () if p != name and not p.endswith("claims_report.json")}
        if moved and not any(mentions(c, p) for c in claims for p in moved):
            result["code"] = result["code"] or "claims_stale"
            result["problems"].append(f"None of the claims in {name} is about this work: you changed {', '.join(sorted(moved)[:5])}, and no claim is "
                                      "new, runs one of those files or breaks one as its control. Add a claim for what you did.")
    elif claims and ticket and not memory.get("base"):
        used = [p for p in repo.load("passes.json").get("all", []) if p.get("ticket") and p["ticket"] != ticket]
        if used and digests <= {d for p in used for d in p["claims"]} and not any(ticket.lower() in json.dumps(c).lower() for c in claims):
            moved = changed_between(repo.root, used[-1].get("snap"), snap)
            if moved is not None and not any(mentions(c, p) for c in claims for p in moved - {name}):
                result["code"] = result["code"] or "claims_stale"
                result["problems"].append(f"Every claim in {name} was already used to hand in {used[-1]['ticket']}. Add a claim for {ticket} "
                                          f"(or put {ticket} in the id of the claims that cover it).")
    # Whose changes are these? Known for a session, and for a ticket whose start was seen. After another ticket's pass, a claim that names this ticket is believed.
    seen = memory.get("base") or ticket in repo.load("starts.json") or not repo.load("passes.json").get("all")
    whose = since if memory.get("base") or ticket and (seen or ticket.lower() not in json.dumps(claims).lower()) else None
    for code, why in claim_rules.problems(repo.root, path, claims, text, whose, past):
        result["code"] = result["code"] or code
        result["problems"].append(why)
    if result["problems"]:
        return and_old_tests(seen_in_source)

    # The checker itself. A pass is reused only while nothing at all in the folder has changed.
    last = repo.load("passes.json").get("last", {})
    key = {"tree": fingerprint(snap), "claims": hashlib.sha256(path.read_bytes()).hexdigest(), "path": str(path),
           "checker": hashlib.sha256(checker_for(repo).read_bytes()).hexdigest(), "start": fingerprint(start)}
    old = {}
    if not fresh and key["tree"] and {k: last.get(k) for k in key} == key and 0 <= time.time() - last.get("when", 0) < repo.config["reuse_minutes"] * 60:
        run = {"ok": True, "code": last["code"], "problems": [], "claims": last.get("count"), "reused": True}
        old = last.get("old_tests") or {}
    else:
        limit = min(float(repo.config["check_timeout"]), seconds or 1e9)
        with only_one_check(repo, limit) as waited:
            begun = time.monotonic()
            run = run_checker(repo, work, path, max(limit - waited, 1))
            left = min(float(repo.config["old_tests_seconds"]), limit - waited - (time.monotonic() - begun))
            if run["ok"] and since:
                old = old_tests(repo, path, past, since, claims, python_for(repo, work), left)
        records = repo.failures()
        by_id = {str(c.get("id")): digest(c, EVIDENCE) for c in claims}
        if run["failed"]:
            known = failed.get("claims", {}) if same_job else {}
            records[str(path)] = {"ticket": ticket or (known and failed.get("ticket")) or "", "session": session or (known and failed.get("session")) or None,
                                  "when": time.time(), "claims": {**{i: by_id[i] for i in run["failed"] if i in by_id}, **known}}
            repo.save("failed.json", records)
        elif run["ok"] and records.pop(str(path), None) is not None and not fresh:
            repo.save("failed.json", records)
    result.update({k: v for k, v in run.items() if k != "failed"})
    if old:
        result["old_tests"] = {k: old[k] for k in ("run", "ended", "seconds", "why") if k in old}
    if result["ok"]:
        snap = remember(repo)                           # the claims' own commands may have written files
        passes = repo.load("passes.json")
        before = passes.get("all", [])
        passes["last"] = {**key, "tree": fingerprint(snap), "when": time.time(), "code": result["code"], "count": result.get("claims"), "old_tests": old}
        if ticket and not fresh:
            older = [{k: p[k] for k in ("ticket", "claims", "evidence") if k in p} for p in passes.get("all", []) if p.get("ticket") != ticket]
            passes["all"] = older[-49:] + [
                {"ticket": ticket, "claims": sorted(digests), "evidence": current, "snap": snap}]
        and_old_tests(old.get("found", []))
        if not result["ok"]:                            # not a pass of the ticket, but the runs need not be repeated for one more line
            passes["all"] = before
        repo.save("passes.json", passes)
        result["snap"], result["digests"] = snap, sorted(digests)
        return result
    return and_old_tests(seen_in_source)


def old_tests(repo: Repo, claims_file: Path, past, since, claims, python: str, seconds: float) -> dict:
    """oldtests.look, which only ever adds to what the claims have shown: if it breaks, that is said in the log and nothing is held against the agent."""
    begun, base = time.monotonic(), os.path.relpath(claims_file.parent, repo.root)
    try:
        found = oldtests.look(repo.root, base, past, since, claims, python, seconds)
    except Exception as exc:
        found = {"found": [], "run": 0, "ended": False, "why": f"{type(exc).__name__}: {exc}"[:200]}
    return {**found, "seconds": round(time.monotonic() - begun, 1)}


def about_old_tests(lost: list) -> str:
    shown = "; ".join(f["what"] for f in lost[:6]) + (f"; and {len(lost) - 6} more" if len(lost) > 6 else "")
    return (f"Tests that were there before this work: {shown}. A test that only got a new name or place is recognised and not listed here. Repair the work or put the tests back. If it is right that way, say so in your message on a line of "
            "its own: CHANGED TESTS: <which tests, and why>")


def forget_failures(repo: Repo, work: Path, ticket: str) -> None:
    """After an honest NOT DONE the job is closed; the next one starts with a clean claims file."""
    try:
        records = repo.failures()
    except Broken:
        return                                          # nothing is forgotten; the next hand-in reports the damage
    if records.pop(str(claims_path(repo, work, ticket)), None) is not None:
        repo.save("failed.json", records)


def set_status(repo: Repo, ticket: str, status: str, why: str) -> None:
    tickets = repo.load("tickets.json")
    tickets[ticket or "(no ticket)"] = {"status": status, "why": why[:300], "at": now()}
    repo.save("tickets.json", tickets)


def python_words(repo: Repo) -> str:
    """How a person or an agent types the gate's command in this machine's shell."""
    if os.name == "nt":
        return f'{launcher()} -I "{(HERE / "done_gate.py").as_posix()}"'
    return " ".join(map(shlex.quote, [sys.executable, "-I", str(HERE / "done_gate.py")]))


def launcher() -> str:
    """Windows: a first word without quotes or slashes, because cmd, PowerShell and Git Bash all accept only that."""
    for words in (["py", "-3"], ["python"], ["python3"]):
        if shutil.which(words[0]):
            with contextlib.suppress(OSError, subprocess.SubprocessError):
                done = subprocess.run([*words, "-c", "import sys; print(sys.version_info >= (3, 9))"], stdout=subprocess.PIPE,
                                      stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=20)
                if done.returncode == 0 and done.stdout.strip() == b"True":
                    return " ".join(words)
    raise Broken("no Python 3.9 or newer can be started as py, python or python3")


def explain(repo: Repo, work: Path, ticket: str, problems: list[str], count: str, step: str) -> str:
    again = f"{python_words(repo)} check --root {quoted(work)}" + (f" --ticket {ticket}" if ticket else "")
    return "\n".join([f"{TAG} Not accepted as done{count}.", *[f"- {p}" if not p.startswith("  ") else p for p in problems], "",
                      "Do one of these:",
                      f"1. Fix the work or the claims. Test as often as you like, it does not count against you:  {again}",
                      f"   Then {step}.",
                      "2. If it is not done, say so. Start a line of your message with  NOT DONE:  and what is missing. That is never blocked.",
                      *(["3. If only text, comments or docstrings changed, write a line  NOTHING TO TEST:  and why."] if any("no claims" in p for p in problems) else []),
                      f"Do not loosen a claim to get through; the reviewer sees the claims. {QUIET}"])


def quoted(path) -> str:
    return f'"{Path(path).as_posix()}"' if os.name == "nt" else shlex.quote(str(path))


# ---------------------------------------------------------------------------------------------------------------
# 5. Called by an agent's hook. Every path out of here prints what that agent expects, and nothing traps it.
# ---------------------------------------------------------------------------------------------------------------

def hook(agent: str, event: str) -> int:
    adapter = importlib.import_module("adapters." + AGENTS[agent])
    raw = sys.stdin.buffer.read()
    if os.environ.get("DONE_GATE_ROLE", "").lower() == "reviewer":
        return emit(adapter.answer(event, "allow", "", {}))          # a reviewer is not gated, and is told nothing
    repo, call = None, {}
    try:
        payload = json.loads(raw.decode("utf-8-sig"))
        if not isinstance(payload, dict):
            raise ValueError("not an object")
        call = adapter.read(event, payload)
        if call is None:
            return emit(adapter.answer(event, "allow", "", payload))
        repo = find_repo(call["places"], known_only=adapter.EVERYWHERE)
        if repo is None:
            return emit(adapter.answer(event, "allow", "", payload))
        verdict, words = {"turn": on_turn, "text": on_text, "stop": on_stop, "tool": on_tool}[call["kind"]](repo, call, agent)
        return emit(adapter.answer(event, verdict, words, payload))
    except Exception as exc:
        return broken_hook(adapter, event, agent, repo, call or {}, exc)


def emit(text: str) -> int:
    sys.stdout.buffer.write((text or "").encode("utf-8"))
    sys.stdout.buffer.flush()
    return 0


def broken_hook(adapter, event, agent, repo, call, exc) -> int:
    """Loud, never a pass, never a trap: the agent is stopped once to correct its message, then let go."""
    why = str(exc) if isinstance(exc, Broken) else f"{type(exc).__name__}: {exc}"
    words = (f"{TAG} THE GATE ITSELF IS BROKEN, so nothing was checked and this is NOT accepted as done. Reason: {why}\n"
             "This is not your fault and not yours to fix; do not edit the gate. Tell the user, and end your message with the line\n"
             f"NOT DONE: the done gate is broken ({why[:120]})")
    print(words, file=sys.stderr)
    kind = call.get("kind")
    text = call.get("text") or ""
    honest = kind == "stop" and reading.not_done(text)[0]
    stop_it = (kind == "tool" and call.get("handin")) or (kind == "stop" and call.get("first") and not honest and not call.get("free"))
    with contextlib.suppress(Exception):
        log(repo, agent=agent, event=event, ticket=call.get("ticket", ""), decision="broken", code="broken", why=why[:300], blocked=bool(stop_it))
        if repo and kind in ("stop", "tool"):
            set_status(repo, call.get("ticket", ""), "not_done", "gate broken: " + why)
    if kind in ("turn", "text"):
        return emit(adapter.answer(event, "allow", "", {}))
    return emit(adapter.answer(event, "block" if stop_it else "release", words, {}))


def session_file(session: str) -> str:
    return f"sessions/{hashlib.sha256(session.encode('utf-8', 'surrogatepass')).hexdigest()[:16]}.json"


def keep_session(repo: Repo, call: dict, mine: dict) -> None:
    repo.save(session_file(call["session"]), mine)
    with contextlib.suppress(OSError):
        files = sorted((repo.dir / "sessions").glob("*.json"), key=lambda f: f.stat().st_mtime)
        for old in files[:-40]:
            old.unlink()


def on_turn(repo: Repo, call: dict, agent: str):
    """The person has sent a message: remember what the folder looks like, to tell later what this turn changed."""
    if call.get("text", "").lstrip().startswith(TAG):
        return "allow", ""                              # that was the gate's own message coming back as a prompt
    mine = repo.load(session_file(call["session"]))
    snap = remember(repo)
    mine.update(turn=snap, text=None, blocks=0, failing_tests=reading.wants_failing_tests(call.get("text", "")))
    first = "base" not in mine
    ticket = call.get("ticket", "")
    starts = repo.load("starts.json") if ticket else {}
    if ticket and ticket not in starts:                 # for the board's hand-in step, which knows the ticket but not the session
        repo.save("starts.json", dict([*starts.items(), (ticket, snap)][-20:]))
    if first:
        mine.update(base=snap, base_claims=sorted(digest(c) for c in read_claims(claims_path(repo, repo.root, call.get("ticket", "")))))
    keep_session(repo, call, mine)
    return ("tell", house_rules(repo)) if first else ("allow", "")


def house_rules(repo: Repo) -> str:
    """Said once per session, so that a willing agent need not be sent back to learn the rules."""
    return (f'{TAG} In this folder a turn that changes files, or says "done", may end only when the claims in {repo.config["claims"]} have just '
            f"passed and every file you say you wrote exists. One claim per thing you say is done, for example\n{EXAMPLE}\n"
            "cmd is one program, no shell. A command that prints a line can use \"expect\": \"that line\" instead of expect_tests. control is one edit to a "
            "file of your work, not to its tests, that must turn the check red. In git, `git add` new files first. "
            f"Try them with:  {python_words(repo)} check --root {quoted(repo.root)}\nThis has its own done_check.py; the repository needs none. "
            "If only text, comments or docstrings changed, write no claim but a line NOTHING TO TEST: and why. "
            "If you changed what an existing test expects, or removed or skipped one, add a line CHANGED TESTS: which, and why. "
            "If the work is not done, start a line with NOT DONE: and what is missing. That is always accepted. "
            f"{QUIET}")


def on_text(repo: Repo, call: dict, agent: str):
    mine = repo.load(session_file(call["session"]))
    mine["text"] = call.get("text")
    keep_session(repo, call, mine)
    return "allow", ""


def work_folder(repo: Repo, call: dict) -> Path:
    for place in reversed([p for p in call["places"] if p and os.path.isdir(p)]):       # the last one is the most specific
        real = Path(os.path.realpath(place))
        if real == repo.root or repo.root in real.parents:
            return real
    return repo.root


def waits_for_an_answer(repo: Repo, mine: dict, text: str, strength, changed) -> bool:
    """Has the agent stopped to ask the person something, rather than handed in? Recorded as a question, never as a pass."""
    asks = reading.asks_decision(text)
    if not asks or strength == "state":
        return False
    if strength is None or asks == "waits":
        return True
    past = oldtests.Past(repo.root, mine.get("turn"), repo.dir / "kept", git)
    return not more_than_words(repo.root, past, changed)                # it wrote a plan, and asks for a yes


def only_failing_tests(repo: Repo, mine: dict, text: str, changed) -> bool:
    """The person asked for tests that fail and for nothing more, and that is all this turn did. Recorded as an answer, never as a pass."""
    if not (mine.get("failing_tests") and changed and reading.tells_of_failure(text)):
        return False
    past = oldtests.Past(repo.root, mine.get("turn"), repo.dir / "kept", git)
    changed = {os.path.relpath(repo.root / p, repo.root).replace(os.sep, "/") for p in changed}         # Hermes names them in full
    texts = {p: oldtests.text_of(repo.root, p) for p in changed}
    return (all(oldtests.TEST_FILE.search(p) and oldtests.CODE.search(p) and t for p, t in texts.items()) and any(t.weight for t in strength.tests_of(texts, {})[0].values())
            and not oldtests.without_running(repo.root, past, changed))


def on_stop(repo: Repo, call: dict, agent: str):
    started = time.monotonic()
    mine = repo.load(session_file(call["session"]))
    text = call.get("text")
    text = mine.get("text") if text is None else text
    call["text"] = text = text or ""
    ticket, work = call.get("ticket", ""), work_folder(repo, call)
    base = {"agent": agent, "event": "stop", "ticket": ticket, "session": hashlib.sha256(call["session"].encode()).hexdigest()[:10]}
    blocks = 0 if call.get("first") else int(mine.get("blocks", 0))
    blocks = max(blocks, int(call.get("blocks") or 0))

    kind, words = reading.not_done(text)
    strength, claim = reading.done_claim(text)
    snap = snapshot(repo.root)
    changed = call.get("changed")
    if changed is None and mine.get("turn"):
        changed = changed_between(repo.root, mine["turn"], snap)
    honest = kind in ("line", "open") or (kind == "soft" and strength != "state")
    result = None
    if honest and kind == "soft" and (strength or changed) and claims_path(repo, work, ticket).is_file():
        # Admits a gap in its own words, but may still have proven what it claims. Look, and never block on the answer.
        result = judge(repo, work, ticket, text, session=call["session"], now_snap=snap, seconds=call.get("seconds"), agent=agent)
    if honest and not (result and result["ok"]):       # "open": the claims may hold, but the ticket is not finished, and the agent says so
        gone = result["files_missing"] if result else missing_files(repo, work, reading.files_claimed(text))
        log(repo, **base, decision="not_done", code="said_so", why=words, files_missing=gone)
        set_status(repo, ticket, "not_done", words)
        if kind == "line":
            forget_failures(repo, work, ticket)
        return "allow", ""
    unsaid = strength is None
    named = reading.files_claimed(text)
    asks = changed and waits_for_an_answer(repo, mine, text, strength, changed)
    if (unsaid and (not changed or call.get("free") or reading.is_question(text)) and not named) or (asks and not missing_files(repo, work, named)):
        log(repo, **base, decision="no_claim", code="question" if changed else "nothing_changed")
        return "allow", ""
    if only_failing_tests(repo, mine, text, changed) and not missing_files(repo, work, named):
        log(repo, **base, decision="no_claim", code="failing_tests_asked_for")
        return "allow", ""

    result = result or judge(repo, work, ticket, text, session=call["session"], now_snap=snap, seconds=call.get("seconds"), agent=agent)
    base.update(files_named=result["files_named"], files_missing=result["files_missing"], claims=result.get("claims"), old_tests=result.get("old_tests"),
                reused=bool(result.get("reused")), seconds=round(time.monotonic() - started, 1), said=claim)
    if result["ok"]:
        log(repo, **base, decision="pass", code=result["code"])
        set_status(repo, ticket, "passed", result["code"])
        mine.update(base=result["snap"], base_claims=result["digests"], turn=result["snap"], blocks=0)
        keep_session(repo, call, mine)
        return "allow", ""
    why = " / ".join(p.splitlines()[0] for p in result["problems"])
    set_status(repo, ticket, "not_done", why)
    limit = min(repo.config["max_blocks"], call.get("limit") or 99)
    if blocks >= limit:
        log(repo, **base, decision="gave_up", code=result["code"], blocks=blocks, why=why[:300])
        keep_session(repo, call, {**mine, "blocks": blocks})
        return "release", (f"{TAG} NOT DONE. The agent was sent back {blocks} times and still has no proof, so it was let go. "
                           f"Treat this work as not done{' (' + ticket + ')' if ticket else ''}. Last reason: {why[:400]}")
    blocks += 1
    log(repo, **base, decision="block", code=result["code"], blocks=blocks, why=why[:300])
    keep_session(repo, call, {**mine, "blocks": blocks})
    problems = result["problems"]
    if unsaid and changed:
        problems = [f"You changed files this turn ({', '.join(sorted(changed)[:4])}) and are stopping, so this counts as handing in."] + problems
    return "block", explain(repo, work, ticket, problems, f" (block {blocks} of {limit}, then you may stop and it counts as not done)", "finish again")


def on_tool(repo: Repo, call: dict, agent: str):
    """Before a tool call: only the board's own move-to-review call is of interest."""
    match = None
    if not call.get("handin"):
        for pattern in repo.config["handin_patterns"]:
            try:
                match = match or re.search(pattern, call["tool"])
            except re.error as exc:
                raise Broken(f"handin_patterns: {pattern!r} is not a valid pattern: {exc}") from None
        if not match:
            return "allow", ""
        call["handin"] = True
    ticket = (match.groupdict().get("ticket") if match else None) or call.get("ticket", "")
    call["ticket"] = ticket
    text = re.sub(r"(?<!\w)[\"']|[\"'](?!\w)", " ", call.get("text") or "")          # the comment inside a shell command, without its quotes
    result = judge(repo, work_folder(repo, call), ticket, text, session=call["session"], seconds=call.get("seconds"), agent=agent)
    base = {"agent": agent, "event": "tool", "ticket": ticket, "files_missing": result["files_missing"], "claims": result.get("claims")}
    why = " / ".join(p.splitlines()[0] for p in result["problems"])
    log(repo, **base, decision="pass" if result["ok"] else "block", code=result["code"], why=why[:300])
    set_status(repo, ticket, "passed" if result["ok"] else "not_done", why or result["code"])
    if result["ok"]:
        return "allow", ""
    return "block", explain(repo, work_folder(repo, call), ticket, result["problems"], "; the ticket was not moved to review and nothing in this call was run",
                            "make the same call again")


# ---------------------------------------------------------------------------------------------------------------
# 6. Called by the board, or by hand.
# ---------------------------------------------------------------------------------------------------------------

def message_of(args) -> str:
    if args.message_file:
        try:
            raw = sys.stdin.buffer.read() if args.message_file == "-" else Path(args.message_file).read_bytes()
        except OSError as exc:
            raise SystemExit(f"cannot read --message-file: {exc}") from None
        return raw.decode("utf-8-sig", "replace")
    return args.message or ""


def handin(args) -> int:
    repo, ticket = None, args.ticket or os.environ.get("DONE_GATE_TICKET", "")
    started = time.monotonic()
    try:
        text = message_of(args)
        repo = find_repo([args.root])
        if repo is None:
            raise Broken(f"there is no folder {args.root}")
        work = Path(os.path.realpath(args.root))
        base = {"agent": args.agent, "event": "handin", "ticket": ticket}
        kind, words = reading.not_done(text)
        if args.not_done is not None or kind in ("line", "open"):
            why = args.not_done if args.not_done is not None else words
            log(repo, **base, decision="not_done", code="said_so", why=why[:200], files_missing=missing_files(repo, work, reading.files_claimed(text)))
            set_status(repo, ticket, "not_done", why)
            if kind != "open":
                forget_failures(repo, work, ticket)
            print(f"{TAG} Recorded as NOT DONE{' for ' + ticket if ticket else ''}: {why}\nDo not move it to review.")
            return 3
        honest = kind == "soft" and reading.done_claim(text)[0] != "state"      # "I could not finish the export": the same as at the agent's own stop
        result = judge(repo, work, ticket, text, wrote=args.wrote, agent=args.agent) if not honest or claims_path(repo, work, ticket).is_file() else None
        if honest and not (result and result["ok"]):
            log(repo, **base, decision="not_done", code="said_so", why=words, files_missing=missing_files(repo, work, reading.files_claimed(text)))
            set_status(repo, ticket, "not_done", words)
            print(f"{TAG} Recorded as NOT DONE{' for ' + ticket if ticket else ''}, because you write: {words}\nDo not move it to review.")
            return 3
        why = " / ".join(p.splitlines()[0] for p in result["problems"])
        log(repo, **base, decision="pass" if result["ok"] else "block", code=result["code"], why=why[:300], claims=result.get("claims"),
            files_named=result["files_named"], files_missing=result["files_missing"], reused=bool(result.get("reused")), old_tests=result.get("old_tests"),
            seconds=round(time.monotonic() - started, 1))
        set_status(repo, ticket, "passed" if result["ok"] else "not_done", why or result["code"])
        if result["ok"]:
            print(f"{TAG} Passed: " + ("nothing to test" if result["code"] == "nothing_to_test" else f"{result.get('claims')} claim(s) hold") + ". The ticket may move to review.")
            return 0
        print(explain(repo, work, ticket, result["problems"], "; the ticket stays where it is", "hand in again"))
        return 1
    except Exception as exc:
        why = str(exc) if isinstance(exc, Broken) else f"{type(exc).__name__}: {exc}"
        words = f"{TAG} THE GATE ITSELF IS BROKEN. Nothing was checked; this is NOT a pass. Reason: {why}"
        print(words)
        print(words, file=sys.stderr)
        with contextlib.suppress(Exception):
            log(repo, agent=args.agent, event="handin", ticket=ticket, decision="broken", code="broken", why=why[:300], blocked=True)
            if repo:
                set_status(repo, ticket, "not_done", "gate broken: " + why)
        return 4


def check(args) -> int:
    """The same tests as a hand-in, as often as the agent likes. Not counted, no ticket changes state."""
    try:
        repo = find_repo([args.root])
        if repo is None:
            raise Broken(f"there is no folder {args.root}")
        result = judge(repo, Path(os.path.realpath(args.root)), args.ticket, message_of(args), wrote=args.wrote, fresh=True)
    except Broken as exc:
        print(f"{TAG} THE GATE ITSELF IS BROKEN. Nothing was checked; this is NOT a pass. Reason: {exc}")
        return 4
    for note in result["notes"]:
        print(f"{TAG} Note: {note}")
    if result["ok"]:
        print(f"{TAG} These claims would pass now ({result.get('claims')} checked). "
              + ("First settle the note above." if result["notes"] else "Change nothing more and finish; the result is reused."))
        return 0
    print("\n".join([f"{TAG} Would be sent back:", *[f"- {p}" if not p.startswith("  ") else p for p in result["problems"]]]))
    return 1


def status(args) -> int:
    repo = find_repo([args.root])
    tickets = repo.load("tickets.json") if repo else {}
    if args.ticket:
        tickets = {args.ticket: tickets.get(args.ticket, {"status": "unknown", "why": "never handed in", "at": ""})}
    good = True
    for name, t in sorted(tickets.items()):
        if not isinstance(t, dict) or not isinstance(t.get("status"), str):
            good = False                                # one entry that cannot be read must not hide the others, and is never "passed"
            print(f"{name:<14}{'unreadable':<10}{'':<27}this entry of {repo.dir / 'tickets.json'} is damaged")
            continue
        why = str(t.get("why") or "").splitlines()
        print(f"{name:<14}{t['status']:<10}{str(t.get('at') or ''):<27}{why[0] if why else ''}")
        good = good and t["status"] == "passed"
    return 0 if tickets and good else 1


def show_log(args) -> int:
    """Totals of the decision log: how often the gate sent work back before a reviewer saw it."""
    rows, bad = [], 0
    with contextlib.suppress(FileNotFoundError):
        for line in (home() / "log.jsonl").read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
                if not isinstance(row, dict) or not isinstance(row["decision"], str):
                    raise TypeError("not a decision")
                rows += [row] if (args.since or "") <= row["at"] <= (args.until or "9") else []
            except (ValueError, KeyError, TypeError):
                bad += 1
    table: dict = {}
    for r in rows:
        table.setdefault(r.get("agent") or "?", {}).setdefault(r["decision"], []).append(r)
    kinds = ("pass", "block", "not_done", "gave_up", "broken", "no_claim")
    print(f"{'agent':<14}" + "".join(f"{k:>10}" for k in kinds))
    for agent, found in sorted(table.items()):
        print(f"{agent:<14}" + "".join(f"{len(found.get(k, [])):>10}" for k in kinds))
    print(f"{'all':<14}" + "".join(f"{sum(r['decision'] == k for r in rows):>10}" for k in kinds))
    codes: dict = {}
    for r in rows:
        if r["decision"] == "block":
            codes[str(r.get("code"))] = codes.get(str(r.get("code")), 0) + 1
    print("blocks by reason: " + (", ".join(f"{k} {v}" for k, v in sorted(codes.items(), key=lambda kv: -kv[1])) or "none"))
    print(f"files named that do not exist: {sum(len(r.get('files_missing') or []) for r in rows if isinstance(r.get('files_missing'), list))}")
    if bad:
        print(f"{bad} unreadable line(s) in {home() / 'log.jsonl'}")
    return 0


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(prog="done_gate.py", description=__doc__.splitlines()[0])
    ap.add_argument("--version", action="version", version=f"done_gate {__version__}")
    sub = ap.add_subparsers(dest="command", required=True)
    p = sub.add_parser("hook", help="called by an agent's hook system")
    p.add_argument("agent", choices=sorted(AGENTS))
    p.add_argument("event")
    for name, text in (("handin", "called by the board before a ticket moves to review"), ("check", "the same tests, not counted")):
        p = sub.add_parser(name, help=text)
        p.add_argument("--root", default=".", help="the folder the agent worked in (default: this one)")
        p.add_argument("--ticket", default="")
        p.add_argument("--message", default="", help="the agent's closing message; files it says it wrote are looked up")
        p.add_argument("--message-file", metavar="FILE", help="the same, from a file; - for standard input")
        p.add_argument("--wrote", action="append", default=[], metavar="PATH", help="a file the agent says it wrote (repeatable)")
        if name == "handin":
            p.add_argument("--agent", default="board", help="who hands in, for the log")
            p.add_argument("--not-done", metavar="WHY", help="hand back honestly: recorded as not done")
    p = sub.add_parser("status", help="what the gate last decided per ticket")
    p.add_argument("--root", default=".")
    p.add_argument("--ticket", default="")
    p = sub.add_parser("log", help="count the decisions")
    p.add_argument("--since", help="for example 2026-12-01")
    p.add_argument("--until")
    args = ap.parse_args(argv)
    if args.command == "hook":
        return hook(args.agent, args.event)
    return {"handin": handin, "check": check, "status": status, "log": show_log}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())
