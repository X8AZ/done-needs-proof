"""Locked sessions. A session log is taken in small pieces while the session still runs. Likely secrets are removed from each
piece, the piece is locked with the session's own key, and fingerprints of the locked and the unlocked form are sealed.

    keys:   owner key and recovery key (one each) -> open each session's key -> opens that session's pieces, and no others
    vault/  owner.key  owner.pub  recovery.pub
            keys/ID.age            the session's secret key, locked to the owner AND to the recovery key
            sessions/ID/           records and proofs (fingerprints, sizes and times)
                 source.json       where the log is, and the file with your known secrets; both paths are wiped by `destroy`
                 notes.age         how far the log was locked and what was removed; locked with the session's own key
            store/ID/NNNNNN.age    the locked pieces (see storage.py)
            next/                  only while `recover` is changing the keys
Whoever has the whole folder has owner.key, and can read everything. Only store/ says nothing without a key.

A piece, once opened, is xz data: one line with the session, the number and a random salt, then the cleaned text. So
`age -d -i key.txt 000001.age | xz -d` reads it without this program.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import lzma
import os
import re
import secrets
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from vault import age
from vault.base import Busy, Changed, VaultError, alone, append_line, canonical, one_line, quoted, read_some, sha, still, sync_folder, write
from vault.chain import Chain, Findings, Record
from vault.redact import Cleaner, forms, places, spreads, summary
from vault.seals import Carried, SealedHistory, SealError, Sealer
from vault.storage import LocalFolder, Storage

NAMED = "a value you named"
PIECE = 256 * 1024                  # characters of log in a piece, at most, unless one line is longer
MOST = 512 << 20                    # an opened piece may not be larger: a stranger's file could be a trap
MOST_SHARED = 1 << 30               # nor all the opened pieces of a shared session together
LOST_KEY = """Two keys can open your sessions:
  1. the owner key    {owner}
  2. the recovery key {recovery}
Lose one and you can still read everything. This makes a new pair from the one that is left:
  python3 -m vault recover --with THE-KEY-THAT-IS-LEFT --new-recovery NEW-FILE
