"""Locked sessions. A session log is taken in small pieces while the session still runs. Likely secrets are removed from each
piece, the piece is locked with the session's own key, and fingerprints of the locked and the unlocked form are sealed.

    keys:   owner key and recovery key (one each) -> open each session's key -> opens that session's pieces, and no others
    vault/  owner.key  owner.pub  recovery.pub
            keys/ID.age            the session's secret key, locked to the owner AND to the recovery key
            sessions/ID/           records and proofs (nothing readable), source.json and removed.jsonl (this machine only)
            store/ID/NNNNNN.age    the locked pieces (see storage.py)

A piece, once opened, is xz data: one line with the session, the number and a random salt, then the cleaned text. So
`age -d -i key.txt 000001.age | xz -d` reads it without this program.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import lzma
import os
import secrets
import shutil
from dataclasses import dataclass, field
from pathlib import Path

from vault import age
from vault.base import Busy, VaultError, append_line, canonical, sha, write
from vault.chain import Chain, Findings, Record
from vault.redact import Cleaner, summary
from vault.seals import Journal, Sealer
from vault.storage import LocalFolder, Storage

PIECE = 256 * 1024                  # characters of log in a piece, at most, unless one line is longer
MOST = 512 << 20                    # an opened piece may not be larger: a stranger's file could be a trap
LOST_KEY = """Two keys can open your sessions:
  1. the owner key    {owner}
  2. the recovery key {recovery}
Lose one and you can still read everything: `python3 -m vault recover` makes a new pair from the one that is left.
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


def unpack(packed: bytes) -> tuple[dict, bytes]:
    try:
        d = lzma.LZMADecompressor(memlimit=256 << 20)
        data = d.decompress(packed, max_length=MOST)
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
    warnings: list[str] = field(default_factory=list)

    def text(self) -> str:
        if not self.pieces:
            return "\n".join(["Nothing new in the log.", *self.warnings])
        return "\n".join([f"Locked {self.pieces} piece{'s' * (self.pieces != 1)}: {self.raw:,} bytes of log, {self.locked:,} bytes locked.",
                          summary(self.removed), *self.warnings])


