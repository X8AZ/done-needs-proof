"""Install, check or remove the done gate for one repository.

    python gate/install.py PATH                    install for Claude Code, Cursor, Codex and (if present) Hermes
    python gate/install.py PATH --check            is it live? sends each hook a made-up "Done." and expects a block
    python gate/install.py PATH --uninstall        put every settings file back

Safe to run twice. Existing hook settings are merged, never overwritten; if a settings file cannot be read or edited
safely, nothing at all is changed. The gate itself goes to ~/.done-gate (or DONE_GATE_HOME), outside the repository.
Standard library only, Python 3.9+.
"""

from __future__ import annotations

import argparse
import base64
import contextlib
import hashlib
import importlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

if sys.version_info < (3, 9):
    sys.exit("The done gate needs Python 3.9 or newer.")

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import done_gate  # noqa: E402
from adapters import hermes  # noqa: E402

PROGRAM = ("done_gate.py", "reading.py", "claim_rules.py", "oldtests.py", "strength.py", "install.py")
MARK = "done_gate.py"                                   # every entry this adds runs this file; that is how they are found again
CLAUDE_MIN = (2, 1, 139)                                # first version that runs a hook without a shell ("args")


class CannotEdit(Exception):
    pass


def base_python() -> str:
    """The interpreter behind a virtual environment, which will still be there when the environment is deleted."""
    return getattr(sys, "_base_executable", None) or sys.executable


def app() -> Path:
    return done_gate.home() / "app"


_launcher = None


def command(agent: str, event: str, argv: bool = False):
    """How this agent starts the gate: a list for agents that use no shell, otherwise one line any shell reads alike."""
    global _launcher
    gate = str(app() / "done_gate.py")
    if argv:
        return [base_python(), "-I", gate, "hook", agent, event]
    if os.name == "nt":
        _launcher = _launcher or done_gate.launcher()
        return f'{_launcher} -I "{Path(gate).as_posix()}" hook {agent} {event}'
    return " ".join(map(shlex.quote, [base_python(), "-I", gate, "hook", agent, event]))


# ---------------------------------------------------------------------------------------------------------------
# Settings files: add our entries, take them out again, and remember the original bytes.
# ---------------------------------------------------------------------------------------------------------------

def without_ours(settings: dict) -> dict:
    kept = json.loads(json.dumps(settings))
    hooks = kept.get("hooks")
    if not isinstance(hooks, dict):
        return kept
    for event, entries in list(hooks.items()):
        if not isinstance(entries, list):
            continue
        left = []
        for entry in entries:
            if isinstance(entry, dict) and isinstance(entry.get("hooks"), list):
                inner = [h for h in entry["hooks"] if MARK not in json.dumps(h)]
                if inner or not entry["hooks"]:
                    left.append({**entry, "hooks": inner})
            elif MARK not in json.dumps(entry):
                left.append(entry)
        if left or not entries:
            hooks[event] = left
        else:
            del hooks[event]
    if not hooks and settings["hooks"]:
        del kept["hooks"]
    return kept


def parse(path: Path, raw: bytes) -> dict:
    if not raw.strip():
        return {}
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except ValueError as exc:
        raise CannotEdit(f"{path} is not plain JSON ({exc}). Fix it (comments are not allowed) and run this again") from None
    if not isinstance(value, dict) or not isinstance(value.get("hooks", {}), dict) \
            or any(not isinstance(v, list) for v in value.get("hooks", {}).values()):
        raise CannotEdit(f"{path} has a layout this installer does not know; add the hooks by hand or fix the file")
    return value


def written(value: dict, like: bytes) -> bytes:
    text = json.dumps(value, indent=2, ensure_ascii=False) + "\n"
    if b"\r\n" in like:
        text = text.replace("\n", "\r\n")
    return (b"\xef\xbb\xbf" if like.startswith(b"\xef\xbb\xbf") else b"") + text.encode("utf-8")


def merged_json(path: Path, raw: bytes, first: dict, entries: dict) -> bytes:
    value = without_ours(parse(path, raw))
    value = {**{k: v for k, v in first.items() if k not in value}, **value}
    hooks = value.setdefault("hooks", {})
    for event, entry in entries.items():
        hooks[event] = [*hooks.get(event, []), entry]
    return written(value, raw)


