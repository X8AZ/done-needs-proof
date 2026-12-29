"""Locked sessions and checked memory, on this machine only.

    python3 -m vault init --recovery FILE          make a vault; FILE gets the recovery key and must be kept somewhere else
    python3 -m vault scan LOG [--reveal]           show what would be removed from a log; locks nothing
    python3 -m vault scan ID [--reveal]            search a locked session once more: what is still in it? Do this before you share it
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
    python3 -m vault tour                          the whole path once, on a made-up session, in a folder that is thrown away
    python3 -m vault done CLAIM --author NAME [--commit ID] [--repository NAME] [--session ID]
    python3 -m vault claim list | verify N         the claims with their verdicts; one of them: is it what was sealed, since when, who checked it
    python3 -m vault claim verdict N --verdict passed|failed --checker NAME --key KEY --how WORDS [--evidence FILE]
    python3 -m vault claim give N FILE             one claim with its proofs in one file, for somebody else
    python3 -m vault claim check FILE [--explorer URL] [--stamps FOLDER] [--checker KEY.pub] [--session FOLDER]     what that person runs
    python3 -m vault seal                          hand over to the sealed history whatever has no seal yet
    python3 -m vault stamp [--send]                show what an outside stamp would send; it stays as shown until --send sends it (off unless switched on)
    python3 -m vault memory save | show | check | cancel | load | verify | trust | checkers | distrust | accept-older     (each has --help)
    python3 -m vault connector --author NAME       the MCP server
    python3 -m vault vote new | packet | cast | close | open | missed | show | list | give | check | connector | tour     sealed blind votes
                                                   (each has --help)

list, verify, claim list, claim verify and memory verify also take --explorer URL (asked for Bitcoin blocks by number, nothing else)
and --stamps FOLDER.
The vault is ~/.done-vault, or --vault FOLDER before the command, or DONE_VAULT.
Exit code: 0 good; 1 something was changed; 2 it could not be done; 3 no sign of a change, but not all of it is protected.
"""

from __future__ import annotations

import argparse
import builtins
import os
import sys
import time
from dataclasses import replace
from pathlib import Path

from app.history import sha
from app.settings import Settings
from app.stamp import StampError
from vault import storage, votes_cli
from vault.base import Changed, VaultError, plain, quoted
from vault.chain import pin
from vault.done import Claims, check_file
from vault.memory import LIMIT, Memory
from vault.redact import Cleaner, summary
from vault.seals import Carried, SealedHistory
from vault.sessions import Shared, Vault, came_with, encode, known_values, lines_of


def print(*text, **options) -> None:
    """All that this program shows goes through here, so that nothing in it can hide, colour or forge a line, whichever file it came from."""
    builtins.print(*map(plain, text), **options)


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
    known = {"default": "", "help": "a file with secrets of yours that must go, one on each line or NAME=value; remembered for the session; 'none' ends that"}
    form = {"choices": ["jsonl", "text"], "default": ""}
    cmd("scan", "log", reveal=flag, known=known, form=form)
    cmd("watch", "log", every={"type": float, "default": 60}, known=known, form=form)
    cmd("add", "log", known=known, form=form)
    cmd("close", "session", known=known)
    cmd("removed", "session")
    look = {"explorer": {"default": "", "help": "an Esplora block explorer, for example https://blockstream.info/api"},
            "stamps": {"action": "append", "default": [], "help": "a folder with a copy of the stamps that was kept somewhere else"}}
    cmd("list", **look)
    for name in ("verify", "read"):
        cmd(name, "session", key=text, history={"default": "", "help": "your own older copy of the sender's history.jsonl"}, **look,
            seen={"default": "", "help": "a record you saw before: NUMBER:FINGERPRINT"}, text={"default": "", "help": "a readable copy to compare with"})
    cmd("share", "session", "folder", to={"default": "", "help": "the reader's public key, or a file with it"})
    cmd("destroy", "session", yes=flag)
    cmd("drill", recovery=needed)
    cmd("recover", with_={"required": True, "dest": "left"}, new_recovery=needed)
    cmd("log-line", "session")
    cmd("prices").add_argument("session", nargs="?")
    cmd("tour")
    cmd("seal"), cmd("stamp", send=flag)
    cmd("done", "claim", author=needed, commit=text, repository=text, session=text, replaces={"type": int, "default": 0})
    claim, number = sub.add_parser("claim").add_subparsers(dest="claim", required=True), {"type": int}
    cmd("list", under=claim, **look)
    cmd("verify", under=claim, **look).add_argument("n", **number)
    cmd("verdict", under=claim, verdict={"required": True, "choices": ["passed", "failed"]}, checker=needed, key=needed, how=needed,
        evidence={"default": "", "help": "a file that shows it; a verdict row of the app is compared with the claim"}).add_argument("n", **number)
    give = cmd("give", under=claim)
    give.add_argument("n", **number), give.add_argument("file")
    cmd("check", "file", under=claim, checker={"action": "append", "default": [], "help": "the public key of a checker you trust"},
        session={"default": "", "help": "the shared session that belongs to it"}, **look)
    votes_cli.commands(cmd, sub, look)
    cmd("connector", author=needed, limit={"type": int, "default": LIMIT})
    mem = sub.add_parser("memory").add_subparsers(dest="memory", required=True)
    cmd("save", "lesson", under=mem, evidence=needed, author=needed, builds_on=many, replaces=text)
    cmd("show", "block", under=mem)
    cmd("check", "block", under=mem, verdict={"required": True, "choices": ["passed", "failed"]}, checker=needed, key=needed, how=needed,
        cancels={"default": "", "help": "this lesson corrects that block, which is wrong: cancel it for good"},
        keeps={"default": "", "help": "this lesson was meant to replace that block, which is right: do not cancel it"})
    cmd("cancel", "block", under=mem, reason=needed, by=needed, key=text)
    cmd("load", under=mem, limit={"type": int, "default": LIMIT}, about=text, unchecked=flag, seen=text)
    cmd("verify", under=mem, seen=text, **look)
    cmd("trust", "name", "key", under=mem), cmd("checkers", under=mem), cmd("distrust", "name", under=mem)
    cmd("accept-older", under=mem, yes=flag)
    return ap