class Vault:
    def __init__(self, folder: str | Path, sealer: Sealer | None = None, storage: Storage | None = None):
        self.folder = Path(folder).expanduser().absolute()
        self.sealer = sealer or Journal(self.folder / "journal.jsonl")
        self.storage = storage or LocalFolder(self.folder / "store")
        self.cleaners: dict[str, tuple[int, Cleaner]] = {}          # so that a running watch does not read the log from the start each time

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
            raise VaultError(f"{recovery} exists already; it is not overwritten")
        if recovery.resolve().is_relative_to(self.folder.resolve()):
            raise VaultError("the recovery key must not be kept inside the vault: whatever destroys one would destroy both")
        if not recovery.parent.is_dir():
            raise VaultError(f"{recovery.parent} is not a folder")

    def publics(self) -> list[str]:
        try:
            return [(self.folder / f"{who}.pub").read_text().strip() for who in ("owner", "recovery")]
        except OSError:
            raise VaultError(f"there is no vault in {self.folder}. Make one with: python3 -m vault init --recovery WHERE") from None

    def key_file(self, session: str) -> Path:
        return self.folder / "keys" / f"{self.known(session)}.age"

    def open_key(self, session: str, identity: str | Path | None = None) -> str:
        """The session's own secret key, opened with the owner's key or another one that may."""
        f = self.key_file(session)
        if not f.exists():
            raise VaultError(f"the key of session {session} is gone, so nobody can read this session any more")
        identity = Path(identity) if identity else self.folder / "owner.key"
        if not identity.exists():
            raise VaultError(f"{identity} is not there. With the recovery key you can get everything back: python3 -m vault recover --recovery WHERE-IT-IS")
        return age.unlock(f.read_bytes(), age.read_secret(identity)).decode()

    def drill(self, recovery: str | Path) -> str:
        """Prove today that the recovery key works: open every session's key with it, and one piece of each."""
        n = 0
        for f in sorted((self.folder / "keys").glob("*.age")):
            secret = self.open_key(f.stem, recovery)
            if self.pieces(f.stem):
                self.open_piece(f.stem, 1, secret)
            n += 1
        if not n and age.public_of(age.read_secret(recovery)) != self.publics()[1]:
            raise VaultError("this is not the recovery key of this vault")
        return f"The recovery key works: it opened all {n} session keys." if n else "This is the right recovery key. There are no sessions yet."

    def recover(self, left: str | Path, new_recovery: str | Path) -> str:
        """From the one key that is left, a new owner key and a new recovery key. Works with either old key."""
        new_recovery = Path(new_recovery).expanduser().absolute()
        self.away(new_recovery)
        old = age.read_secret(left)
        with Busy(self.folder / "lock"):
            opened = {f: age.unlock(f.read_bytes(), old) for f in sorted((self.folder / "keys").glob("*.age"))}     # all, before anything changes
            owner, spare = age.new_key(), age.new_key()
            fresh = {f: age.lock(secret, owner.public, spare.public) for f, secret in opened.items()}
            save_key(new_recovery, spare, "RECOVERY key of a done-needs-proof vault. Keep it off the computer that has the vault.")
            # Until the last step the old pair of keys still opens whatever is not replaced yet, so a power cut loses nothing.
            save_key(self.folder / "owner.key.new", owner, "Owner key of a done-needs-proof vault.")
            for f, locked in fresh.items():
                write(f, locked)
            write(self.folder / "recovery.pub", spare.public.encode() + b"\n")
            write(self.folder / "owner.pub", owner.public.encode() + b"\n")
            os.replace(self.folder / "owner.key.new", self.folder / "owner.key")
        return (f"{len(fresh)} session keys are now locked to a new owner key and a new recovery key.\n"
                "The two old keys no longer open this vault. They still open any OLDER COPY of its keys folder: if an old key was stolen and not just "
                "lost, count the sessions in such copies as read.\n" + LOST_KEY.format(owner=self.folder / "owner.key", recovery=new_recovery))

    # -- sessions --

    def known(self, session: str) -> str:
        if not session.isalnum() or not (self.folder / "sessions" / session).is_dir():
            raise VaultError(f"there is no session {session!r} in this vault")
        return session

    def chain(self, session: str) -> Chain:
        return Chain(self.folder / "sessions" / session, session, self.sealer)

    def sessions(self) -> list[str]:
        folder = self.folder / "sessions"
        found = [p for p in folder.iterdir() if (p / "source.json").exists()] if folder.is_dir() else []
        return [p.name for p in sorted(found, key=lambda p: ((p / "source.json").stat().st_mtime_ns, p.name))]

    def is_open(self, session: str) -> bool:
        return not any(r.kind in ("closed", "key destroyed") for r in self.chain(session).records())

    def start(self, log: str | Path, form: str = "") -> str:
        log = Path(log).expanduser().absolute()
        if not log.is_file():
            raise VaultError(f"{log} is not a file")
        for s in self.sessions():
            if self.source(s)["log"] == str(log) and self.is_open(s):
                raise VaultError(f"this log is being locked already, as session {s}")
        publics, session = self.publics(), secrets.token_hex(8)
        key = age.new_key()
        write(self.folder / "keys" / f"{session}.age", age.lock(key.secret.encode(), *publics))
        write(self.folder / "sessions" / session / "key.pub", key.public.encode() + b"\n")
        write(self.folder / "sessions" / session / "source.json", canonical({"log": str(log), "form": form or ("jsonl" if log.suffix == ".jsonl" else "text")}))
        return session

    def source(self, session: str) -> dict:
        return json.loads((self.folder / "sessions" / self.known(session) / "source.json").read_bytes())

    def places(self, session: str) -> dict[int, dict]:
        """What this machine remembers of each piece and does not hand out: how far into the log it reached, and what was removed."""
        f, out = self.folder / "sessions" / self.known(session) / "removed.jsonl", {}
        marks = {r.body["n"]: r.body["locked"] for r in self.pieces(session)}
        for raw in f.read_bytes().split(b"\n")[:-1] if f.exists() else []:
            p = json.loads(raw)
            if marks.get(p["n"]) == p["locked"]:            # not one that was cut short before its record was written
                out[p["n"]] = p
        return out

    def pieces(self, session: str) -> list[Record]:
        return [r for r in self.chain(session).records() if r.kind == "piece"]

    def add(self, session: str, last: bool = False, known: tuple[str, ...] = (), piece: int = PIECE) -> Added:
        """Lock what is new in the log. Only whole lines are taken, unless this is the last time."""
        with Busy(self.folder / "sessions" / self.known(session) / "lock"):
            return self.add_now(session, last, known, piece)

    def add_now(self, session: str, last: bool, known: tuple[str, ...], piece: int) -> Added:
        source, chain, places, out = self.source(session), self.chain(session), self.places(session), Added()
        if not self.is_open(session):
            raise VaultError(f"session {session} is closed")
        n = len(self.pieces(session))
        if n and n not in places:
            raise VaultError("this machine's notes about the session are missing, so it is not known how far the log was locked. Start a new session")
        done, before = (places[n]["to"], places[n]["raw"]) if n else (0, sha(b"").hex())
        try:
            data = Path(source["log"]).read_bytes()
        except OSError as exc:
            raise VaultError(f"the log cannot be read: {exc}") from None
        if len(data) < done or sha(data[:done]).hex() != before:
            raise VaultError("the log was changed in a part that is locked already. The locked pieces stay as they were. Start a new session for this file")
        end = len(data) if last else data.rfind(b"\n") + 1
        if end <= done:
            chain.seal()
            return out
        at, cleaner = self.cleaners.pop(session, (-1, None))
        if at != done:          # read the locked part again, not to lock it but to know the secrets that were found in it
            cleaner = Cleaner(source["form"], known)
            for part in split(lines_of(data[:done]), piece):
                cleaner.feed(part)
        prefix = hashlib.sha256(data[:done])
        public = (self.folder / "sessions" / session / "key.pub").read_text().strip()
        for lines in split(lines_of(data[done:end]), piece):
            already = set(cleaner.numbers)
            cleaned, removed = cleaner.feed(lines)
            raw, text = encode("".join(lines)), "".join(cleaned)
            late = [v for v in cleaner.numbers if v not in already and len(v) >= 6 and v.encode("utf-8", "replace") in data[:done]]
            n, done = n + 1, done + len(raw)
            prefix.update(raw)
            packed, unlocked = pack(session, n, text)
            locked = age.lock(packed, public)
            address = self.storage.put(f"{session}/{n:06}.age", locked)
            mark = sha(locked).hex()
            note = {"n": n, "locked": mark, "to": done, "raw": prefix.hexdigest(), "address": address, "removed": [r.as_dict() for r in removed]}
            append_line(self.folder / "sessions" / session / "removed.jsonl", canonical(note))
            chain.append("piece", {"n": n, "locked": mark, "unlocked": unlocked, "size": len(locked)})
            if late:
                out.warnings.append(f"WARNING: {len(late)} secret value{'s' * (len(late) != 1)} found in piece {n} also stood in an earlier piece, where nothing "
                                    f"marked them as secret. That piece is locked with them inside. If this session may be shared, destroy it "
                                    "(python3 -m vault destroy) and lock the log again from the start.")
            out.pieces, out.raw, out.locked = out.pieces + 1, out.raw + len(raw), out.locked + len(locked)
            out.cleaned += len(text)
            out.removed += removed
        self.cleaners[session] = done, cleaner
        out.warnings += [f"NOT YET SEALED: {p}" for p in chain.seal()]
        return out

    def close(self, session: str, known: tuple[str, ...] = ()) -> Added:
        out = self.add(session, True, known)
        self.chain(session).append("closed", {"pieces": len(self.pieces(session))})
        return out

    def head(self, session: str) -> Record | None:
        records = self.chain(self.known(session)).records()
        return records[-1] if records else None

    def removed(self, session: str) -> list[dict]:
        return [r for p in self.places(session).values() for r in p["removed"]]

    def open_piece(self, session: str, n: int, secret: str) -> bytes:
        return unpack(age.unlock(self.storage.get(self.address(session, n)), secret))[1]

    def address(self, session: str, n: int) -> str:
        return self.places(session).get(n, {}).get("address") or f"{session}/{n:06}.age"

    def read(self, session: str, identity: str | Path | None = None) -> bytes:
        """The whole cleaned session. Only after it was found unchanged."""
        found = self.verify(session, identity)
        if found.changed:
            raise VaultError(found.text())
        secret = self.open_key(session, identity)
        return b"".join(self.open_piece(session, r.body["n"], secret) for r in self.pieces(session))

    def verify(self, session: str, identity: str | Path | None = None, locked_only: bool = False, seen=None, text: bytes | None = None) -> Findings:
        secret, why = "", ""
        if not locked_only:
            try:
                secret = self.open_key(self.known(session), identity)
            except VaultError as exc:
                why = str(exc)
        found = check(self.chain(self.known(session)), lambda n: self.storage.get(self.address(session, n)), secret, seen, text)
        return found if not why else Findings(found.changed, [*found.open, f"only the locked form was checked: {why}"], found.notes)

    # -- giving one away, taking one away --

    def share(self, session: str, out: str | Path, to: str = "") -> str:
        """A folder with one session, its proofs and its own key. `to`: the reader's public key, so that the folder may be sent openly."""
        out, chain, secret = Path(out).expanduser(), self.chain(self.known(session)), self.open_key(session)
        if out.exists():
            raise VaultError(f"{out} exists already")
        if to and not age.is_public(to):
            raise VaultError("the reader's key must be an age post-quantum public key: age1pq1... (they make one with age-keygen -pq)")
        out.mkdir(parents=True, mode=0o700)
        write(out / "records.jsonl", b"".join(r + b"\n" for r in chain.raws()))
        for r in chain.records():
            if chain.proof(r.n):
                write(out / "proofs" / f"{r.n:06}", chain.proof(r.n))
        for r in self.pieces(session):
            write(out / "pieces" / f"{r.body['n']:06}.age", self.storage.get(self.address(session, r.body["n"])))
        if isinstance(self.sealer, Journal):
            shutil.copy(self.sealer.path, out / "journal.jsonl")
        write(out / ("key.age" if to else "key.txt"), age.lock(secret.encode() + b"\n", to) if to else secret.encode() + b"\n")
        write(out / "README.txt", SHARED.format(session=session, key="key.age, locked to your own key" if to else "key.txt",
                                               first="age -d -i YOUR-KEY key.age > key.txt\n  " if to else "", name="IDENTITY" if to else "key.txt").encode())
        warn = "" if to else ("\nkey.txt in it is NOT locked: whoever gets this folder can read the session. With --to PUBLIC-KEY only one reader can.")
        return f"{out} now holds this one session and nothing that opens another one.{warn}\nA shared session cannot be taken back."

    def destroy(self, session: str) -> str:
        """Make one session unreadable for good, by destroying the only key that opens it."""
        f, log = self.key_file(session), self.source(session)["log"]
        with Busy(self.folder / "sessions" / session / "lock"):
            if not f.exists():
                raise VaultError(f"the key of session {session} is gone already")
            f.unlink()
            self.chain(session).append("key destroyed", {})
        return (f"The key of session {session} is destroyed. This vault can no longer open it, and neither can the owner key or the recovery key.\n"
                "What this does NOT reach:\n"
                f"  - the unlocked log itself, if it is still there: {log}{' (it IS there)' if Path(log).exists() else ' (it is not there now)'}\n"
                "  - backups of the vault's keys folder; delete this session's key file from them too\n"
                "  - copies you shared, and whatever a disk keeps of deleted files")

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

