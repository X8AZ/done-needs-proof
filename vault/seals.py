"""The agreement between this folder and whatever keeps the sealed history, and its two sides.

A `Sealer` is handed 32-byte fingerprints, never the thing itself, and gives back a proof. `SealedHistory` is the owner's side: the numbered,
linked rows of app/history.py, in a database of the vault's own, which an outside stamp may cover later. `Carried` is the reader's side: it
looks at proofs that came with a shared session or claim and has no history of its own.

Nothing here sends anything while sealing or checking, except that an explorer the user names is asked for Bitcoin blocks by number. The only way
out is `SealedHistory.send`, which wants a stamper handed to it; `python3 -m vault stamp --send` is the one place that makes one.
"""

from __future__ import annotations

import base64
import binascii
import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app import history, stamp, verify
from app.history import Seal, moment, sha
from app.store import Store
from vault.base import VaultError, canonical, read_some, write

ROWS = 256 << 20        # bytes of a copy of a history, at most
ASKS = 200              # blocks that an explorer is asked for on behalf of a file from somebody else, at most


class SealError(VaultError):
    pass


@dataclass(frozen=True)
class Standing:
    kind: str           # "sealed"; "waiting" (proves nothing yet); "wrong" (not a proof for this fingerprint)
    says: str           # by what, in words
    row: float = 0      # when it was sealed, by the clock of the machine that sealed it; 0: not known
    block: float = 0    # when it was in a Bitcoin block that somebody looked at; 0: in none
    of: str = ""        # the history that the proof was made for, in hex; "" if this sealer cannot say
    open: str = ""      # what is not protected although it is sealed
    date: str = ""      # a false date in the proof itself


class Sealer(Protocol):
    name: str

    def seal(self, fingerprint: bytes, history: bytes) -> bytes:
        """A proof for these 32 bytes. `history` names the chain of records it belongs to, also in 32 bytes, so that a missing record can be
        noticed later. SealError if it cannot be made now; it is tried again later."""

    def sealed(self, history: bytes) -> list[str] | None:
        """The fingerprints (as hex) of everything sealed in this history, or None if this sealer cannot tell. With None, records
        cut off at the end are noticed only by someone who has seen them. SealError if what the sealer keeps was changed: never None then."""

    def check(self, fingerprint: bytes, proof: bytes) -> Standing:
        """What the proof is worth today. SealError if what the sealer itself keeps was changed: then no proof is worth anything."""

    def newer(self, fingerprint: bytes, proof: bytes) -> bytes | None:
        """A more complete proof if there is one by now: an outside stamp takes hours to become final."""


# -- a proof: one row of the history and, once it is stamped, the way from that row to the stamp ------------------------------------

def bundle(raw: bytes, ots: bytes = b"") -> bytes:
    return canonical({"row": raw.decode(), "stamp": base64.b64encode(ots).decode()})


def unbundle(proof: bytes) -> tuple[bytes, dict, bytes]:
    try:
        p = json.loads(proof)
        raw = p["row"].encode()
        row = history.read_row(raw)
        if set(p) != {"row", "stamp"} or row["kind"] != "sealed" or set(row["body"]) != {"fingerprint", "history"} \
                or not all(len(bytes.fromhex(mark)) == 32 for mark in row["body"].values()):
            raise ValueError
        return raw, row, base64.b64decode(p["stamp"], validate=True)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, binascii.Error):
        raise ValueError("this is not a proof from the sealed history") from None


def history_of(raw: bytes) -> str:
    return json.loads(raw)["body"].get("history", "")


def have_library() -> bool:
    try:
        return bool(stamp.library())
    except stamp.StampError:
        return False


def headers_from(explorer: str, most: int = 1000) -> stamp.Headers:
    try:
        return stamp.Headers("", explorer, most=most)
    except ValueError as exc:
        raise SealError(str(exc)) from None


# -- the owner's side --------------------------------------------------------------------------------------------------------