def sessions(vault: Vault) -> int:
    for s in vault.sessions():
        pieces = vault.pieces(s)
        state = "KEY DESTROYED" if not vault.key_file(s).exists() else "open" if vault.is_open(s) else "closed"
        print(f"{s}  {state}, {len(pieces)} pieces, {sum(r.body['size'] for r in pieces):,} bytes locked, {quoted(log, 500) if (log := vault.source(s)['log']) else 'path wiped'}")
    if (found := vault.left_over()).changed:
        print(found.text())
        return found.code
    return 0


def scan(vault: Vault, a) -> int:
    locked = a.log in vault.sessions()
    if locked:
        cleaner, removed, remarks = vault.look_again(a.log)
        print("\n".join(["Searched the locked session itself. What is named here is STILL IN IT:" if removed else "Searched the locked session itself.",
                         summary(removed, cleaner.left).replace("Removed ", "Found ", 1), *vault.doubts(a.log), *remarks]))
    else:
        known, problems = known_values(a.known) if a.known else ((), [])
        cleaner = Cleaner(a.form or ("jsonl" if a.log.endswith(".jsonl") else "text"), known)
        _, removed = cleaner.feed(lines_of(Path(a.log).read_bytes()))
        print("\n".join([summary(removed, cleaner.left), *problems]))
    if a.reveal:
        shown = {r.number: r for r in removed}
        firsts = {}
        for value, number in cleaner.numbers.items():
            firsts.setdefault(number, value)
        for number in sorted(shown):
            print(f"#{number}  {shown[number].kind}, line {shown[number].line}: {quoted(encode(firsts[number]).decode('utf-8', 'replace'), 10**6)}")
    else:
        print(("" if locked else "Nothing was locked. ") + "Add --reveal to see the values themselves, on this screen only.")
    return 0


def open_one(vault: Vault, log: str) -> str:
    """The session that this log is being locked as, or nothing."""
    with vault.lock(reading=True):
        return next((s for s in vault.sessions() if vault.source(s)["log"] == log and vault.is_open(s)), "")


def watch(vault: Vault, a) -> int:
    log = str(Path(a.log).expanduser().absolute())
    session = open_one(vault, log) or vault.start(log, a.form)
    print(f"Session {session}. New lines are locked every {a.every:g} seconds. Stop with Ctrl-C.", flush=True)
    try:
        while True:
            if not vault.is_open(session):
                print("The session was closed, so nothing more is locked.")
                return 0
            added = vault.add(session, known=a.known)
            if added.pieces:
                print(added.text(), flush=True)
            time.sleep(max(a.every, 0.2))
    except KeyboardInterrupt:
        print(vault.add(session, known=a.known).text())
        print(f"Stopped. The session is still open: go on with the same command, or end it with: python3 -m vault close {session}")
    return 0