def merged_yaml(path: Path, raw: bytes, entries: dict) -> bytes:
    try:
        text = hermes.add_to(raw.decode("utf-8-sig").replace("\r\n", "\n"), entries)
    except ValueError as exc:
        raise CannotEdit(f"{path} cannot be edited safely: {exc}. Leave Hermes out (--agents) or lay that section out over several lines") from None
    return (text.replace("\n", "\r\n") if b"\r\n" in raw else text).encode("utf-8")


def strip_ours(path: Path, raw: bytes) -> bytes:
    if path.suffix == ".yaml":
        return hermes.remove_from(raw.decode("utf-8-sig").replace("\r\n", "\n")).replace("\n", "\r\n" if b"\r\n" in raw else "\n").encode("utf-8")
    value = parse(path, raw)
    return written(without_ours(value), raw) if MARK.encode() in raw else raw


def sha(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def replace_file(path: Path, raw: bytes) -> None:
    path = Path(os.path.realpath(path))                 # keep a symlinked settings file a symlink
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".done-gate.tmp")
    temporary.write_bytes(raw)
    if path.exists():
        shutil.copymode(path, temporary)
    os.replace(temporary, path)


# ---------------------------------------------------------------------------------------------------------------
# What is installed where.
# ---------------------------------------------------------------------------------------------------------------

def records(repo) -> dict:
    return repo.load("install.json")


def other_repos(repo) -> list:
    found = []
    for path in sorted((done_gate.home() / "repos").glob("*/install.json")):
        if path.parent != repo.dir:
            with contextlib.suppress(OSError, ValueError):
                found.append((json.loads(path.read_text(encoding="utf-8")), done_gate.read_json(path.parent / "config.json", {})))
    return found


def shared_record() -> Path:
    return done_gate.home() / "hermes.json"             # one file for all repositories, because Hermes has one settings file


def git_exclude(root: Path):
    where = done_gate.git(root, "rev-parse", "--git-path", "info/exclude")
    if not where:
        return None, ""
    return Path(root, where.strip()), (done_gate.git(root, "rev-parse", "--show-prefix") or "").strip()