class SealedHistory:
    """It notices a change made by anyone who cannot also rewrite this folder. Whoever can do that, the owner included, is caught only by an
    outside stamp of which somebody else kept a copy (`kept`: folders with such copies)."""

    name = "sealed history on this machine"

    def __init__(self, folder: str | Path, explorer: str = "", kept=(), least_work: float | None = None):
        self.folder, self.kept, self.least_work = Path(folder), [Path(k) for k in kept], least_work
        self.file, self.copies, self.blocks = self.folder / "done-check.sqlite3", self.folder / "stamps", self.folder / "headers.txt"
        self.headers = headers_from(explorer)
        self.headers.known.update(self.looked_up())
        self.mark, self.store, self.rows = None, None, []
        for k in self.kept:
            if not any(k.glob("rows-to-*.json")):       # a slip of the user's, not a change to the history
                raise SealError(f"there are no stamps in {k}")

    def looked_up(self) -> dict[bytes, bytes]:
        """The headers of blocks that an explorer gave once. A header shows when its block was made and how much work is in it, and not which number it
        has, so no number is kept or believed here. A line that is not a header, such as half a one after a power cut, counts as not there."""
        words = [line.split()[:1] for line in read_some(self.blocks, ROWS).decode("ascii", "replace").splitlines()] if self.blocks.exists() else []
        headers = [bytes.fromhex(w[0]) for w in words if w and re.fullmatch("[0-9a-f]{160}", w[0])]
        return {h[36:68]: h for h in headers}

    def state(self):
        at = self.file.stat() if self.file.exists() else None
        return (at.st_ino, at.st_size, at.st_mtime_ns) if at else (0, 0, 0)

    def begun(self) -> bool:
        """Is there a history in the file? Not if the machine stopped while its tables were made, one after the other. If it stopped in the middle of
        a row, SQLite undoes that when the file is opened like this, and nobody can read it before."""
        if not self.file.exists():
            return False
        db = sqlite3.connect(self.file, timeout=30)
        try:
            tables = {name for name, in db.execute("select name from sqlite_master")}
            return {"history", "stamps"} <= tables or "history" in tables and bool(db.execute("select 1 from history limit 1").fetchone())
        finally:
            db.close()

    def load(self) -> list[bytes]:
        """All rows, after every link was checked and every stamp was laid beside the rows it covers. SealError if something does not fit."""
        if (state := self.state()) != self.mark:
            self.mark, self.rows, self.index, self.times, self.worth = None, [], {}, [], {}
            folders = [self.copies] * any(self.copies.glob("rows-to-*.json")) + self.kept
            try:
                self.reach = max((seal.seq for k in self.kept for _, seal, _ in verify.load_stamps(k)), default=0)
                books, stamps = verify.load(self.folder, folders) if self.begun() else ({}, [s for f in folders for s in verify.load_stamps(f)])
                if stamps and not have_library():
                    stamps = [(where, seal, b"") for where, seal, _ in stamps]          # whether they fit the rows can still be seen
                found = verify.check_history(books, stamps, self.headers, least_work=self.least_work)
            except (OSError, ValueError, sqlite3.Error) as exc:
                raise SealError(f"the sealed history in {self.folder} cannot be read, or is damaged: {exc}") from None
            if found.changed:
                raise SealError(f"the sealed history was changed or damaged: {'; '.join(found.changed[:3])}")
            self.stamps = [(seal, proof) for where, seal, proof in stamps if where == "database"]
            for raw in books.get("shared", []):
                self.take(raw)
            self.mark = state
        return self.rows

    def take(self, raw: bytes) -> None:
        row = history.read_row(raw)
        self.rows.append(raw)
        self.index.setdefault((row["body"].get("fingerprint"), row["body"].get("history")), row["seq"])
        # A row was written after the one before it, so it cannot be older, whatever its own date says.
        self.times.append(max(moment(row["ts"]), self.times[-1] if self.times else 0))

    def seal(self, fingerprint: bytes, history: bytes) -> bytes:
        if any(type(x) is not bytes or len(x) != 32 for x in (fingerprint, history)):
            raise TypeError("only 32-byte fingerprints are ever handed to a sealer")
        rows = self.load()
        if n := self.index.get((fingerprint.hex(), history.hex())):         # sealed already, and only the proof was lost: the old row still counts
            return bundle(rows[n - 1])
        try:
            if not self.store or not rows:              # also when the tables were never finished
                self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                self.store = Store(self.folder)
            raw = self.store.seal(fingerprint.hex(), history.hex(), len(rows))
        except (OSError, sqlite3.Error) as exc:
            raise SealError(f"the sealed history in {self.folder} cannot be written: {exc}") from None
        if len(rows) + 1 == json.loads(raw)["seq"]:      # nobody else wrote in the meantime: no need to read it all again
            self.take(raw)
            self.mark = self.state()
        return bundle(raw)

    def sealed(self, history: bytes) -> list[str] | None:
        self.load()
        return [mark for mark, of in self.index if of == history.hex()]

    def strangers(self, known) -> list[dict]:
        """The rows of all histories but those that `known()` names. It is asked after the rows were read: a record is written before it is sealed,
        so a session that starts at this moment is in both or in neither."""
        self.load()
        rows, mine = list(self.index.items()), known()
        return [history.read_row(self.rows[n - 1]) for (_, of), n in rows if of not in mine]

    def rows_of(self, history: bytes) -> list[bytes]:
        """Every one of them, also a second row for one record, as older versions could make it."""
        return [raw for raw in self.load() if history_of(raw) == history.hex()]

    def stamp_of(self, n: int) -> tuple[Seal, bytes] | None:
        return next(((s, p) for s, p in self.stamps if s.first <= n <= s.seq), None)

    def check(self, fingerprint: bytes, proof: bytes) -> Standing:
        try:
            raw, row, _ = unbundle(proof)
        except ValueError as exc:
            return Standing("wrong", str(exc))
        n = row["seq"]
        if n > len(self.load()):
            self.mark = None                            # another process may have written while this one did
        if n > len(rows := self.load()):
            return Standing("wrong", f"the sealed history ends at row {len(rows)} and the proof names row {n}")
        if rows[n - 1] != raw or row["body"]["fingerprint"] != fingerprint.hex():
            return Standing("wrong", f"row {n} of the sealed history is about something else")
        found, of = self.stamp_of(n), row["body"]["history"]
        beyond = f"the kept stamps end before it (at row {self.reach} of the history), so they do not show that it is the first one with its number" \
            if self.kept and n > self.reach else ""
        if not found:
            return Standing("sealed", f"row {n} of the {self.name}; no outside stamp", self.times[n - 1], of=of, open=beyond)
        if found[0] not in self.worth:
            self.worth[found[0]] = self.look(*found)
        s, date = self.worth[found[0]], ""
        if s.kind == "wrong":
            beyond = "; ".join([*[beyond] * bool(beyond), f"its outside stamp proves nothing: {s.says}"])
        elif s.kind == "final" and s.time < moment(found[0].ts) - verify.DRIFT:
            date = f"its outside stamp is dated {found[0].ts}, but was in a block on {verify.day(s.time)} already: that date is false"
        words = {"final": s.says, "pending": f"its outside stamp is {s.says}, which proves nothing yet",
                 "unchecked": f"its outside stamp is not looked at yet (name a block explorer with --explorer): {s.says}"}
        return Standing("sealed", f"row {n} of the {self.name}; {words.get(s.kind, 'its outside stamp proves nothing: ' + s.says)}",
                        self.times[n - 1], s.time if s.kind == "final" else 0, of, beyond, date)

    def look(self, seal: Seal, proof: bytes) -> stamp.Standing:
        if not proof and have_library():
            return stamp.Standing("wrong", "nothing is left of it")
        if not proof:
            return stamp.Standing("unread", f"the library that reads it is missing: {stamp.WHERE}")
        try:
            way = stamp.read(proof, seal.written())
        except ValueError as exc:
            return stamp.Standing("wrong", str(exc))
        s = stamp.standing(way, self.headers, self.least_work)
        if s.kind == "final":                           # keep the block's header, so that the next look needs no explorer
            old, roots = self.looked_up(), {r for r, _ in stamp.blocks(way)}
            new = old | {r: h for r, h in self.headers.known.items() if r in roots}
            try:
                if new != old:
                    write(self.blocks, b"".join(h.hex().encode() + b"\n" for h in new.values()))
            except OSError:
                pass                                    # it is only asked again next time
        return s

    def newer(self, fingerprint: bytes, proof: bytes) -> bytes | None:
        """The proof with the way to the stamp in it, as far as that has got: what a reader needs who does not have this history."""
        raw, row, _ = unbundle(proof)
        rows, found = self.load(), self.stamp_of(row["seq"])
        if not found or not found[1]:
            return None
        seal, ots = found
        leaves = [history.leaf(r) for r in rows[seal.first - 1:seal.seq]]
        new = bundle(raw, stamp.row_proof(raw, history.path(leaves, row["seq"] - seal.first), seal, ots, row["seq"]))
        return new if new != proof else None

    # -- the outside stamp: first shown, then sent --

    @property
    def prepared(self) -> Path:
        return self.folder / "next-stamp.json"

    def prepare(self) -> Seal | None:
        """Everything that would go out for the rows without a stamp. Only written down here: nothing is sent. What was shown once stays as it is
        until it is sent: so whoever sends it sends what they saw, also if somebody else looked in between."""
        try:
            return self.waiting()
        except ValueError:                              # none, or not one for the rows that are here
            pass
        rows = self.load()
        new = rows[self.stamps[-1][0].seq if self.stamps else 0:]
        if not new:
            self.prepared.unlink(missing_ok=True)
            return None
        seal = history.seal(new)
        write(self.prepared, seal.written())
        return seal

    def waiting(self) -> Seal:
        """What was prepared and not sent yet. ValueError if there is none that fits the rows that are here."""
        rows, after = self.load(), self.stamps[-1][0].seq if self.stamps else 0
        if not self.prepared.exists():
            raise ValueError("there is none")
        seal = Seal.read(read_some(self.prepared, 1 << 20))
        if seal.first != after + 1 or seal.seq > len(rows) or history.seal(rows[after:seal.seq], seal.ts) != seal:
            raise ValueError("it does not fit the history")
        return seal

    def send(self, stamper: stamp.Stamper) -> list[str]:
        """Send exactly what `prepare` showed, if something was prepared, and complete older stamps. Returns what happened, in words."""
        self.load()
        said, fresh = [], None
        if self.file.exists():
            self.store = self.store or Store(self.folder)
        if self.prepared.exists():
            try:
                seal = self.waiting()
            except ValueError as exc:
                raise SealError(f"the prepared stamp cannot be used ({exc}). Prepare it again: python3 -m vault stamp") from None
            try:
                self.store.keep_stamp(seal, stamper.stamp(seal))
            except stamp.StampError as exc:
                raise SealError(f"nothing was stamped: {exc}. What was prepared is still there; try again later") from None
            self.prepared.unlink()
            fresh = seal
            said.append(f"Sent {sha(seal.written()).hex()}, for rows {seal.first} to {seal.seq}.")
        sent = self.store.sent() if self.store else {}
        for seal, proof in self.store.stamps() if self.store else []:
            try:
                if seal != fresh:
                    stamp.chase(self.store, stamper, seal, proof, sent.get(seal.seq, 0))
            except (stamp.StampError, ValueError) as exc:
                said.append(f"The stamp for rows {seal.first} to {seal.seq} could not be completed: {exc}")
        if self.store:
            self.store.save_stamps(self.copies)
            for seal, proof in self.store.stamps():
                there = [height for _, height in stamp.blocks(stamp.read(proof))]
                said.append(f"Rows {seal.first} to {seal.seq}: " + (f"the calendars name Bitcoin block {min(there)}." if there else "only promised so far. Come back in some hours."))
        self.mark = None
        return said