Lose BOTH and every locked session is gone for good. Nobody can reset it: not the makers of this tool, not of age, not an AI.
Anyone who HAS one of them, and your vault folder, can read everything.
So move the recovery key off this computer now (a USB stick in a drawer, or print it), and try it once:
  python3 -m vault drill --recovery WHERE-IT-IS"""


def salted(salt: str, data: bytes) -> str:
    """The same formula the sealed history of app/ uses for a session log."""
    return hmac.new(bytes.fromhex(salt), data, hashlib.sha256).hexdigest()


# -- one piece ------------------------------------------------------------------------------------------------------------

def pack(session: str, n: int, text: str) -> tuple[bytes, str]:
    """(what goes into the lock, the fingerprint of the text). The salt is there because a short text could be guessed."""
    salt, data = secrets.token_hex(32), text.encode("utf-8", "surrogateescape")
    head = canonical({"v": 1, "session": session, "n": n, "salt": salt})
    return lzma.compress(head + b"\n" + data, preset=6), salted(salt, data)


class TooMuch(VaultError):
    """More than an honest sender would send: nobody goes on with it."""


def unpack(packed: bytes, most: int = MOST) -> tuple[dict, bytes]:
    try:
        d = lzma.LZMADecompressor(memlimit=256 << 20)
        data = d.decompress(packed, max_length=min(most, MOST) + 1000)
        if not d.eof and len(data) >= most:
            raise TooMuch(f"this session opens to more than {MOST_SHARED if most < MOST else MOST:,} bytes, more than this tool reads from somebody else. It was not checked to its end")
        if not d.eof or d.unused_data:
            raise ValueError
        head, _, text = data.partition(b"\n")
        head = json.loads(head)
        if not isinstance(head, dict) or set(head) != {"v", "session", "n", "salt"} or len(bytes.fromhex(head["salt"])) != 32:
            raise ValueError
    except (lzma.LZMAError, ValueError, TypeError, RecursionError):
        raise VaultError("the lock opened, but what is inside is not a piece of a session") from None
    return head, text


def split(lines: list[str], most: int) -> list[list[str]]:
    pieces, size = [], most
    for line in lines:
        if size + len(line) > most and (size or not pieces):
            pieces.append([])
            size = 0
        pieces[-1].append(line)
        size += len(line)
    return pieces


@dataclass
class Added:
    pieces: int = 0
    raw: int = 0                    # bytes of log
    cleaned: int = 0
    locked: int = 0
    removed: list = field(default_factory=list)
    left: dict[int, list[int]] = field(default_factory=dict)        # number of a value -> log lines where it was left on purpose
    warnings: list[str] = field(default_factory=list)

    def text(self) -> str:
        if not self.pieces:
            return "\n".join(["Nothing new in the log.", *self.warnings])
        return "\n".join([f"Locked {self.pieces} piece{'s' * (self.pieces != 1)}: {self.raw:,} bytes of log, {self.locked:,} bytes locked.",
                          summary(self.removed, self.left), *self.warnings])


def known_values(path: str | Path) -> tuple[tuple[str, ...], list[str]]:
    """(the secrets the owner names, what could not be used). One on each line, or NAME=value as in a .env file, with or without
    `export`. They are read each time and never written into the vault."""
    try:
        rows = [line.strip() for line in Path(path).read_text().splitlines()]
    except (OSError, UnicodeDecodeError) as exc:
        raise VaultError(f"the file with your known secrets cannot be read ({exc}). Nothing was locked, because they might get in. Name the file "
                         "again with --known FILE, or go on without it with --known none") from None
    out, problems = [], []
    for n, row in enumerate(rows, 1):
        if not row or row[0] == "#":
            continue
        m = re.fullmatch(r"(?:export\s+)?([A-Za-z_]\w*)\s*=\s*(.*)", row)
        if not m or not m[2].strip("="):                    # not NAME=value, or the end of some base64
            found = [row]
        else:
            found = [m[2], m[2].split(" #")[0].strip()]
            found = [v[1:-1] if len(v) > 1 and v[0] == v[-1] and v[0] in "\"'" else v for v in found]
            if m[1] != m[1].upper():
                found.append(row)                           # it could be a password with = in it
        good = [v for v in found if len(v) >= 4]
        out += good
        if not good:
            problems.append(f"NOT USED: line {n} of {quoted(str(path), 300)} is shorter than 4 characters; it would match half the log")
    return tuple(dict.fromkeys(out)), problems


def named_secrets(folder: Path) -> tuple[tuple[str, ...], list[str]]:
    """(every value that the owner named for any session of this vault, what could not be read). What is written into a claim, a verdict or a
    lesson is read by more people than the log is, so all of them go, whichever session they were named for."""
    values, gone, files = [], [], set()
    for f in sorted(Path(folder).glob("sessions/*/source.json")):
        try:
            files.add(str(json.loads(f.read_bytes()).get("known") or ""))
        except (OSError, ValueError, AttributeError):
            gone.append(f"{f} is damaged, so secrets that were named for that session were not looked for here.")
    for known in sorted(files - {""}):
        try:
            for value in known_values(known)[0]:            # also as it reads once a text was put on one line, which is done with all of them
                values += [value, line] if len(line := one_line(value, 10**6)) >= 4 else [value]
        except VaultError:
            gone.append(f"The file with your known secrets ({one_line(known, 300)}) is gone, so they were not looked for here.")
    return tuple(dict.fromkeys(values)), gone


class Vault:
    def __init__(self, folder: str | Path, sealer: Sealer | None = None, storage: Storage | None = None):
        self.folder = Path(folder).expanduser().absolute()
        self.sealer = sealer or SealedHistory(self.folder / "history")
        self.storage = storage or LocalFolder(self.folder / "store")
        self.cleaners: dict[str, tuple[int, str, Cleaner]] = {}     # so that a running watch does not read the log from the start each time
        self.secrets: dict[str, str] = {}

    # -- keys --

    def init(self, recovery: str | Path) -> str:
        recovery = Path(recovery).expanduser().absolute()
        if (self.folder / "owner.pub").exists():
            raise VaultError(f"there is a vault in {self.folder} already")
        self.away(recovery)
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.chmod(self.folder, 0o700)
        save_key(recovery, spare := age.new_key(), "RECOVERY key of a done-needs-proof vault. Keep it off the computer that has the vault.")
        save_key(self.folder / "owner.key", owner := age.new_key(), "Owner key of a done-needs-proof vault.")
        write(self.folder / "recovery.pub", spare.public.encode() + b"\n")
        write(self.folder / "owner.pub", owner.public.encode() + b"\n")
        return LOST_KEY.format(owner=self.folder / "owner.key", recovery=recovery)

    def away(self, recovery: Path) -> None:
        if recovery.exists():
            raise VaultError(f"{recovery} exists already; it is not overwritten. Give another name. (If an earlier `recover` was cut off, `drill` says "
                             "whether this file is the recovery key; if not, it opens nothing and can go.)")
        if recovery.resolve().is_relative_to(self.folder.resolve()):
            raise VaultError("the recovery key must not be kept inside the vault: whatever destroys one would destroy both")
        if not recovery.parent.is_dir():
            raise VaultError(f"{recovery.parent} is not a folder")

    def lock(self, reading: bool = False) -> Busy:
        """The one lock of this vault. Every step that reads something, decides, and writes holds it from the first read to the last write, in sessions,
        claims, memory and keys alike."""
        return Busy(self.folder / "lock", reading)

    def finish(self) -> None:
        if (self.folder / "next").is_dir():
            with self.lock():
                self.finish_now()

    def finish_now(self) -> bool:
        """With the lock held: put away what an interrupted command left behind. Whatever is in next/ is complete, so a `recover`
        that got that far is carried through; next.part is not, so the old keys still count and it is thrown away."""
        for f in [*(self.folder / "keys").glob(".*.age.*.part"), *self.folder.glob(".owner.key.*.part")]:
            f.unlink()
        new, part = self.folder / "next", self.folder / "next.part"
        if part.exists():
            shutil.rmtree(part)
        if not new.is_dir():
            return False
        for f in sorted((new / "keys").glob("*.age")):
            os.replace(f, self.folder / "keys" / f.name)
        for name in ("recovery.pub", "owner.pub", "owner.key"):
            if (new / name).exists():
                os.replace(new / name, self.folder / name)
        sync_folder(self.folder)
        shutil.rmtree(new)
        return True

    def publics(self) -> list[str]:
        self.finish()
        try:
            return [(self.folder / f"{who}.pub").read_text().strip() for who in ("owner", "recovery")]
        except OSError:
            raise VaultError(f"there is no vault in {self.folder}. Make one with: python3 -m vault init --recovery WHERE") from None

    def key_file(self, session: str) -> Path:
        return self.folder / "keys" / f"{self.known(session)}.age"

    def open_key(self, session: str, identity: str | Path | None = None) -> str:
        """The session's own secret key, opened with the owner's key or another one that may."""
        self.finish()
        f = self.key_file(session)
        if not f.exists():
            raise VaultError(f"the key of session {session} is gone, so nobody can read this session any more")
        identity = Path(identity) if identity else self.folder / "owner.key"
        if not identity.exists():
            raise VaultError(f"{identity} is not there. With the recovery key you can get everything back: "
                             "python3 -m vault recover --with RECOVERY-KEY-FILE --new-recovery NEW-FILE")
        return age.unlock(f.read_bytes(), age.read_secret(identity)).decode()

    def secret(self, session: str) -> str:
        if session not in self.secrets or not self.key_file(session).exists():
            self.secrets[session] = self.open_key(session)
        return self.secrets[session]

    @still
    def drill(self, recovery: str | Path) -> str:
        """Prove today that the recovery key works: open every session's key with it, and one piece of each."""
        n, (owner, spare), this = 0, self.publics(), age.public_of(age.read_secret(recovery))
        if this == owner:
            raise VaultError(f"{recovery} is the OWNER key, not the recovery key. If the vault is lost, this copy is lost with it or read with it. Find the "
                             "recovery key, or make a new one with: python3 -m vault recover --with OWNER-KEY --new-recovery NEW-FILE")
        if this != spare:
            raise VaultError(f"{recovery} is not the recovery key of this vault")
        for f in sorted((self.folder / "keys").glob("*.age")):
            secret = self.open_key(f.stem, recovery)
            if self.pieces(f.stem):
                self.open_piece(f.stem, 1, secret)
            n += 1
        return f"The recovery key works: it opened all {n} session keys." if n else "This is the right recovery key. There are no sessions yet."

    def recover(self, left: str | Path, new_recovery: str | Path) -> str:
        """From the one key that is left, a new owner key and a new recovery key. Works with either old key."""
        new_recovery, part = Path(new_recovery).expanduser().absolute(), self.folder / "next.part"
        with self.lock():
            named = self.folder / "next/recovery key is in"
            named = named.read_text() if named.exists() else "the file you named then"
            if self.finish_now():
                return (f"An earlier `recover` had been cut off near its end. It is finished now, and no second one was started. The new recovery key is in: {named}\n"
                        "The two keys from before it no longer open this vault. Try the new one: python3 -m vault drill --recovery WHERE-IT-IS")
            self.away(new_recovery)
            old = age.read_secret(left)
            opened = {f.name: age.unlock(f.read_bytes(), old) for f in sorted((self.folder / "keys").glob("*.age"))}    # all, before anything changes
            if not opened and age.public_of(old) not in self.publics():
                raise VaultError(f"{left} is not a key of this vault")
            try:
                owner, spare = age.new_key(), age.new_key()
                for name, secret in opened.items():
                    write(part / "keys" / name, age.lock(secret, owner.public, spare.public))
                write(part / "recovery.pub", spare.public.encode() + b"\n")
                write(part / "owner.pub", owner.public.encode() + b"\n")
                write(part / "recovery key is in", str(new_recovery).encode())
                save_key(part / "owner.key", owner, "Owner key of a done-needs-proof vault.")
                save_key(new_recovery, spare, "RECOVERY key of a done-needs-proof vault. Keep it off the computer that has the vault.")
                for folder in (part / "keys", part, new_recovery.parent):
                    sync_folder(folder)
            except BaseException:
                shutil.rmtree(part, ignore_errors=True)
                raise
            os.rename(part, self.folder / "next")       # until here the old pair counts, from here the new one: never half of each
            sync_folder(self.folder)
            self.finish_now()
        return (f"{len(opened)} session keys are now locked to a new owner key and a new recovery key.\n"
                "The two old keys no longer open this vault. They still open any OLDER COPY of its keys folder: if an old key was stolen and not just "
                "lost, count the sessions in such copies as read.\n" + LOST_KEY.format(owner=self.folder / "owner.key", recovery=new_recovery))

    # -- sessions --

    def known(self, session: str) -> str:
        if not session.isalnum() or not (self.folder / "sessions" / session).is_dir():
            raise VaultError(f"there is no session {session!r} in this vault")
        return session

    def chain(self, session: str) -> Chain:
        return Chain(self.folder / "sessions" / session, session, self.sealer, at=self.folder / "lock")

    def sessions(self) -> list[str]:
        folder = self.folder / "sessions"
        found = [p for p in folder.iterdir() if (p / "source.json").exists()] if folder.is_dir() else []
        return [p.name for p in sorted(found, key=lambda p: ((p / "source.json").stat().st_mtime_ns, p.name))]

    def ballots(self) -> list[Chain]:
        """One chain for each ballot, see votes.py. They have the lock of the whole vault too, because their rows stand in the one history that left_over() goes through.
        A folder without one whole record and without a proof is what a full disk or a power cut left of a ballot that never was: the next one takes its number. If somebody emptied it, its rows
        in the history are missed."""
        chains = [Chain(f, f"ballot-{int(f.name)}", self.sealer, at=self.folder / "lock") for f in sorted((self.folder / "votes").glob("[0-9]" * 6))]
        return [c for c in chains if (c.folder / "proofs").exists() or c.raws()]

    @still
    def left_over(self) -> Findings:
        """Is anything missed as a whole? A session that is taken out of the vault takes its records with it, but its rows stay in the sealed
        history. This says how many rows belong to nothing that is here. It cannot say what they were."""
        found, ask = Findings(), getattr(self.sealer, "strangers", None)

        def here() -> set[str]:
            chains = [*map(self.chain, self.sessions()), Chain(self.folder / "memory", "memory", self.sealer), *self.ballots()]
            return {sha(b"done").hex(), *(sha(raw).hex() for c in chains for raw in c.raws()[:1])}
        try:
            rows = ask(here) if ask else []
        except SealError as exc:
            found.changed.append((0, str(exc)))
            return found
        if rows:
            found.changed.append((0, f"{len(rows)} sealed record{'s belong' if len(rows) > 1 else ' belongs'} to nothing that is here (sealed {rows[0]['ts']} to "
                                  f"{rows[-1]['ts']}). A session or the memory was taken out as a whole, or something was sealed under a false name"))
        return found

    @alone
    def seal_waiting(self) -> list[str]:
        """Hand over every record that has no seal yet. Returns what went wrong."""
        lock = self.folder / "lock"
        chains = [*map(self.chain, self.sessions()), Chain(self.folder / "done", "done", self.sealer, only=True, at=lock),
                  Chain(self.folder / "memory", "memory", self.sealer, at=lock), *self.ballots()]
        return [f"{one_line(c.name, 40)}: {problem}" for c in chains for problem in c.seal()]

    def is_open(self, session: str) -> bool:
        return not any(r.kind in ("closed", "key destroyed") for r in self.chain(session).records())

    def start(self, log: str | Path, form: str = "") -> str:
        log = Path(log).expanduser().absolute()
        if not log.is_file():
            raise VaultError(f"{log} is not a file")
        with self.lock():
            self.finish_now()
            for s in self.sessions():
                if self.source(s)["log"] == str(log) and self.is_open(s):
                    raise VaultError(f"this log is being locked already, as session {s}")
            publics, session = self.publics(), secrets.token_hex(8)
            key = age.new_key()
            write(self.folder / "keys" / f"{session}.age", age.lock(key.secret.encode(), *publics))
            write(self.folder / "sessions" / session / "key.pub", key.public.encode() + b"\n")
            self.set_source(session, {"log": str(log), "form": form or ("jsonl" if log.suffix == ".jsonl" else "text"), "known": ""})
        return session

    def set_source(self, session: str, source: dict) -> None:
        f = self.folder / "sessions" / session / "source.json"
        at = f.stat().st_mtime_ns if f.exists() else 0
        write(f, canonical(source))
        if at:
            os.utime(f, ns=(at, at))                # its age is the order of the sessions

    def source(self, session: str) -> dict:
        return json.loads((self.folder / "sessions" / self.known(session) / "source.json").read_bytes())

    @still
    def notes(self, session: str) -> dict:
        """What only the owner should see: how far into the log each piece reached, what was removed, and what was recognised too late.
        A fingerprint of the readable log is in it, which would let others test guesses, so it is locked with the session's key."""
        f, secret = self.folder / "sessions" / self.known(session) / "notes.age", self.secret(session)
        notes = json.loads(age.unlock(f.read_bytes(), secret)) if f.exists() else {"known": "", "late": [], "pieces": {}}
        marks = {str(r.body["n"]): r.body["locked"] for r in self.pieces(session)}
        notes["pieces"] = {int(n): p for n, p in notes["pieces"].items() if marks.get(n) == p["locked"]}   # not one cut short before its record
        return notes

    def set_notes(self, session: str, notes: dict, public: str) -> None:
        write(self.folder / "sessions" / session / "notes.age", age.lock(canonical(notes), public))

    @still
    def doubts(self, session: str) -> list[str]:
        """Secrets that this tool knows, or has reason to think, are inside the locked pieces."""
        notes = self.notes(session)
        if len(notes["pieces"]) < len(self.pieces(session)):
            return ["This machine's notes about the session are missing or damaged, so it cannot say what was removed or missed."]
        out = [f"WARNING: value #{x['number']} ({x['kind']}) was recognised or named too late: it stands readable in piece {', '.join(map(str, x['pieces']))}. "
               "If this session may be shared, destroy it (python3 -m vault destroy) and lock the log again from the start." for x in notes["late"]]
        out = [one_line(x, 1000) for x in out]
        left: dict[str, list[int]] = {}
        for p in notes["pieces"].values():
            for number, lines in p["left"].items():
                left.setdefault(number, []).extend(lines)
        return out + [f"WARNING: value #{n}, a plain word, a number or an id, was removed next to its name and LEFT on log line {places(w)}." for n, w in left.items()]

    @still
    def look_again(self, session: str) -> tuple[Cleaner, list, list[str]]:
        """Read the locked session as a whole and search it once more. This shows what is really in it, which a scan of the log does not:
        the pieces were cleaned one after the other. (the cleaner, what it found, remarks)"""
        source, remarks, values = self.source(session), [], ()
        try:
            values = known_values(source["known"])[0] if source["known"] else ()
        except VaultError:
            remarks.append(f"The file with your known secrets ({quoted(source['known'], 300)}) is gone, so they were not looked for.")
        secret, cleaner = self.open_key(session), Cleaner(source["form"], values)
        lines = [x for r in self.pieces(session) for x in lines_of(self.open_piece(session, r.body["n"], secret))]
        return cleaner, cleaner.feed(lines)[1], remarks

    def pieces(self, session: str) -> list[Record]:
        return [r for r in self.chain(session).records() if r.kind == "piece"]

    @alone
    def add(self, session: str, last: bool = False, known: str | Path = "", piece: int = PIECE) -> Added:
        """Lock what is new in the log. Only whole lines are taken, unless this is the last time. `known`: a file with secrets that must go.
        It is remembered for the session, so that every later call uses it too; "none" ends that."""
        if not self.is_open(self.known(session)):
            raise VaultError(f"session {session} is closed")
        source = self.source(session)
        if known:
            source["known"] = "" if str(known) == "none" else str(Path(known).expanduser().absolute())
        values, problems = known_values(source["known"]) if source["known"] else ((), [])
        if source != self.source(session):
            self.set_source(session, source)
        out = self.add_now(session, source, last, values, piece)
        out.warnings += problems
        return out

    def add_now(self, session: str, source: dict, last: bool, known: tuple[str, ...], piece: int) -> Added:
        if not self.is_open(session):                       # looked at once more where it is written: no piece may ever stand after the end
            raise VaultError(f"session {session} is closed")
        chain, notes, out = self.chain(session), self.notes(session), Added()
        n, at, folder = len(self.pieces(session)), notes["pieces"], self.folder / "sessions" / session
        if n and n not in at:
            raise VaultError("this machine's notes about the session are missing, so it is not known how far the log was locked. Start a new session")
        done, before = (at[n]["to"], at[n]["raw"]) if n else (0, sha(b"").hex())
        try:
            data = Path(source["log"]).read_bytes()
        except OSError as exc:
            raise VaultError(f"the log cannot be read: {exc}") from None
        if len(data) < done or sha(data[:done]).hex() != before:
            raise VaultError("the log was changed in a part that is locked already. The locked pieces stay as they were. Start a new session for this file")
        end = len(data) if last else data.rfind(b"\n") + 1
        public, named = (folder / "key.pub").read_text().strip(), sha(canonical(sorted(known))).hex() if known else ""
        if end <= done and named == notes["known"]:
            chain.seal()
            return out
        was, by, cleaner = self.cleaners.pop(session, (-1, "", None))
        if (was, by) != (done, named):      # read the locked part again, piece by piece as it was, to know the secrets that were found in it
            cleaner, start = Cleaner(source["form"], known), 0
            for k in range(1, n + 1):
                cleaner.feed(lines_of(data[start:at[k]["to"]]))
                start = at[k]["to"]
        if named != notes["known"]:         # secrets named only now may stand in what is locked already
            notes["known"], notes["late"] = named, [x for x in notes["late"] if x["kind"] != NAMED]
            self.note_late(session, notes, cleaner, known, NAMED, n, out)
            self.set_notes(session, notes, public)
        prefix = hashlib.sha256(data[:done])
        for lines in split(lines_of(data[done:end]), piece) if end > done else ():
            already = set(cleaner.numbers) | set(known)
            cleaned, removed = cleaner.feed(lines)
            raw, text = encode("".join(lines)), "".join(cleaned)
            kinds = {r.number: r.kind for r in reversed(removed)}
            fresh = [v for v in cleaner.numbers if v not in already and len(v) >= 4 and any(encode_any(f) in data[:done] for f in forms(v))]
            for v in fresh:
                self.note_late(session, notes, cleaner, (v,), kinds.get(cleaner.numbers[v], "a likely secret"), n, out)
            n, done = n + 1, done + len(raw)
            prefix.update(raw)
            packed, unlocked = pack(session, n, text)
            locked = age.lock(packed, public)
            mark = sha(locked).hex()
            address = self.storage.put(name := f"{session}/{n:06}.age", locked)
            if address != name:
                append_line(folder / "addresses.jsonl", canonical({"n": n, "locked": mark, "address": address}))
            at[n] = {"locked": mark, "to": done, "raw": prefix.hexdigest(), "removed": [r.as_dict() for r in removed], "left": cleaner.left}
            self.set_notes(session, notes, public)
            chain.append("piece", {"n": n, "locked": mark, "unlocked": unlocked, "size": len(locked)})
            out.pieces, out.raw, out.locked = out.pieces + 1, out.raw + len(raw), out.locked + len(locked)
            out.cleaned += len(text)
            out.removed += removed
            for number, where in cleaner.left.items():
                out.left.setdefault(number, []).extend(where)
        self.cleaners[session] = done, named, cleaner
        out.warnings += [f"NOT YET SEALED: {p}" for p in chain.seal()]
        return out

    def note_late(self, session: str, notes: dict, cleaner: Cleaner, values, kind: str, upto: int, out: Added) -> None:
        """Look for these values in the pieces themselves, opened, and write down and report where they stand."""
        where: dict[str, list[int]] = {}
        for n in range(1, upto + 1) if values else ():
            text = self.open_piece(session, n, self.secret(session)).decode("utf-8", "surrogateescape")
            for v in values:
                any_form = "|".join(re.escape(f) for f in forms(v))
                if re.search(any_form if kind == NAMED or spreads(v) else rf"(?<!\w)(?:{any_form})(?!\w)", text):
                    where.setdefault(v, []).append(n)
        for v, pieces in where.items():
            notes["late"].append({"number": cleaner.learn(v, kind), "kind": kind, "pieces": pieces})
            out.warnings.append(f"WARNING: value #{notes['late'][-1]['number']} ({kind}) also stands in piece {', '.join(map(str, pieces))}, which was locked before it was "
                                "known to be a secret. That piece has it inside, readable. If this session may be shared, destroy it "
                                "(python3 -m vault destroy) and lock the log again from the start.")

    @alone
    def close(self, session: str, known: str | Path = "") -> Added:
        """The last piece and the record that says it was the last are one step: a `watch` that is still running finds the session closed."""
        out, chain = self.add(session, True, known), self.chain(session)
        chain.append("closed", {"pieces": len(self.pieces(session))})
        out.warnings += [f"NOT YET SEALED: {p}" for p in chain.unsealed]
        return out

    def head(self, session: str) -> Record | None:
        records = self.chain(self.known(session)).records()
        return records[-1] if records else None

    @still
    def removed(self, session: str) -> list[dict]:
        pieces = self.notes(session)["pieces"]
        if len(pieces) < len(self.pieces(session)):
            raise VaultError("this machine's notes about the session are missing or damaged, so it is not known what was removed")
        return [{**r, "kind": one_line(r["kind"], 100)} for _, p in sorted(pieces.items()) for r in p["removed"]]

    def open_piece(self, session: str, n: int, secret: str) -> bytes:
        return unpack(age.unlock(self.storage.get(self.address(session, n)), secret))[1]

    def address(self, session: str, n: int) -> str:
        f = self.folder / "sessions" / self.known(session) / "addresses.jsonl"
        marks = {r.body["n"]: r.body["locked"] for r in self.pieces(session)} if f.exists() else {}
        rows = [json.loads(raw) for raw in f.read_bytes().split(b"\n")[:-1]] if f.exists() else []
        return next((r["address"] for r in reversed(rows) if r["n"] == n and marks.get(n) == r["locked"]), f"{session}/{n:06}.age")

    @still
    def read(self, session: str, identity: str | Path | None = None) -> bytes:
        """The whole cleaned session. Only after it was found unchanged."""
        found = self.verify(session, identity)
        if found.changed:
            raise Changed(found.text())
        secret = self.open_key(session, identity)
        return b"".join(self.open_piece(session, r.body["n"], secret) for r in self.pieces(session))

    @still
    def verify(self, session: str, identity: str | Path | None = None, locked_only: bool = False, seen=None, text: bytes | None = None) -> Findings:
        secret, why = "", ""
        if not locked_only:
            try:
                secret = self.open_key(self.known(session), identity)
            except VaultError as exc:
                why = str(exc)
        found = check(self.chain(self.known(session)), lambda n: self.storage.get(self.address(session, n)), secret, seen, text)
        if secret:
            try:
                found.notes += self.doubts(session)
            except VaultError:                          # opened with another key than the owner's, or the notes are damaged
                found.notes.append("this machine's own notes about what was removed could not be read")
        if why:
            found.open.append(f"only the locked form was checked: {why}")
        return found

    # -- giving one away, taking one away --

    @still
    def share(self, session: str, out: str | Path, to: str = "") -> str:
        """A folder with one session, its proofs and its own key. `to`: the reader's public key, so that the folder may be sent openly.
        First the locked pieces are searched for secrets once more, and what is known or likely to be inside is said."""
        out, chain, secret = Path(out).expanduser(), self.chain(self.known(session)), self.open_key(session)
        if out.exists():
            raise VaultError(f"{out} exists already")
        if to and not age.is_public(to):
            raise VaultError("the reader's key must be an age post-quantum public key: age1pq1... (they make one with age-keygen -pq)")
        cleaner, found, remarks = self.look_again(session)
        warnings = [*self.doubts(session), *remarks]
        if found:
            warnings.append(f"WARNING: a new search of the locked session found {len({r.number for r in found})} more likely secrets in it, on log line "
                            f"{places(r.line for r in found)}. Look at them: python3 -m vault scan {session} --reveal")
        out.mkdir(parents=True, mode=0o700)
        write(out / "records.jsonl", b"".join(r + b"\n" for r in chain.raws()))
        for r in chain.records():
            if proof := chain.proof(r.n):               # with the way to the outside stamp, if there is one: the reader does not have our history
                write(out / "proofs" / f"{r.n:06}", self.sealer.newer(r.fingerprint, proof) or proof)
        for r in self.pieces(session):
            write(out / "pieces" / f"{r.body['n']:06}.age", self.storage.get(self.address(session, r.body["n"])))
        if isinstance(self.sealer, SealedHistory):
            write(out / "history.jsonl", b"".join(raw + b"\n" for raw in self.sealer.rows_of(chain.history())))
        write(out / ("key.age" if to else "key.txt"), age.lock(secret.encode() + b"\n", to) if to else secret.encode() + b"\n")
        write(out / "README.txt", SHARED.format(session=session, key="key.age, locked to your own key" if to else "key.txt",
                                               first="age -d -i YOUR-KEY key.age > key.txt\n  " if to else "", name="IDENTITY" if to else "key.txt").encode())
        if not to:
            warnings.append("key.txt in it is NOT locked: whoever gets this folder can read the session. With --to PUBLIC-KEY only one reader can.")
        if any(w.startswith("WARNING") for w in warnings):
            warnings.append("Do NOT hand it over before you have looked at the warnings above.")
        return "\n".join([f"{out} now holds this one session and nothing that opens another one.", *warnings, "A shared session cannot be taken back."])

    def destroy(self, session: str) -> str:
        """Make one session unreadable for good, by destroying the only key that opens it."""
        f, folder = self.key_file(session), self.folder / "sessions" / session
        with self.lock():
            self.finish_now()                           # also throws away copies of keys that an interrupted command left behind
            if any(r.kind == "key destroyed" for r in self.chain(session).records()):
                raise VaultError(f"the key of session {session} is gone already")
            source = self.source(session)
            log = source["log"]
            for gone in (f, folder / "notes.age"):
                gone.unlink(missing_ok=True)
                sync_folder(gone.parent)
            self.set_source(session, source | {"log": ""})
            (chain := self.chain(session)).append("key destroyed", {})
            self.secrets.pop(session, None), self.cleaners.pop(session, None)
        return (f"The key of session {session} is destroyed. This vault can no longer open it, and neither can the owner key or the recovery key.\n"
                "What this does NOT reach:\n"
                f"  - the unlocked log itself, if it is still there: {quoted(log, 500) if log else 'path wiped'}{' (it IS there)' if Path(log).exists() else ' (it is not there now)'}\n"
                "  - backups of the vault's keys folder; delete this session's key file from them too\n"
                "  - copies you shared, and whatever a disk keeps of deleted files\n"
                "What stays to be seen here: how many pieces there were, their sizes and the times. The path of the log was wiped."
                + (f" The path of the file with your known secrets was not: they are still taken out of every later claim and lesson ({quoted(source['known'], 300)})." if source["known"] else "")
                + "".join(f"\nNOT YET SEALED: {p}" for p in chain.unsealed))

    def log_line(self, session: str) -> str:
        """The line for a commit message that the app's sealed history understands: a salted fingerprint of the whole cleaned log so far."""
        salt = secrets.token_hex(32)
        return f"Session-Log: {salted(salt, self.read(session))}\nKeep this salt with the session, it is needed to show the log fits: {salt}"