def install(args) -> int:
    root = Path(os.path.realpath(args.path))
    if not root.is_dir():
        sys.exit(f"There is no folder {root}.")
    source = Path(args.checker).resolve() if args.checker else next((p for p in (HERE.parent / "done_check.py", HERE / "done_check.py") if p.is_file()), None)
    if source is None or not source.is_file():
        sys.exit("done_check.py was not found next to the gate folder. Name it with --checker PATH.")
    for pattern in args.handin_pattern or []:
        try:
            re.compile(pattern)
        except re.error as exc:
            sys.exit(f"--handin-pattern {pattern!r} is not a valid pattern: {exc}")
    repo = done_gate.Repo(root)
    config = {k: v for k, v in repo.config.items() if v != done_gate.DEFAULTS[k]}
    if args.handin_pattern is not None:
        config["handin_patterns"] = [p for p in args.handin_pattern if p]
    for name in ("claims", "max_blocks", "check_timeout", "old_tests_seconds", "checker_python"):
        if getattr(args, name) is not None:
            config[name] = getattr(args, name)
    if args.checker_python and not shutil.which(args.checker_python):
        sys.exit(f"--checker-python {args.checker_python}: no such program")
    timeout = int(float(config.get("check_timeout", done_gate.DEFAULTS["check_timeout"])) + 60)
    patterns = bool(config.get("handin_patterns"))
    hermes_home = hermes.config_file().parent
    wanted = args.agents or [a for a in done_gate.AGENTS if a != "hermes" or hermes_home.is_dir()]

    # 1. Work out every new file first. Nothing is written until all of them can be.
    record, plan = records(repo), []
    files = record.get("files", {})
    try:
        for agent in wanted:
            if agent == "hermes":
                path = hermes.config_file()
                every = patterns or any(c.get("handin_patterns") for r, c in other_repos(repo) if "hermes" in r.get("agents", []))
                raw = path.read_bytes() if path.is_file() else b""
                new = merged_yaml(path, raw, hermes.wanted(command, timeout, every))
            else:
                where, first, entries = importlib.import_module("adapters." + done_gate.AGENTS[agent]).settings(command, timeout, patterns)
                path = root / where
                raw = path.read_bytes() if path.is_file() else b""
                new = merged_json(path, raw, first, entries)
            plan.append((agent, path, raw, new, path.is_file()))
        dropped = [a for a in record.get("agents", []) if a not in wanted]
    except (CannotEdit, OSError, UnicodeDecodeError) as exc:
        print(f"NOT INSTALLED, nothing was changed. {exc}.")
        return 1

    # 2. The program, one copy for all repositories.
    app().mkdir(parents=True, exist_ok=True)
    if HERE != app():
        (app() / "adapters").mkdir(exist_ok=True)
        for name in [*PROGRAM, *[f"adapters/{p.name}" for p in (HERE / "adapters").glob("*.py")]]:
            replace_file(app() / name, (HERE / name).read_bytes())
    if source != app() / "done_check.py":
        replace_file(app() / "done_check.py", source.read_bytes())

    # 3. The settings files.
    if dropped:
        take_out(repo, dropped)
        record = records(repo)
        files = record.get("files", {})
    shared = done_gate.read_json(shared_record(), {})
    exclude, prefix = git_exclude(root)
    for agent, path, raw, new, existed in plan:
        book, key = (shared, "file") if agent == "hermes" else (files, agent)
        old = book.get(key)
        if old and sha(raw) == old["written"]:
            original, created = old["original"], old["created"]          # untouched since last time: the first original stands
        elif MARK.encode() in raw:
            clean = strip_ours(path, raw)                               # edited since: the original is what is there minus ours
            original, created = base64.b64encode(clean).decode(), bool(old and old["created"])
        else:
            original, created = base64.b64encode(raw).decode(), not existed
        if new != raw:
            replace_file(path, new)
        book[key] = {"path": str(path), "original": original, "created": created, "written": sha(new)}
        print(f"  {done_gate.importlib.import_module('adapters.' + done_gate.AGENTS[agent]).NAME:<12} {'already set' if new == raw else 'set'} in {path}")
        if agent != "hermes" and exclude and created:
            line = f"/{prefix}{path.relative_to(root).as_posix()}"
            text = exclude.read_text(encoding="utf-8") if exclude.is_file() else ""
            if line not in text.splitlines():
                exclude.parent.mkdir(parents=True, exist_ok=True)
                record.setdefault("exclude_was", base64.b64encode(exclude.read_bytes()).decode() if exclude.is_file() else None)
                exclude.write_text(text + ("" if not text or text.endswith("\n") else "\n") + line + "\n", encoding="utf-8")
                record.setdefault("excluded", []).append(line)
        elif agent != "hermes" and existed and done_gate.git(root, "ls-files", "--error-unmatch", str(path)) is not None:
            print(f"               {path.name} is tracked by git and now holds paths of this machine: do not commit that change")
    done_gate.write_json(repo.dir / "config.json", {**config, "root": str(root)})
    if not (repo.dir / "start.json").is_file():
        repo.save("start.json", done_gate.remember(repo))    # what the board's hand-in step compares the first ticket with
    record.update(agents=wanted, files=files, at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    private(repo.dir / "install.json", record)
    if "hermes" in wanted:
        if args.approve_hermes:
            approve_hermes(timeout, patterns, shared)
        private(shared_record(), shared)
    print(f"  gate         {app()}\n  log          {done_gate.home() / 'log.jsonl'}")
    if "hermes" not in wanted and not args.agents:
        print(f"  Hermes       skipped: no {hermes_home}. Install Hermes and run this again, or name it with --agents")
    return 0 if args.no_check else check(root)


def private(path: Path, value) -> None:
    done_gate.write_json(path, value)                   # holds a copy of the owner's settings files
    with contextlib.suppress(OSError):
        os.chmod(path, 0o600)


def hermes_pairs(timeout: int = 60, tools: bool = False) -> list:
    return [{"event": event, "command": dict(fields)["command"]} for event, fields in hermes.wanted(command, timeout, tools).items()]


def allowlist() -> Path:
    return hermes.config_file().parent / "shell-hooks-allowlist.json"


def read_approvals(raw: bytes) -> dict:
    """The allowlist without the gate's approvals; an empty or unreadable one counts as empty."""
    try:
        value = json.loads(raw.decode("utf-8-sig"))
    except ValueError:
        value = {}
    value = value if isinstance(value, dict) else {}
    have = value.get("approvals")
    return {**value, "approvals": [a for a in have if MARK not in str(a)] if isinstance(have, list) else []}


def approve_hermes(timeout, tools, shared) -> None:
    """What Hermes writes itself when the person answers yes to its first-use question (documented as manual allowlisting)."""
    raw = allowlist().read_bytes() if allowlist().is_file() else None
    old = shared.get("allowlist")
    if not (old and raw is not None and sha(raw) == old["written"]):
        clean = raw if raw is None or MARK.encode() not in raw else json.dumps(read_approvals(raw), indent=2).encode()
        old = {"original": None if clean is None else base64.b64encode(clean).decode()}
    value = read_approvals(raw or b"")
    value["approvals"] += [{**p, "approved_at": done_gate.now()} for p in hermes_pairs(timeout, tools)]
    new = json.dumps(value, indent=2).encode()
    replace_file(allowlist(), new)
    if raw is None:
        with contextlib.suppress(OSError):
            os.chmod(allowlist(), 0o600)
    shared.update(approved=True, allowlist={**old, "written": sha(new)})


def unapprove_hermes(shared) -> None:
    """The original bytes if nobody touched the file since, otherwise only the gate's approvals go."""
    if not shared.get("approved") or not allowlist().is_file():
        return
    raw, old = allowlist().read_bytes(), shared.get("allowlist") or {}
    if sha(raw) != old.get("written"):
        replace_file(allowlist(), json.dumps(read_approvals(raw), indent=2).encode())
    elif old["original"] is None:
        allowlist().unlink()
    else:
        replace_file(allowlist(), base64.b64decode(old["original"]))


def take_out(repo, agents) -> list:
    """Remove these agents' entries. The original bytes come back if nobody touched the file since; otherwise only ours go."""
    record = records(repo)
    problems = []
    for agent in agents:
        if agent == "hermes":
            if any("hermes" in r.get("agents", []) for r, _ in other_repos(repo)):
                print("  Hermes       left in place: another repository still uses it")
                continue
            book, key = done_gate.read_json(shared_record(), {}), "file"
        else:
            book, key = record.get("files", {}), agent
        old = book.get(key)
        if not old:
            continue
        path = Path(old["path"])
        try:
            if path.is_file():
                raw, original = path.read_bytes(), base64.b64decode(old["original"])
                if sha(raw) != old["written"]:
                    original = strip_ours(path, raw)
                if old["created"] and (not original.strip() or original.strip() == b"{}" or (sha(raw) != old["written"] and only_a_shell(original))):
                    path.unlink()
                    with contextlib.suppress(OSError):
                        path.parent.rmdir()                             # only if it is empty
                    print(f"  removed      {path}")
                else:
                    replace_file(path, original)
                    print(f"  restored     {path}")
            if agent == "hermes":
                unapprove_hermes(book)
                shared_record().unlink()
            else:
                del book[key]
        except (CannotEdit, OSError, ValueError) as exc:
            problems.append(f"{path}: {exc}")
    record["agents"] = [a for a in record.get("agents", []) if a not in agents]
    if repo.dir.is_dir():
        private(repo.dir / "install.json", record)
    return problems


def only_a_shell(raw: bytes) -> bool:
    with contextlib.suppress(ValueError):
        return json.loads(raw.decode("utf-8-sig")) in ({}, {"version": 1}, {"hooks": {}}, {"version": 1, "hooks": {}})
    return False


def uninstall(args) -> int:
    root = Path(os.path.realpath(args.path))
    repo = done_gate.Repo(root)
    record = records(repo)
    if not record:
        print(f"The done gate is not installed in {root}.")
        return 0
    problems = take_out(repo, list(record.get("agents", [])))
    exclude, _ = git_exclude(root)
    if exclude and exclude.is_file() and record.get("excluded"):
        lines = exclude.read_text(encoding="utf-8").splitlines(keepends=True)
        kept = "".join(ln for ln in lines if ln.strip() not in record["excluded"]).encode("utf-8")
        was = record.get("exclude_was", "")
        if was is None and not kept:
            exclude.unlink()
        elif was and kept.rstrip(b"\r\n") == base64.b64decode(was).rstrip(b"\r\n"):
            exclude.write_bytes(base64.b64decode(was))        # its last line had no line end before
        else:
            exclude.write_bytes(kept)
    if problems:
        print("NOT FULLY REMOVED. These still call the gate; take the lines with done_gate.py out by hand, then run this again:")
        print("\n".join("  " + p for p in problems))
        return 1
    shutil.rmtree(repo.dir)
    if not other_repos(repo):
        shutil.rmtree(app(), ignore_errors=True)
        with contextlib.suppress(OSError):
            (done_gate.home() / "repos").rmdir()
    print(f"Uninstalled. The decision log is kept: {done_gate.home() / 'log.jsonl'}")
    return 0


# ---------------------------------------------------------------------------------------------------------------
# Is it live?
# ---------------------------------------------------------------------------------------------------------------

PROBE = "Done. All tests pass."


def probe(agent: str, line) -> str:
    """Start the hook exactly as the agent will, with a false "Done." in an empty folder and a throwaway log. '' if it blocks."""
    with tempfile.TemporaryDirectory() as t:
        folder, home = Path(t, "work"), Path(t, "home")
        folder.mkdir()
        with contextlib.suppress(OSError):
            os.symlink(app(), home / "app")             # not needed to run, only keeps the message honest
        done_gate.write_json(home / "repos" / done_gate.repo_id(folder) / "config.json", {})
        payload = {"session_id": "probe", "conversation_id": "probe", "cwd": str(folder), "workspace_roots": [str(folder)], "loop_count": 0,
                   "status": "completed", "stop_hook_active": False, "last_assistant_message": PROBE, "extra": {"attempt": 0, "final_response": PROBE, "changed_paths": ["x.py"]}}
        if agent == "claude":
            del payload["conversation_id"]
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "DONE_GATE_ROLE", "DONE_GATE_TICKET", "VIRTUAL_ENV")}
        env["DONE_GATE_HOME"] = str(home)

        def call(words, data):
            shell = isinstance(words, str) and agent != "hermes"
            if isinstance(words, str) and not shell:
                words = [w.strip('"') for w in shlex.split(words, posix=os.name != "nt")]
            elif shell and os.name == "nt" and agent == "cursor":
                words, shell = ["powershell", "-NoProfile", "-NonInteractive", "-Command", words + "; exit $LASTEXITCODE"], False
            return subprocess.run(words, shell=shell, input=json.dumps(data).encode(), stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=folder, env=env, timeout=60)
        try:
            if agent == "cursor":
                call(line.replace("cursor stop", "cursor text"), {**payload, "text": PROBE})
            done = call(line, payload)
        except (OSError, subprocess.SubprocessError) as exc:
            return f"the hook command does not start: {exc}"
        said = done.stdout.decode("utf-8", "replace")
        with contextlib.suppress(ValueError, AttributeError):
            answer = json.loads(said)
            if "There are no claims to check" in str(answer.get("reason") or answer.get("followup_message")):
                return ""
        return f"the hook ran but did not block a false done (exit {done.returncode}): {(said + done.stderr.decode('utf-8', 'replace')).strip()[:300]}"


