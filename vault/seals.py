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
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app import history, stamp, verify
from app.history import Seal, moment, sha
from app.store import Store
from vault.base import VaultError, append_line, canonical, write


class SealError(VaultError):
    pass


@dataclass(frozen=True)
class Standing:
    kind: str           # "sealed"; "waiting" (proves nothing yet); "wrong" (not a proof for this fingerprint)
    says: str           # by what, in words
    row: float = 0      # when it was sealed, by the clock of the machine that sealed it; 0: not known
    block: float = 0    # when it was in a Bitcoin block that somebody looked at; 0: in none


class Sealer(Protocol):
    name: str

    def seal(self, fingerprint: bytes, history: bytes) -> bytes:
        """A proof for these 32 bytes. `history` names the chain of records it belongs to, also in 32 bytes, so that a missing record can be
        noticed later. SealError if it cannot be made now; it is tried again later."""

    def sealed(self, history: bytes) -> list[str] | None:
        """The fingerprints (as hex) of everything sealed in this history, or None if this sealer cannot tell. With None, records
        cut off at the end are noticed only by someone who has seen them."""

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
        if row["kind"] != "sealed" or not all(len(bytes.fromhex(row["body"][k])) == 32 for k in ("fingerprint", "history")):
            raise ValueError
        return raw, row, base64.b64decode(p["stamp"], validate=True)
    except (ValueError, KeyError, TypeError, AttributeError, RecursionError, binascii.Error):
        raise ValueError("this is not a proof from the sealed history") from None


def have_library() -> bool:
    try:
        return bool(stamp.library())
    except stamp.StampError:
        return False


def headers_from(files, explorer: str) -> stamp.Headers:
    try:
        out = stamp.Headers("", explorer)
        for f in files:
            out.known |= stamp.Headers(str(f)).known
        return out
    except (OSError, ValueError) as exc:
        raise SealError(f"the Bitcoin block headers cannot be used: {exc}") from None


# -- the owner's side --------------------------------------------------------------------------------------------------------