The proofs show that the session has not changed since it was sealed. They do not show that what it says is true, or that it
was complete or honest when it was sealed. Likely secrets were removed before locking; some may have been missed.
journal.jsonl, if present, is a copy made by the sender. It shows nothing against the sender unless you have your own older copy.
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


# -- checking, for the owner and for a reader who was given one session --------------------------------------------------------------

def check(chain: Chain, get, secret: str = "", seen=None, text: bytes | None = None) -> Findings:
    """Is this the session that was sealed, and if not, which piece was changed? Without the key: only the locked form."""
    records, found = chain.check(seen)
    pieces = [r for r in records if r and r.kind == "piece"]
    marks = {r.body.get("locked"): r.body.get("n") for r in pieces}
    opened: dict[int, bytes] = {}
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
                head, data = unpack(age.unlock(locked, secret))
            except (VaultError, age.AgeError) as exc:
                found.changed.append((r.n, f"piece {n} does not open with this key: {exc}"))
                continue
            if (head["session"], head["n"]) != (chain.name, n) or salted(head["salt"], data) != r.body["unlocked"]:
                found.changed.append((r.n, f"piece {n}: the unlocked text is not the one that was sealed"))
                continue
            opened[n] = data
    last = records[-1] if records else None
    closed = next((r for r in records if r and r.kind == "closed"), None)
    if not records:
        found.open.append("there are no records")
    if closed and closed.body.get("pieces") != len(pieces):
        found.changed.append((closed.n, f"the session was closed with {closed.body.get('pieces')} pieces, and there are {len(pieces)}"))
    if records and not closed:
        found.open.append("the session was never closed, so pieces after the last one here could have been left out")
    if last and last.kind == "key destroyed":
        found.notes.append("the owner destroyed the key of this session")
    found.notes.append(f"{len(pieces)} pieces: " + ("the locked and the unlocked form were checked" if secret else "only the locked form was checked, because no key was used"))
    if text is not None and secret and len(opened) == len(pieces):
        compare(found, opened, text)
    return found