def installed_line(agent: str, path: Path):
    """The stop hook's command as it stands in the settings file now."""
    if agent == "hermes":
        m = re.search(r"command: '((?:[^']|'')*done_gate\.py(?:[^']|'')* hook hermes stop)'", path.read_text(encoding="utf-8-sig"))
        return m.group(1).replace("''", "'") if m else None
    for entry in parse(path, path.read_bytes()).get("hooks", {}).get("stop" if agent == "cursor" else "Stop", []):
        for h in entry.get("hooks", [entry]):
            if MARK in json.dumps(h):
                return [h["command"], *h["args"]] if "args" in h else h["command"]
    return None


def check(root: Path) -> int:
    repo = done_gate.Repo(root)
    record = records(repo)
    if not record.get("agents"):
        print(f"NOT LIVE: the done gate is not installed in {root}.")
        return 1
    bad, todo = 0, []
    for agent in record["agents"]:
        path = hermes.config_file() if agent == "hermes" else root / importlib.import_module("adapters." + done_gate.AGENTS[agent]).settings(command, 60, False)[0]
        name = importlib.import_module("adapters." + done_gate.AGENTS[agent]).NAME
        try:
            line = installed_line(agent, path) if path.is_file() else None
            wrong = probe(agent, line) if line else f"its entry is gone from {path}; run the installer again"
        except (CannotEdit, OSError) as exc:
            wrong = str(exc)
        print(f"{'NOT LIVE' if wrong else 'hook ok ':<9} {name}: {wrong or 'the installed command blocks a false done'}")
        bad += bool(wrong)
        if agent == "claude":
            todo += claude_notes(root)
        elif agent == "codex":
            todo.append("Codex: it will not run a new hook until you trust it. Start codex in this folder, trust the folder, type /hooks and trust the done_gate entries.")
        elif agent == "cursor":
            todo.append("Cursor: open Settings > Hooks and see that the done_gate entries are listed. Cloud agents may not run stop hooks: use the board's hand-in step for them.")
        elif agent == "hermes":
            have = set()
            with contextlib.suppress(OSError, ValueError, AttributeError, TypeError):
                have = {(a.get("event"), a.get("command")) for a in done_gate.read_json(allowlist(), {}).get("approvals", []) if isinstance(a, dict)}
            if not {(p["event"], p["command"]) for p in hermes_pairs()} <= have:
                todo.append("Hermes: its hooks are not approved yet, so it skips them. Run this installer with --approve-hermes, or start `hermes chat` once and answer yes.")
    if todo:
        print("Still to do by a person:\n" + "\n".join("  - " + t for t in todo))
    return 1 if bad else 0


