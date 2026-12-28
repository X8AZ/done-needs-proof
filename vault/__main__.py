"""Locked sessions and checked memory, on this machine only.

    python3 -m vault init --recovery FILE          make a vault; FILE gets the recovery key and must be kept somewhere else
    python3 -m vault scan LOG [--reveal]           show what would be removed from a log; locks nothing
    python3 -m vault watch LOG [--every SECONDS]   lock a log piece by piece while the session runs (stop with Ctrl-C)
    python3 -m vault add LOG-OR-ID                 lock what is new, once
    python3 -m vault close ID                      lock the rest and say that this was all
    python3 -m vault list | removed ID             the sessions; what was taken out of one, and from which lines
    python3 -m vault verify ID-OR-FOLDER           is it what was sealed, and if not, which piece was changed
    python3 -m vault read ID-OR-FOLDER             print the cleaned session
    python3 -m vault share ID FOLDER [--to KEY]    give one session away, and no other
    python3 -m vault destroy ID --yes              make one session unreadable for good
    python3 -m vault drill --recovery FILE         prove that the recovery key works
    python3 -m vault recover --with FILE --new-recovery FILE    after losing one of the two keys
    python3 -m vault log-line ID                   the Session-Log line for a commit message
    python3 -m vault prices [ID]                   what outside storage would cost (none of it is built)
    python3 -m vault done CLAIM --author NAME [--commit ID] [--session ID]
    python3 -m vault memory save | check | cancel | load | verify | trust       (each has --help)
    python3 -m vault connector --author NAME       the MCP server

The vault is ~/.done-vault, or --vault FOLDER before the command, or DONE_VAULT.
Exit code: 0 good; 1 something was changed; 2 it could not be done; 3 no sign of a change, but not all of it is protected.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from pathlib import Path

from vault import storage
from vault.base import VaultError
from vault.chain import pin
from vault.done import Claims
from vault.memory import LIMIT, Memory
from vault.redact import Cleaner, summary
from vault.seals import Journal
from vault.sessions import Shared, Vault, encode, lines_of


def values(path: str) -> tuple[str, ...]:
    """Secrets the owner names: one on each line, or NAME=value as in a .env file. Read, used, not kept."""
    if not path:
        return ()
    rows = [line.strip() for line in Path(path).read_text().splitlines()]
    return tuple(v for r in rows if r and r[0] != "#" and len(v := r.partition("=")[2].strip("\"'") if r.partition("=")[0].isidentifier() and "=" in r else r) >= 4)


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python3 -m vault", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--vault", default=os.environ.get("DONE_VAULT") or "~/.done-vault")
    sub = ap.add_subparsers(dest="what", required=True, metavar="COMMAND")

    def cmd(name, *args, under=sub, **options):
        p = under.add_parser(name)
        for a in args:
            p.add_argument(a)
        for o, extra in options.items():
            p.add_argument("--" + o.strip("_").replace("_", "-"), **extra)
        return p
    needed, text, flag, many = {"required": True}, {"default": ""}, {"action": "store_true"}, {"action": "append", "default": []}
    cmd("init", recovery=needed)
    known = {"default": "", "help": "a file with secrets of yours that must go, one on each line or NAME=value"}
    form = {"choices": ["jsonl", "text"], "default": ""}
    cmd("scan", "log", reveal=flag, known=known, form=form)
    cmd("watch", "log", every={"type": float, "default": 60}, known=known, form=form)
    cmd("add", "log", known=known, form=form)
    cmd("close", "session", known=known)
    cmd("list"), cmd("removed", "session")
    for name in ("verify", "read"):
        cmd(name, "session", key=text, journal={"default": "", "help": "your own older copy of the sender's journal"},
            seen={"default": "", "help": "a record you saw before: NUMBER:FINGERPRINT"}, text={"default": "", "help": "a readable copy to compare with"})
    cmd("share", "session", "folder", to={"default": "", "help": "the reader's public key, or a file with it"})
    cmd("destroy", "session", yes=flag)
    cmd("drill", recovery=needed)
    cmd("recover", with_={"required": True, "dest": "left"}, new_recovery=needed)
    cmd("log-line", "session")
    cmd("prices").add_argument("session", nargs="?")
    cmd("done", "claim", author=needed, commit=text, session=text, replaces={"type": int, "default": 0})
    cmd("connector", author=needed, limit={"type": int, "default": LIMIT})
    mem = sub.add_parser("memory").add_subparsers(dest="memory", required=True)
    cmd("save", "lesson", under=mem, evidence=needed, author=needed, builds_on=many, replaces=text)
    cmd("check", "block", under=mem, verdict={"required": True, "choices": ["passed", "failed"]}, checker=needed, key=needed, how=needed)
    cmd("cancel", "block", under=mem, reason=needed, by=needed, key=text)
    cmd("load", under=mem, limit={"type": int, "default": LIMIT}, about=text, unchecked=flag, seen=text)
    cmd("verify", under=mem, seen=text)
    cmd("trust", "name", "key", under=mem)
    return ap


def scan(a) -> int:
    lines = lines_of(Path(a.log).read_bytes())
    cleaner = Cleaner(a.form or ("jsonl" if a.log.endswith(".jsonl") else "text"), values(a.known))
    _, removed = cleaner.feed(lines)
    print(summary(removed))
    if a.reveal:
        shown = {r.number: r for r in removed}
        firsts = {}
        for value, number in cleaner.numbers.items():
            firsts.setdefault(number, value)
        for number in sorted(shown):
            print(f"#{number}  {shown[number].kind}, line {shown[number].line}: {encode(firsts[number]).decode('utf-8', 'replace')!r}")
    else:
        print("Nothing was locked. Add --reveal to see the values themselves, on this screen only.")
    return 0


def watch(vault: Vault, a) -> int:
    log = str(Path(a.log).expanduser().absolute())
    session = next((s for s in vault.sessions() if vault.source(s)["log"] == log and vault.is_open(s)), "") or vault.start(log, a.form)
    print(f"Session {session}. New lines are locked every {a.every:g} seconds. Stop with Ctrl-C.", flush=True)
    try:
        while True:
            added = vault.add(session, known=values(a.known))
            if added.pieces:
                print(added.text(), flush=True)
            time.sleep(max(a.every, 0.2))
    except KeyboardInterrupt:
        print(vault.add(session, known=values(a.known)).text())
        print(f"Stopped. The session is still open: go on with the same command, or end it with: python3 -m vault close {session}")
    return 0


def memory(vault: Vault, a) -> int:
    m = Memory(vault.folder, vault.sealer)
    if a.memory == "trust":
        print(m.trust(a.name, a.key))
    elif a.memory == "save":
        r = m.save(a.lesson, a.evidence, a.author, a.builds_on, a.replaces)
        print(f"Block {r.n}, NOT CHECKED: {r.body['lesson']}")
    elif a.memory == "check":
        r = m.judge(a.block, a.verdict, a.checker, a.key, a.how)
        print(f"Block {r.n}: {a.checker} says {a.verdict}: {r.body['lesson']}")
    elif a.memory == "cancel":
        r = m.cancel(a.block, a.reason, a.by, a.key)
        print(f"Block {r.n}. " + ("Cancelled for good." if a.key else "The lesson no longer loads, until a checker passes it again."))
    elif a.memory == "load":
        print(m.load(a.limit, a.about, a.unchecked, a.seen))
        return 1 if m.check(a.seen).changed else 0
    else:
        found = m.check(a.seen)
        print(found.text())
        return found.code
    return 0


def run(a) -> int:
    vault = Vault(a.vault)
    if a.what == "scan":
        return scan(a)
    if a.what == "init":
        print(vault.init(a.recovery))
    elif a.what in ("verify", "read"):
        shared = Shared(a.session, a.key, Journal(a.journal) if a.journal else None) if Path(a.session).is_dir() else None
        if a.what == "read":
            sys.stdout.buffer.write(shared.read() if shared else vault.read(a.session, a.key or None))
            return 0
        seen, text = pin(a.seen) if a.seen else None, Path(a.text).read_bytes() if a.text else None
        found = shared.verify(seen, text) if shared else vault.verify(a.session, a.key or None, seen=seen, text=text)
        print(found.text())
        return found.code
    elif a.what == "prices":
        ids = [a.session] if a.session else vault.sessions()
        sizes = [r.body["size"] for s in ids for r in vault.pieces(s)]
        print(storage.prices(sum(sizes), len(sizes)))
    else:
        vault.publics()
        if a.what == "watch":
            return watch(vault, a)
        if a.what == "memory":
            return memory(vault, a)
        if a.what == "connector":
            from vault.connector import server
            server(vault, a.author, a.limit).run()
        elif a.what == "add":
            log = str(Path(a.log).expanduser().absolute())
            session = a.log if a.log in vault.sessions() else next((s for s in vault.sessions() if vault.source(s)["log"] == log and vault.is_open(s)), "")
            session = session or vault.start(log, a.form)
            print(f"Session {session}\n{vault.add(session, known=values(a.known)).text()}")
        elif a.what == "close":
            print(vault.close(a.session, values(a.known)).text() + "\nClosed.")
        elif a.what == "list":
            for s in vault.sessions():
                pieces = vault.pieces(s)
                state = "open" if vault.is_open(s) else "closed" if vault.key_file(s).exists() else "KEY DESTROYED"
                print(f"{s}  {state}, {len(pieces)} pieces, {sum(r.body['size'] for r in pieces):,} bytes locked, {vault.source(s)['log']}")
        elif a.what == "removed":
            print(summary(vault.removed(a.session)))
        elif a.what == "share":
            to = Path(a.to).read_text().strip() if a.to and not a.to.startswith("age1") else a.to
            print(vault.share(a.session, a.folder, to))
        elif a.what == "destroy":
            if not a.yes:
                raise VaultError(f"this cannot be undone, not even with the recovery key. If you are sure: python3 -m vault destroy {a.session} --yes")
            print(vault.destroy(a.session))
        elif a.what == "drill":
            print(vault.drill(a.recovery))
        elif a.what == "recover":
            print(vault.recover(a.left, a.new_recovery))
        elif a.what == "log-line":
            print(vault.log_line(a.session))
        elif a.what == "done":
            r, warnings = Claims(vault).seal(a.claim, a.commit, a.author, a.session, a.replaces)
            print("\n".join([f"Claim {r.n}, fingerprint {r.mark}", *warnings]))
    return 0


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    try:
        return run(a)
    except (VaultError, OSError) as exc:
        print(f"{'' if isinstance(exc, VaultError) else 'could not do it: '}{exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