# -- the reader's side ---------------------------------------------------------------------------------------------------------

class Carried:
    """Proofs that came from somebody else. `rows`: a history.jsonl, the one that came along or an older copy of the reader's own. Without a
    final outside stamp nothing here counts for more than the sender's word. `own`: the rows are the reader's copy, kept from an earlier time, and what
    is checked now must be about the history that they are about. Rows that came along say nothing of the kind: the sender would leave them out."""

    name = "sender's sealed history"

    def __init__(self, rows: str | Path = "", explorer: str = "", kept=(), least_work: float | None = None, own: bool = False):
        self.headers, self.least_work, self.rows, self.one = headers_from(explorer, ASKS), least_work, {}, own
        try:
            self.kept = [s for folder in kept for s in verify.load_stamps(Path(folder))] if kept else None
            for raw in read_some(rows, ROWS).splitlines() if rows else []:
                self.rows[history.read_row(raw)["seq"]] = raw
        except (OSError, ValueError, VaultError) as exc:
            raise SealError(f"the copy of the history or of the stamps cannot be used: {exc}") from None

    def beside(self, rows: str | Path) -> "Carried":
        """The same reader, with the rows that came with something else."""
        other = Carried(rows)
        other.headers, other.least_work, other.kept = self.headers, self.least_work, self.kept
        return other

    def seal(self, fingerprint: bytes, history: bytes) -> bytes:
        raise SealError("only the owner of a vault can seal")

    def newer(self, fingerprint: bytes, proof: bytes) -> bytes | None:
        return None

    def sealed(self, history: bytes) -> list[str] | None:
        bodies = [json.loads(raw)["body"] for raw in self.rows.values()]
        return [str(b.get("fingerprint")) for b in bodies if b.get("history") == history.hex()] if bodies else None

    def check(self, fingerprint: bytes, proof: bytes) -> Standing:
        try:
            raw, row, ots = unbundle(proof)
        except ValueError as exc:
            return Standing("wrong", str(exc))
        n, when, of = row["seq"], moment(row["ts"]), row["body"]["history"]
        if row["body"]["fingerprint"] != fingerprint.hex():
            return Standing("wrong", f"its proof, row {n} of the history, is about something else")
        if self.rows and self.rows.get(n, raw if n > max(self.rows) else b"") != raw:
            return Standing("wrong", f"row {n} is not in the copy of the history as it stands in the proof")
        if not ots:
            return Standing("waiting", "there is no outside stamp, so the sender could have made it at any time and dated it as they liked", when, of=of)
        try:
            found, _ = verify.check_row(raw, ots, self.headers, kept=self.kept, least_work=self.least_work)
            if found.changed:
                return Standing("wrong", "; ".join(found.changed))
            s = stamp.standing(stamp.read_row_proof(raw, n, ots)[1], self.headers, self.least_work)
        except ValueError as exc:
            return Standing("wrong", str(exc))
        except stamp.StampError as exc:
            return Standing("waiting", str(exc), when, of=of)
        if s.kind != "final" or found.bare:
            return Standing("waiting", "; ".join([*found.faulty, *found.open, *found.bare]), when, of=of)
        return Standing("sealed", f"row {n} of the {self.name}; {s.says}", when, s.time, of, date="; ".join(found.faulty))