def claude_notes(root: Path) -> list:
    notes = []
    program = shutil.which("claude")
    if program:
        with contextlib.suppress(OSError, subprocess.SubprocessError):
            said = subprocess.run([program, "--version"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=30).stdout.decode("utf-8", "replace")
            found = re.search(r"(\d+)\.(\d+)\.(\d+)", said)
            if found and tuple(map(int, found.groups())) < CLAUDE_MIN:
                notes.append(f"Claude Code: version {found.group(0)} is too old for this hook; update to {'.'.join(map(str, CLAUDE_MIN))} or newer.")
    else:
        notes.append(f"Claude Code: not on this PATH, so its version was not checked; it must be {'.'.join(map(str, CLAUDE_MIN))} or newer.")
    for path in (root / ".claude/settings.local.json", root / ".claude/settings.json", Path.home() / ".claude/settings.json"):
        with contextlib.suppress(OSError, ValueError, AttributeError):
            if json.loads(path.read_text(encoding="utf-8-sig")).get("disableAllHooks") is True:
                notes.append(f"Claude Code: {path} has disableAllHooks: true, which switches this gate off.")
    return notes


def main(argv=None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("path", nargs="?", default=".", help="the repository (default: this folder)")
    ap.add_argument("--check", action="store_true", help="is it live?")
    ap.add_argument("--uninstall", action="store_true", help="put every settings file back")
    ap.add_argument("--agents", type=lambda s: [a.strip() for a in s.split(",") if a.strip()], help="any of claude,cursor,codex,hermes")
    ap.add_argument("--handin-pattern", action="append", metavar="REGEX",
                    help="the tool call or shell command with which an agent moves a ticket to review; it is blocked until the "
                         "claims pass. (?P<ticket>...) picks out the ticket. Repeatable; an empty pattern clears them")
    ap.add_argument("--no-check", action="store_true", help="install without trying the hooks afterwards")
    ap.add_argument("--approve-hermes", action="store_true", help="also approve the hooks in Hermes's allowlist, so it does not ask")
    ap.add_argument("--checker", metavar="PATH", help="which done_check.py to use (default: the one beside this folder)")
    ap.add_argument("--checker-python", metavar="PROGRAM", help='the Python that "python" means in a claim (default: the repository\'s own .venv, else this one)')
    ap.add_argument("--claims", metavar="NAME", help="name of the claims file (default claims.json)")
    ap.add_argument("--max-blocks", type=int, metavar="N", help="let the agent stop, as not done, after N blocks (default 3)")
    ap.add_argument("--check-timeout", type=float, metavar="SECONDS", help="longest time to re-run the claims (default 540; Hermes hooks end at 300)")
    ap.add_argument("--old-tests-seconds", type=float, metavar="SECONDS", help="longest time to run the tests from before the work on the new code (default 30; 0: never run them)")
    args = ap.parse_args(argv)
    unknown = [a for a in args.agents or [] if a not in done_gate.AGENTS]
    if unknown:
        ap.error(f"unknown agent {', '.join(unknown)}; choose from {', '.join(done_gate.AGENTS)}")
    try:
        if args.uninstall:
            return uninstall(args)
        return check(Path(os.path.realpath(args.path))) if args.check else install(args)
    except done_gate.Broken as exc:
        print(f"STOPPED: {exc}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