class SealedHistory:
    """It notices a change made by anyone who cannot also rewrite this folder. Whoever can do that, the owner included, is caught only by an
    outside stamp of which somebody else kept a copy (`kept`: folders with such copies)."""

    name = "sealed history on this machine"

    def __init__(self, folder: str | Path, explorer: str = "", headers: str = "", kept=(), least_work: float | None = None):
        self.folder, self.kept, self.least_work = Path(folder), [Path(k) for k in kept], least_work
        self.file, self.copies, self.blocks = self.folder / "done-check.sqlite3", self.folder / "stamps", self.folder / "headers.txt"
        self.headers = headers_from([f for f in (self.blocks, headers) if f and (f != self.blocks or self.blocks.exists())], explorer)
        self.mark, self.store, self.rows = None, None, []
        for k in self.kept:
            if not any(k.glob("rows-to-*.json")):       # a slip of the user's, not a change to the history
                raise SealError(f"there are no stamps in {k}")

    def state(self):
        at = self.file.stat() if self.file.exists() else None
        return (at.st_ino, at.st_size, at.st_mtime_ns) if at else (0, 0, 0)

    def load(self) -> list[bytes]:
        """All rows, after every link was checked and every stamp was laid beside the rows it covers. SealError if something does not fit."""
        if (state := self.state()) != self.mark:
            self.mark, self.rows, self.index, self.times, self.worth = None, [], {}, [], {}
            folders = [self.copies] * any(self.copies.glob("rows-to-*.json")) + self.kept
            try:
                books, stamps = verify.load(self.folder, folders) if self.file.exists() else ({}, [s for f in folders for s in verify.load_stamps(f)])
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
        self.index[row["body"].get("fingerprint"), row["body"].get("history")] = row["seq"]
        # A row was written after the one before it, so it cannot be older, whatever its own date says.
        self.times.append(max(moment(row["ts"]), self.times[-1] if self.times else 0))

    def seal(self, fingerprint: bytes, history: bytes) -> bytes:
        if any(type(x) is not bytes or len(x) != 32 for x in (fingerprint, history)):
            raise TypeError("only 32-byte fingerprints are ever handed to a sealer")
        rows = self.load()
        if n := self.index.get((fingerprint.hex(), history.hex())):         # sealed already, and only the proof was lost: the old row still counts
            return bundle(rows[n - 1])
        try:
            if not self.store or not self.file.exists():
                self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
                self.store = Store(self.folder)
            raw = self.store.seal(fingerprint.hex(), history.hex())
        except (OSError, sqlite3.Error) as exc:
            raise SealError(f"the sealed history in {self.folder} cannot be written: {exc}") from None
        if len(rows) + 1 == json.loads(raw)["seq"]:      # nobody else wrote in the meantime: no need to read it all again
            self.take(raw)
            self.mark = self.state()
        return bundle(raw)

    def sealed(self, history: bytes) -> list[str] | None:
        try:
            self.load()
        except SealError:
            return None                                 # check() says what is wrong
        return [mark for mark, of in self.index if of == history.hex()]

    def rows_of(self, history: bytes) -> list[bytes]:
        self.load()
        return [self.rows[n - 1] for (_, of), n in self.index.items() if of == history.hex()]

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
        found = self.stamp_of(n)
        if not found:
            return Standing("sealed", f"row {n} of the {self.name}; no outside stamp", self.times[n - 1])
        if found[0] not in self.worth:
            self.worth[found[0]] = self.look(*found)
        s = self.worth[found[0]]
        words = {"final": s.says, "pending": f"its outside stamp is {s.says}, which proves nothing yet",
                 "unchecked": f"its outside stamp is not looked at yet (name a block explorer with --explorer): {s.says}"}
        return Standing("sealed", f"row {n} of the {self.name}; {words.get(s.kind, 'its outside stamp proves nothing: ' + s.says)}",
                        self.times[n - 1], s.time if s.kind == "final" else 0)

    def look(self, seal: Seal, proof: bytes) -> stamp.Standing:
        if not proof:
            return stamp.Standing("unread", f"the library that reads it is missing: {stamp.WHERE}")
        try:
            way = stamp.read(proof, seal.written())
        except ValueError as exc:
            return stamp.Standing("wrong", str(exc))
        s = stamp.standing(way, self.headers, self.least_work)
        if s.kind == "final":                           # keep the block's header, so that the next look needs no explorer
            old = self.blocks.read_text().split() if self.blocks.exists() else []
            for header in {self.headers.known[r].hex() for r, _ in stamp.blocks(way) if r in self.headers.known} - set(old):
                append_line(self.blocks, header.encode())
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
        """Everything that would go out for the rows without a stamp. Only written down here: nothing is sent."""
        rows = self.load()
        new = rows[self.stamps[-1][0].seq if self.stamps else 0:]
        if not new:
            self.prepared.unlink(missing_ok=True)
            return None
        seal = history.seal(new)
        write(self.prepared, seal.written())
        return seal

    def send(self, stamper: stamp.Stamper) -> list[str]:
        """Send exactly what `prepare` showed, if something was prepared, and complete older stamps. Returns what happened, in words."""
        rows, said, fresh = self.load(), [], None
        if self.file.exists():
            self.store = self.store or Store(self.folder)
        if self.prepared.exists():
            try:
                seal = Seal.read(self.prepared.read_bytes())
                after = self.stamps[-1][0].seq if self.stamps else 0
                if seal.first != after + 1 or seal.seq > len(rows) or history.seal(rows[after:seal.seq], seal.ts) != seal:
                    raise ValueError("it does not fit the history")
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
    final outside stamp nothing here counts for more than the sender's word."""

    name = "sender's sealed history"

    def __init__(self, rows: str | Path = "", explorer: str = "", headers: str = "", kept=(), least_work: float | None = None):
        self.headers, self.least_work, self.rows = headers_from([headers] if headers else [], explorer), least_work, {}
        try:
            self.kept = [s for folder in kept for s in verify.load_stamps(Path(folder))] if kept else None
            for raw in Path(rows).read_bytes().splitlines() if rows else []:
                self.rows[history.read_row(raw)["seq"]] = raw
        except (OSError, ValueError) as exc:
            raise SealError(f"the copy of the history or of the stamps cannot be used: {exc}") from None

    def seal(self, fingerprint: bytes, history: bytes) -> bytes:
        raise SealError("only the owner of a vault can seal")

    def newer(self, fingerprint: bytes, proof: bytes) -> bytes | None:
        return None

    def sealed(self, history: bytes) -> list[str] | None:
        bodies = [json.loads(raw)["body"] for raw in self.rows.values()]
        return [b["fingerprint"] for b in bodies if b.get("history") == history.hex()] if bodies else None

    def check(self, fingerprint: bytes, proof: bytes) -> Standing:
        try:
            raw, row, ots = unbundle(proof)
        except ValueError as exc:
            return Standing("wrong", str(exc))
        n, when = row["seq"], moment(row["ts"])
        if row["body"]["fingerprint"] != fingerprint.hex():
            return Standing("wrong", f"its proof, row {n} of the history, is about something else")
        if self.rows and self.rows.get(n, raw if n > max(self.rows) else b"") != raw:
            return Standing("wrong", f"row {n} is not in the copy of the history as it stands in the proof")
        if not ots:
            return Standing("waiting", "there is no outside stamp, so the sender could have made it at any time and dated it as they liked", when)
        try:
            found, _ = verify.check_row(raw, ots, self.headers, kept=self.kept, least_work=self.least_work)
            if found.changed:
                return Standing("wrong", "; ".join(found.changed))
            s = stamp.standing(stamp.read_row_proof(raw, n, ots)[1], self.headers, self.least_work)
        except ValueError as exc:
            return Standing("wrong", str(exc))
        except stamp.StampError as exc:
            return Standing("waiting", str(exc), when)
        if s.kind != "final" or found.bare:
            return Standing("waiting", "; ".join([*found.faulty, *found.open, *found.bare]), when)
        return Standing("sealed", f"row {n} of the {self.name}; {s.says}", when, s.time)
