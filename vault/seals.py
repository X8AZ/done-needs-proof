"""The small agreement between this folder and whatever keeps the sealed history.

A `Sealer` is handed 32-byte fingerprints, never the thing itself, and gives back a proof. What is inside the proof is the
sealer's own business. The history being built in app/ (numbered rows, outside stamps) can be put behind these four calls;
that is not done here. `Journal` is a stand-in for trying things out: a numbered list in a file on this machine.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from vault.base import FIRST, Busy, VaultError, append_line, canonical, now, sha


class SealError(VaultError):
    pass


@dataclass(frozen=True)
class Standing:
    kind: str           # "sealed"; "waiting" (promised, proves nothing yet); "wrong" (not a proof for this fingerprint)
    says: str           # by what, and since when, in words


class Sealer(Protocol):
    name: str

    def seal(self, fingerprint: bytes, history: bytes) -> bytes:
        """A proof for these 32 bytes. `history` is the fingerprint of the first record of the history it belongs to, so that a missing
        record can be noticed later. SealError if it cannot be made now; it is tried again later."""

    def sealed(self, history: bytes) -> list[str] | None:
        """The fingerprints (as hex) of everything sealed in this history, or None if this sealer does not keep them apart. With None, records
        cut off at the end are noticed only by someone who has seen them."""

    def check(self, fingerprint: bytes, proof: bytes) -> Standing:
        """What the proof is worth today."""

    def newer(self, fingerprint: bytes, proof: bytes) -> bytes | None:
        """A more complete proof if there is one by now: an outside stamp takes hours to become final."""


class Journal:
    """The local stand-in. It notices a change made by anyone who cannot also rewrite this file, and nobody else: the owner of the
    machine can rewrite it. A reader who kept a copy of the file from before is protected against that too."""

    name = "local journal (a stand-in, not an outside stamp)"

    def __init__(self, path: str | Path):
        self.path, self.known, self.stamp = Path(path), [], None

    def rows(self) -> list[bytes]:
        at = self.path.stat() if self.path.exists() else None
        stamp = (at.st_size, at.st_mtime_ns) if at else (0, 0)
        if stamp != self.stamp:
            before, rows = FIRST, []
            for n, raw in enumerate(self.path.read_bytes().splitlines() if at else [], 1):
                try:
                    row = json.loads(raw)
                    good = canonical(row) == raw and row["n"] == n and row["prev"] == before and len(bytes.fromhex(row["fingerprint"])) == 32
                except (ValueError, KeyError, TypeError, RecursionError):
                    good = False
                if not good:
                    raise SealError(f"the journal {self.path} was changed or damaged at line {n}")
                rows.append(raw)
                before = sha(raw).hex()
            self.known, self.stamp = rows, stamp
        return self.known

    def seal(self, fingerprint: bytes, history: bytes) -> bytes:
        if any(type(x) is not bytes or len(x) != 32 for x in (fingerprint, history)):
            raise TypeError("only 32-byte fingerprints are ever handed to a sealer")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with Busy(self.path.with_suffix(".lock")):
            rows, new = self.rows(), {"fingerprint": fingerprint.hex(), "history": history.hex()}
            for n, raw in enumerate(rows, 1):           # sealed already, and only the proof was lost: the old line still counts
                if new["fingerprint"].encode() in raw and new.items() <= json.loads(raw).items():
                    return canonical({"journal line": n, "is": sha(raw).hex()})
            raw = canonical({**new, "n": len(rows) + 1, "ts": now(), "prev": sha(rows[-1]).hex() if rows else FIRST})
            append_line(self.path, raw)
        return canonical({"journal line": len(rows) + 1, "is": sha(raw).hex()})

    def check(self, fingerprint: bytes, proof: bytes) -> Standing:
        try:
            p = json.loads(proof)
            n, mark = p["journal line"], p["is"]
            if type(n) is not int or n < 1:
                raise ValueError
        except (ValueError, KeyError, TypeError, RecursionError):
            return Standing("wrong", "this is not a proof from the local journal")
        try:
            rows = self.rows()
        except SealError as exc:
            return Standing("wrong", str(exc))
        if n > len(rows):
            return Standing("wrong", f"the journal ends at line {len(rows)} and the proof names line {n}")
        row = json.loads(rows[n - 1])
        if sha(rows[n - 1]).hex() != mark or row["fingerprint"] != fingerprint.hex():
            return Standing("wrong", f"line {n} of the journal is about something else")
        return Standing("sealed", f"line {n} of the {self.name}, dated {row['ts']} by this machine's own clock")

    def newer(self, fingerprint: bytes, proof: bytes) -> bytes | None:
        return None

    def sealed(self, history: bytes) -> list[str] | None:
        try:
            return [json.loads(raw)["fingerprint"] for raw in self.rows() if b'"history":"%s"' % history.hex().encode() in raw]
        except SealError:
            return None                                 # check() says what is wrong with the journal