SHARED = """One locked session (id {session}) from a done-needs-proof vault. Its key is {key}.

Check it and read it:
  python3 -m vault verify THIS-FOLDER --key {name}
  python3 -m vault read THIS-FOLDER --key {name}

Or read a piece with the standard tools alone (age 1.3 or newer, xz):
  {first}age -d -i key.txt pieces/000001.age | xz -d

If a proof has an outside stamp in it, name a block explorer to have it looked at: --explorer https://blockstream.info/api
A final stamp shows that the session existed by the date of a Bitcoin block and has not changed since. Without one, the proofs are only the
sender's own word: they show nothing against the sender. Neither shows that what the session says is true, or that it was complete
or honest when it was sealed. Likely secrets were removed before locking; some may have been missed.
history.jsonl holds the rows of the sender's sealed history that are about this session. Keep a copy: a later one must fit it.
"""


def save_key(path: Path, key: age.Key, what: str) -> None:
    write(path, f"# {what}\n# public key: {key.public}\n{key.secret}\n".encode())


def lines_of(data: bytes) -> list[str]:
    """Split only at \\n; bytes that are not UTF-8 survive the round trip."""
    text = data.decode("utf-8", "surrogateescape")
    parts = text.split("\n")
    return [p + "\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def encode(text: str) -> bytes:
    return text.encode("utf-8", "surrogateescape")


def encode_any(text: str) -> bytes:
    """For looking something up: also takes the odd halves of characters that JSON can hold."""
    try:
        return encode(text)
    except UnicodeEncodeError:
        return text.encode("utf-8", "surrogatepass")


# -- checking, for the owner and for a reader who was given one session --------------------------------------------------------------

def check(chain: Chain, get, secret: str = "", seen=None, text: bytes | None = None, most: int | None = None) -> Findings:
    """Is this the session that was sealed, and if not, which piece was changed? Without the key: only the locked form. `text`: a readable copy to lay
    beside it. `most`: how many bytes all pieces may open to. Only one opened piece is held at a time."""
    records, found = chain.check(seen)
    pieces = [r for r in records if r and r.kind == "piece"]
    marks = {r.body.get("locked"): r.body.get("n") for r in pieces}
    opened, total, at, same, differ = 0, 0, 0, True, []
    for want, r in enumerate(pieces, 1):
        n = r.body.get("n")
        if n != want or not isinstance(r.body.get("locked"), str) or not isinstance(r.body.get("unlocked"), str):
            found.changed.append((r.n, f"record {r.n} does not describe piece {want}"))
            continue
        try:
            locked = get(n)
        except (VaultError, OSError):
            found.changed.append((r.n, f"piece {n} is missing"))
            continue
        if (mark := sha(locked).hex()) != r.body["locked"]:
            other = marks.get(mark)
            found.changed.append((r.n, f"piece {n} was changed" + (f": in its place stands piece {other}" if other else "")))
            continue
        if secret:
            try:
                head, data = unpack(age.unlock(locked, secret), MOST if most is None else max(most - total, 0))
            except TooMuch:
                raise
            except (VaultError, age.AgeError) as exc:
                found.changed.append((r.n, f"piece {n} does not open with this key: {exc}"))
                continue
            if (head["session"], head["n"]) != (chain.name, n) or salted(head["salt"], data) != r.body["unlocked"]:
                found.changed.append((r.n, f"piece {n}: the unlocked text is not the one that was sealed"))
                continue
            opened, total = opened + 1, total + len(data)
            if text is not None and (where := text.find(data, at)) >= 0:
                same, at = same and where == at, where + len(data)
            elif text is not None:
                differ.append(n)
    if found.gone:
        found.changed.append((len(records) + 1, f"piece {len(pieces) + 1} or later ones may be among the records that are gone"))
    last = records[-1] if records else None
    closed = next((r for r in records if r and r.kind == "closed"), None)
    if not records:
        found.open.append("there are no records")
    if closed and closed.body.get("pieces") != len(pieces):
        found.changed.append((closed.n, f"the session was closed with {closed.body.get('pieces')} pieces, and there are {len(pieces)}"
                              + LATE_PIECE * any(r.n > closed.n for r in pieces)))
    if records and not closed:
        found.open.append(NEVER_CLOSED)
    if last and last.kind == "key destroyed":
        found.notes.append(DESTROYED)
    found.notes.append(f"{len(pieces)} pieces: " + ("the locked and the unlocked form were checked" if secret else "only the locked form was checked, because no key was used"))
    if text is not None and secret and opened == len(pieces):
        if differ:
            found.changed.append((differ[0] + 1, f"the readable copy differs from the sealed session in piece {', '.join(map(str, differ[:20]))}" + " and more" * (len(differ) > 20)))
        elif not same or at != len(text):
            found.changed.append((1, "the readable copy has text in it that is not in the sealed session"))
        else:
            found.notes.append("the readable copy is, byte for byte, the sealed session")
    return found


NEVER_CLOSED = "the session was never closed, so pieces after the last one here could have been left out"
LATE_PIECE = (". Pieces stand after the end. Versions of this tool before the second round of repairs could do that themselves, when `close` ran beside `watch`; "
              "nobody can tell that from a cheat any more")
DESTROYED = "the owner destroyed the key of this session"


def came_with(folder: str | Path) -> str:
    """The rows of the sender's history that lie in a shared folder, if they do."""
    f = Path(folder) / "history.jsonl"
    return str(f) if f.exists() else ""


class Shared:
    """A folder made by Vault.share, on the reader's machine."""

    def __init__(self, folder: str | Path, key: str | Path | None = None, sealer: Sealer | None = None):
        self.folder = Path(folder)
        records = self.folder / "records.jsonl"
        if not records.is_file():
            raise VaultError(f"{folder} is not a shared session")
        try:
            name = json.loads(read_some(records, 256 << 20).split(b"\n")[0])["chain"]
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9]{1,64}", name):
                raise ValueError
        except (ValueError, KeyError, TypeError, RecursionError):
            raise Changed("record 1 was changed: it is no longer readable") from None
        self.chain = Chain(self.folder, name, sealer or Carried(came_with(folder)))
        self.secret = ""
        if key:
            if Path(key).resolve().is_relative_to(self.folder.resolve()):
                read_some(key, 1 << 16)                 # it came with the folder, so it may be anything
            self.secret = age.read_secret(key)
            if (locked := self.folder / "key.age").exists():
                self.secret = age.unlock(read_some(locked, 1 << 20), self.secret).decode("ascii", "replace").removesuffix("\n")
                if not age.SECRET.fullmatch(self.secret):
                    raise VaultError("key.age in this folder holds something other than the one key of a session. It was not used")

    def get(self, n: int) -> bytes:
        if not (f := self.folder / "pieces" / f"{int(n):06}.age").is_file():
            raise VaultError(f"piece {n} is missing")
        return read_some(f, MOST)

    def verify(self, seen=None, text: bytes | None = None) -> Findings:
        return check(self.chain, self.get, self.secret, seen, text, MOST_SHARED)

    def read(self) -> bytes:
        found = self.verify()
        if found.changed:
            raise Changed(found.text())
        if not self.secret:
            raise VaultError("a key is needed to read this")
        return b"".join(unpack(age.unlock(self.get(r.body["n"]), self.secret))[1] for r in self.chain.records() if r.kind == "piece")