def without_seal(problems: list[str]) -> int:
    """Said at once, because a record without a seal can be taken out again and nothing would miss it."""
    for p in problems:
        print(f"NOT YET SEALED: {p}")
    if problems:
        print("Until it has a seal, it could be changed or taken out and nothing would show it. Try again: python3 -m vault seal")
    return 3 if problems else 0


def memory(vault: Vault, a) -> int:
    m = Memory(vault.folder, vault.sealer)
    code = ask_memory(vault, m, a)
    for text in m.unread:
        print(text)
    return without_seal(m.chain.unsealed) or code


def ask_memory(vault: Vault, m: Memory, a) -> int:
    if a.memory == "trust":
        print(m.trust(a.name, a.key))
    elif a.memory == "save":
        r = m.save(a.lesson, a.evidence, a.author, a.builds_on, a.replaces)
        print("\n".join([f"Block {r.n}, NOT CHECKED: {quoted(r.body['lesson'], 600)}", *m.remarks(m.look(str(r.n))[1], m.state())]))
    elif a.memory == "show":
        print(m.show(a.block))
    elif a.memory == "check":
        r = m.judge(a.block, a.verdict, a.checker, a.key, a.how, a.cancels, a.keeps)
        print(f"Block {r.n}: {a.checker} says {a.verdict}. The lesson now:\n{m.show(a.block)}")
    elif a.memory == "checkers":
        print("\n".join(f"{name}, trusted since {since}, key {m.checkers()[name]}" for name, since in m.since().items()) or "Nobody is trusted to check.")
    elif a.memory == "distrust":
        print(m.distrust(a.name))
    elif a.memory == "accept-older":
        if not a.yes:
            raise VaultError("only for an older copy that you put back yourself. Cancellations written after it are lost. If that is what you want, add --yes")
        print(m.accept_older())
    elif a.memory == "cancel":
        r = m.cancel(a.block, a.reason, a.by, a.key)
        print(f"Block {r.n}. " + ("Cancelled for good." if a.key else "The lesson no longer loads, until a checker passes it again."))
    elif a.memory == "load":
        print(m.load(a.limit, a.about, a.unchecked, a.seen))
        return 1 if m.check(a.seen).changed else 0
    else:
        found = m.verify(a.seen)
        found.add(vault.left_over(), 0, "")
        print(found.text())
        return found.code
    return 0


def claim(vault: Vault, a) -> int:
    claims = Claims(vault)
    if a.claim == "verdict":
        r, said = claims.judge(a.n, a.verdict, a.checker, a.key, a.how, a.evidence)
        text, found = claims.verify(a.n)
        print("\n".join([f"Record {r.n}: {a.checker} says {a.verdict}.", *said, text, found.text()]))
        return without_seal(claims.chain.unsealed) or found.code
    elif a.claim == "give":
        print(claims.give(a.n, a.file))
    else:
        text, found = claims.list() if a.claim == "list" else claims.verify(a.n)
        print(text if a.claim == "list" else f"{text}\n{found.text()}")
        return found.code
    return 0


def outside(vault: Vault, a) -> int:
    """The only command that can send a stamp. It never sends anything that it has not shown first."""
    on = Settings(stamp=os.environ.get("DONE_VAULT_STAMP", "off"), stamp_calendars=os.environ.get("DONE_VAULT_CALENDARS", ""))
    try:
        if not a.send:
            seal, to = vault.sealer.prepare(), replace(on, stamp="opentimestamps").stamper().calendars
            if seal and (later := len(vault.sealer.rows) - seal.seq):
                print(f"{later} newer row{'s' * (later > 1)} of the history {'are' if later > 1 else 'is'} not in this one. Once it is sent, the next one takes them.")
            if not seal:
                print("There is nothing new to stamp." + (" --send asks after the stamps that are still waiting." if vault.sealer.stamps else ""))
                return 0
            print(f"NOTHING WAS SENT. This is all that would go out, for rows {seal.first} to {seal.seq} of the sealed history:\n  {sha(seal.written()).hex()}\n"
                  f"It is the SHA-256 of these four fields, which stay here:\n  {seal.written().decode()}\nIt would go to:\n  " + "\n  ".join(to) + "\n"
                  "These are public servers. They see that number, this machine's internet address and the time. They put a further fingerprint into the "
                  "Bitcoin chain, where it stays for ever. It costs nothing, and needs no account, wallet or key.\n"
                  "To send exactly this: DONE_VAULT_STAMP=opentimestamps python3 -m vault stamp --send")
            return 0
        stamper = on.stamper()
        if not stamper:
            raise VaultError("outside stamping is off, and nothing was sent. DONE_VAULT_STAMP=opentimestamps turns it on for one command; look first at what "
                             "would go out: python3 -m vault stamp")
        print("\n".join([*(vault.sealer.send(stamper) or ["Nothing was prepared and nothing is waiting. Look first: python3 -m vault stamp"]),
                         f"Copies of all stamps are in {vault.sealer.copies}. Give one to somebody else to keep: against you, only a copy that you cannot reach counts."]))
    except StampError as exc:
        raise VaultError(str(exc)) from None
    return 0