def compare(found: Findings, opened: dict[int, bytes], text: bytes) -> None:
    """Is a readable copy the same as the sealed session? Names the pieces that are not in it as they were sealed."""
    if b"".join(opened[n] for n in sorted(opened)) == text:
        found.notes.append("the readable copy is, byte for byte, the sealed session")
        return
    at, bad = 0, []
    for n in sorted(opened):
        where = text.find(opened[n], at)
        if where < 0:
            bad.append(n)
        else:
            at = where + len(opened[n])
    if bad:
        found.changed.append((bad[0] + 1, f"the readable copy differs from the sealed session in piece {', '.join(map(str, bad))}"))
    else:
        found.changed.append((1, "the readable copy has text in it that is not in the sealed session"))


class Shared:
    """A folder made by Vault.share, on the reader's machine."""

    def __init__(self, folder: str | Path, key: str | Path | None = None, sealer: Sealer | None = None):
        self.folder = Path(folder)
        records = self.folder / "records.jsonl"
        if not records.is_file():
            raise VaultError(f"{folder} is not a shared session")
        try:
            name = json.loads(records.read_bytes().split(b"\n")[0])["chain"]
        except (ValueError, KeyError, TypeError):
            raise VaultError("record 1 was changed: it is no longer readable") from None
        self.chain = Chain(self.folder, name, sealer or Journal(self.folder / "journal.jsonl"))
        self.secret = ""
        if key:
            self.secret = age.read_secret(key)
            if (locked := self.folder / "key.age").exists():
                self.secret = age.unlock(locked.read_bytes(), self.secret).decode().strip()

    def get(self, n: int) -> bytes:
        return (self.folder / "pieces" / f"{int(n):06}.age").read_bytes()

    def verify(self, seen=None, text: bytes | None = None) -> Findings:
        return check(self.chain, self.get, self.secret, seen, text)

    def read(self) -> bytes:
        found = self.verify()
        if found.changed or not self.secret:
            raise VaultError(found.text() if found.changed else "a key is needed to read this")
        return b"".join(unpack(age.unlock(self.get(r.body["n"]), self.secret))[1] for r in self.chain.records() if r.kind == "piece")