def a_folder(vault: Vault, name: str) -> bool:
    """Does this mean a shared session in a folder? Not if the vault has a session of that name: a folder with such a name can lie anywhere."""
    if name not in vault.sessions():
        return Path(name).is_dir()
    if Path(name).is_dir():
        print(f"This is session {name} of your vault. There is also a folder with this name here, and it was not looked at. For that one, write ./{name}", file=sys.stderr)
    return False


def run(a) -> int:
    if a.what == "tour":
        from vault.tour import tour
        try:
            return tour()
        except StampError as exc:
            raise VaultError(str(exc)) from None
    if a.what == "vote":
        return votes_cli.run(Vault(a.vault), a, print)
    vault, look = Vault(a.vault), {}
    if hasattr(a, "explorer"):
        look = {"explorer": a.explorer, "kept": a.stamps}
        if a.what == "claim" and a.claim == "check":
            text, found = check_file(a.file, Carried(**look), a.checker, a.session)
            print(f"{text}\n{found.text()}")
            return found.code
        folder = a.what in ("verify", "read") and a_folder(vault, a.session)
        if not folder:
            vault.sealer = SealedHistory(vault.folder / "history", **look)
    if a.what == "scan":
        return scan(vault, a)
    if a.what == "init":
        print(vault.init(a.recovery))
    elif a.what in ("verify", "read"):
        shared = Shared(a.session, a.key, Carried(a.history or came_with(a.session), **look)) if folder else None
        if a.what == "read":
            data = shared.read() if shared else vault.read(a.session, a.key or None)
            if sys.stdout.isatty():                     # a log can hold what a terminal obeys; a file or another program gets every byte
                print(data.decode("utf-8", "replace").replace("\t", "    "))
            else:
                sys.stdout.buffer.write(data)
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
        if a.what == "claim":
            return claim(vault, a)
        if a.what == "stamp":
            with vault.lock():
                return outside(vault, a)
        if a.what == "connector":
            from vault.connector import server
            server(vault, a.author, a.limit).run()
        elif a.what == "add":
            log = str(Path(a.log).expanduser().absolute())
            session = a.log if a.log in vault.sessions() else open_one(vault, log) or vault.start(log, a.form)
            print(f"Session {session}\n{vault.add(session, known=a.known).text()}")
        elif a.what == "seal":
            if code := without_seal(vault.seal_waiting()):
                return code
            print("Everything in this vault has a seal.")
        elif a.what == "close":
            print("\n".join([vault.close(a.session, a.known).text(), *vault.doubts(a.session), "Closed."]))
        elif a.what == "list":
            with vault.lock(reading=True):
                return sessions(vault)
        elif a.what == "removed":
            print("\n".join([summary(vault.removed(a.session)), *vault.doubts(a.session),
                             f"This is what the tool noticed. To search the locked session once more: python3 -m vault scan {a.session}"]))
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
            claims = Claims(vault)
            r, warnings = claims.seal(a.claim, a.commit, a.author, a.session, a.replaces, a.repository)
            print("\n".join([f"Claim {r.n}, fingerprint {r.mark}", *warnings,
                             f"Who has checked it, and since when it is shown to exist: python3 -m vault claim verify {r.n}"]))
            return without_seal(claims.chain.unsealed)
    return 0


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    for out in (sys.stdout, sys.stderr):
        if hasattr(out, "reconfigure"):
            out.reconfigure(errors="backslashreplace")          # a character that this terminal cannot show is no reason to stop
    try:
        return run(a)
    except (VaultError, OSError) as exc:
        print(plain(f"{'' if isinstance(exc, VaultError) else 'could not do it: '}{exc}", always=True), file=sys.stderr)
        return 1 if isinstance(exc, Changed) else 2


if __name__ == "__main__":
    sys.exit(main())
