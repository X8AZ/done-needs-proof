"""Numbered records in one file, each holding the fingerprint of the one before, each handed to the sealer.

A folder holds `records.jsonl` and `proofs/NNNNNN`. Sessions, "done" claims and memory all use this.
"""

from __future__ import annotations

import json
import re
import secrets
from dataclasses import dataclass, field
from pathlib import Path

from app.history import moment
from app.verify import DRIFT, LATE, day, spans
from vault.base import FIRST, Busy, Changed, VaultError, alone, append_line, canonical, now, one_line, read_some, sha, write
from vault.seals import Sealer, SealError, Standing

SLACK = 600             # seconds between a record and its seal, or by which a clock may be set back, that nobody is told about
MOST, MOST_PROOF = 256 << 20, 4 << 20       # bytes of one file of records, and of one proof
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
PARTS = {"v", "chain", "n", "ts", "kind", "body", "salt", "prev"}


@dataclass(frozen=True)
class Record:
    raw: bytes
    n: int
    ts: str
    kind: str
    body: dict
    prev: str
    chain: str
    sig: str = ""

    @property
    def fingerprint(self) -> bytes:
        return sha(self.raw)

    @property
    def mark(self) -> str:
        return self.fingerprint.hex()


def read(raw: bytes) -> Record:
    try:
        r = json.loads(raw)
        if canonical(r) != raw or not PARTS <= set(r) <= PARTS | {"sig"} or r["v"] != 1 or type(r["n"]) is not int \
                or not isinstance(r["body"], dict) or not all(isinstance(r[k], str) for k in ("chain", "ts", "kind", "salt", "prev")) \
                or not isinstance(r.get("sig", ""), str) or len(bytes.fromhex(r["salt"])) != 32 \
                or not DATE.fullmatch(r["ts"]):
            raise ValueError
        json.dumps(r, ensure_ascii=False).encode()              # half a character, which JSON can hold, is a ValueError here and not a crash later
    except (ValueError, KeyError, TypeError, RecursionError):
        raise VaultError("not a record written by this tool") from None
    return Record(raw, r["n"], r["ts"], r["kind"], r["body"], r["prev"], r["chain"], r.get("sig", ""))


@dataclass
class Findings:
    """changed: [(record number, what)]: proof of a change or a loss. open: not protected yet. dates: dates that are false, or that nothing
    supports. notes: worth knowing."""
    changed: list[tuple[int, str]] = field(default_factory=list)
    open: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    dates: list[str] = field(default_factory=list)
    gone: int = 0                       # how many sealed records are missing

    @property
    def code(self) -> int:
        return 1 if self.changed else 3 if self.open or self.dates else 0

    def add(self, other: "Findings", n: int, name: str) -> None:
        """What was found about something else that this one rests on, under its name, and nothing twice."""
        self.changed += [(n, name + what) for _, what in other.changed if name + what not in [x for _, x in self.changed]]
        for mine, theirs in ((self.open, other.open), (self.dates, other.dates), (self.notes, other.notes)):
            mine += [name + what for what in theirs if name + what not in mine]

    def text(self) -> str:
        """Each finding on a line of its own. Some of the words in it come from files that anybody may have written, so this is where they are
        made harmless, whoever put them in."""
        lines = []
        for word, found in (("CHANGED", [what for _, what in sorted(self.changed)]), ("DATE", self.dates), ("NOT YET", self.open), ("note", self.notes)):
            lines += [f"{word:<8} {one_line(x, 700)}" for x in found[:20]] + [f"{word:<8} ... and {len(found) - 20} more"] * (len(found) > 20)
        return "\n".join([*lines, {0: "RESULT   The same as what was sealed.", 1: "RESULT   NOT the same as what was sealed.",
                                   3: "RESULT   No sign of a change, but not all of it is protected (see NOT YET and DATE)."}[self.code]])


REPLACED = ("under this id another history was sealed than the one that is here: all records were replaced or started over, from the first one on")
NOT_THIS = ("the copy of the history that it is compared with holds rows, and none of them is about this history: it is the copy of another one, or all "
            "records here were written anew, from the first one on")


def named(history: bytes) -> bytes:
    """What is sealed under the name of a chain to say that this history is its own. Not the history's name itself, which is the fingerprint of a record."""
    return sha(b"the name of " + history)


def set_back(earlier: str, later: str) -> bool:
    try:
        return moment(later) < moment(earlier) - SLACK
    except ValueError:
        return False                                    # said by weigh()


def weigh(found: Findings, r: Record, s: Standing, of: bytes = b"") -> bool:
    """Write down what the seal says about a record, and whether the record's own date fits. False if it is the seal of something else.
    `of`: the history that the record belongs to. A seal made under another name would never be missed there, so it does not count."""
    if s.kind == "wrong":
        found.changed.append((r.n, f"record {r.n} is not the one that was sealed: {s.says}"))
        return False
    if of and s.of and s.of != of.hex():
        found.changed.append((r.n, f"record {r.n} was sealed under the name of another history, where nobody would miss it. This tool does not do that"))
        return False
    if s.date:
        found.dates.append(f"record {r.n}: {s.date}")
    if s.kind != "sealed":
        found.open.append(f"record {r.n}: {s.says}")
    try:
        own = moment(r.ts)
    except ValueError:
        found.dates.append(f"record {r.n} has no readable date")
        return True
    if s.row and own > s.row + SLACK or s.block and own > s.block + DRIFT:
        found.dates.append(f"record {r.n} is dated {r.ts}, but was there already on {day(s.block or s.row)}: its date is false")
    elif s.row and own < s.row - SLACK:
        found.dates.append(f"record {r.n} is dated {r.ts}, but was sealed only on {day(s.row)}: it was dated back, or sealed late, or a clock was wrong. "
                           "Go by the later date")
    elif s.block and own < s.block - LATE:
        found.dates.append(f"record {r.n} is dated {r.ts}, but nothing outside shows that it was there before {day(s.block)}. Go by the later date")
    return True


def pin(text: str) -> tuple[int, str]:
    """`12:ab34...`, the number and fingerprint of a record someone has seen."""
    n, _, mark = text.strip().partition(":")
    try:
        if len(bytes.fromhex(mark)) != 32:
            raise ValueError
        return int(n), mark.lower()
    except ValueError:
        raise VaultError("a seen record is written NUMBER:FINGERPRINT, with all 64 characters of the fingerprint") from None


class Chain:
    """`only`: there is one chain of this name in a vault. Its history is then named after it and not after its first record, so that it
    is noticed also when the whole chain was thrown away or started over. `at`: the lock of the vault it belongs to; a chain that is part of
    nothing larger has its own. `bound`: the history is named after its first record, and that name is sealed once more under the name of the chain.
    Then nobody who cannot rewrite the sealer's books can put another history in its place, from the first record on, without it being said."""

    def __init__(self, folder: Path, name: str, sealer: Sealer, only: bool = False, at: Path | None = None, bound: bool = False):
        self.folder, self.name, self.sealer, self.only, self.bound = Path(folder), name, sealer, only, bound
        self.file, self.at = self.folder / "records.jsonl", at or self.folder / "lock"
        self.unsealed: list[str] = []               # what went wrong with the seal of the last record that was added

    def lock(self) -> Busy:
        return Busy(self.at)

    def raws(self) -> list[bytes]:
        """A last line that was never finished (the machine stopped while writing) does not count and is written over."""
        data = read_some(self.file, MOST) if self.file.exists() else b""
        return data.split(b"\n")[:-1]

    def records(self) -> list[Record]:
        out = []
        for i, raw in enumerate(self.raws(), 1):
            try:
                out.append(read(raw))
            except VaultError:
                raise Changed(f"record {i} of {one_line(self.name, 40)} was changed or is damaged") from None
        return out

    def history(self) -> bytes:
        raws = [] if self.only else self.raws()
        return sha(self.name.encode()) if self.only else sha(raws[0]) if raws else b""

    def tag(self) -> bytes:
        """Under this name the sealer is told which history belongs to this chain's name."""
        return sha(b"the history of " + self.name.encode())

    def others(self) -> set[str]:
        """Histories that were sealed as the one of this name, and are not the one that is here. SealError if the sealer's own books were changed."""
        return set(self.sealer.sealed(self.tag()) or ()) - {named(self.history()).hex()} if self.bound else set()

    def at_home(self) -> list[bytes]:
        """The first record, if it is one of a chain of this name: records that were moved into a folder of another name are as good as gone."""
        try:
            return [raw for raw in self.raws()[:1] if json.loads(raw)["chain"] == self.name]
        except (ValueError, KeyError, TypeError, RecursionError):
            return []

    def draft(self, kind: str, body: dict) -> dict:
        records = self.records()
        return {"v": 1, "chain": self.name, "n": len(records) + 1, "ts": now(), "kind": kind, "body": body, "salt": secrets.token_hex(32),
                "prev": records[-1].mark if records else FIRST}

    @alone
    def add(self, draft: dict) -> Record:
        record = read(canonical(draft))
        raws = self.raws()
        if record.n != len(raws) + 1:
            raise VaultError("another record was written in the meantime; try again")
        if self.file.exists() and self.file.stat().st_size != sum(len(r) + 1 for r in raws):
            write(self.file, b"".join(r + b"\n" for r in raws))
        append_line(self.file, record.raw)
        self.unsealed = self.seal()
        return record

    @alone
    def append(self, kind: str, body: dict) -> Record:
        return self.add(self.draft(kind, body))

    def proof_file(self, n: int) -> Path:
        return self.folder / "proofs" / f"{n:06}"

    def proof(self, n: int) -> bytes:
        f = self.proof_file(n)
        return read_some(f, MOST_PROOF) if f.is_file() else b""

    @alone
    def seal(self) -> list[str]:
        """Hand over what has no proof yet, and fetch better proofs. Returns what went wrong: the records are kept either way."""
        problems, raws, of = [], self.raws(), self.history()
        try:
            if self.others():                           # to seal it would be to vouch for it
                return [REPLACED + ". Nothing of it was sealed"]
        except SealError as exc:
            return [f"record 1 has no seal yet: {exc}"]
        for n, raw in enumerate(raws, 1):
            old, mark = self.proof(n), sha(raw)
            try:
                if old and self.sealer.check(mark, old).kind != "waiting":
                    continue
                new = self.sealer.newer(mark, old) if old else self.sealer.seal(mark, of)
                if new:
                    write(self.proof_file(n), new)
            except (SealError, OSError) as exc:
                problems.append(f"record {n} has no seal yet: {exc}")
                break
        try:
            names = self.sealer.sealed(self.tag()) if self.bound and raws and not problems else None       # None also from a sealer that cannot tell
            if names is not None and named(of).hex() not in names:
                self.sealer.seal(named(of), self.tag())
        except (SealError, OSError) as exc:
            problems.append(f"the name of this history has no seal yet: {exc}")
        return problems

    def missing(self) -> set[str]:
        """Fingerprints that were sealed in this history and belong to no record here. SealError if the sealer's own books were changed."""
        of = self.history()
        return set(self.sealer.sealed(of) or ()) - {sha(raw).hex() for raw in self.raws()} if of else set()

    def check(self, seen: tuple[int, str] | None = None, given_up: frozenset[str] = frozenset()) -> tuple[list[Record | None], Findings]:
        """Every record's own form, number and link, and its seal; and whether the sealer sealed records of this history that are not
        here. `given_up`: missing ones that the owner has accepted as gone. What is written last, the proofs, is read first, and what is written
        first, the records, last: then nothing that is added at this moment looks like a loss."""
        found, out, before, wrong, broken = Findings(), [], FIRST, 0, False
        proofs = self.folder / "proofs"
        proven = [int(p.name) for p in proofs.iterdir() if re.fullmatch("[0-9]{6,9}", p.name)] if proofs.is_dir() else []
        raws, blocks, damaged, sealed = self.raws(), [], False, 0
        of, unprotected = self.history(), {}
        for n, raw in enumerate(raws, 1):
            try:
                r = read(raw)
            except VaultError:
                found.changed.append((n, f"record {n} was changed: it is no longer readable"))
                wrong += 1
                out.append(None)
                before = sha(raw).hex()
                continue
            if (r.chain, r.n) != (self.name, n):
                found.changed.append((n, f"record {n} is not the record {n} of this history"))
            if r.prev != before:
                broken = True
                found.changed.append((n, f"record {n} does not follow from the one before it: one of the two was changed, or one is missing"))
            if (last := next((x for x in reversed(out) if x), None)) and r.ts < last.ts and set_back(last.ts, r.ts):
                found.dates.append(f"record {n} is dated {r.ts}, before the one above it ({last.ts}): it was dated back, or a clock was wrong")
            before = r.mark
            try:
                proof = self.proof(n)
            except (VaultError, OSError) as exc:
                found.changed.append((n, f"the seal of record {n} cannot be read: {exc}"))
                out.append(r)
                continue
            if not proof:
                found.open.append(f"record {n} has no seal, so nothing would show that it was changed or taken out")
            elif not damaged:
                try:
                    s = self.sealer.check(r.fingerprint, proof)
                    fits = weigh(found, r, s, of)
                    wrong += s.kind == "wrong"
                    if n == 1 and not fits and not self.only:
                        of = b""                        # the history is named after this very record: said once is enough
                    if s.open and fits:
                        unprotected.setdefault(s.open, []).append(n)
                    sealed += s.kind == "sealed"
                    blocks += [s.block] if s.block else []
                except SealError as exc:                # said once, and no seal is worth anything then
                    damaged = True
                    found.changed.append((n, str(exc)))
            out.append(r)
        found.open += [f"record{'s' * (len(ns) > 1)} {spans(ns)}: {why}" for why, ns in unprotected.items()]
        try:
            if self.others():
                found.changed.append((1, REPLACED))
            if of and getattr(self.sealer, "one", False) and self.sealer.sealed(of) == []:   # not None: it has rows, and not one of them is about this history
                found.changed.append((1, NOT_THIS))
        except SealError:                               # said below
            pass
        try:
            missing = self.missing() - given_up
        except SealError as exc:                        # what is missing cannot be told then, and that is no reason to say nothing
            missing = set()
            if not damaged:
                found.changed.append((len(raws) + 1, str(exc)))
        if len(missing) > wrong:                        # a changed record is missing in its old form too, and is named above
            found.gone = len(missing) - wrong
            which = "some records are gone" if broken else "the last records are gone"
            found.changed.append((len(raws) + 1, f"{which}: {found.gone} more were sealed than the {len(raws)} that are here"))
        if not found.gone and max(proven, default=0) > len(raws):
            found.changed.append((len(raws) + 1, f"the last records are gone: there are seals up to record {max(proven)}, and records up to {len(raws)}"))
        if seen:
            n, mark = seen
            if n > len(raws):
                found.changed.append((n, f"record {n} was seen before and is gone: the history now ends at {len(raws)}"))
            elif n < 1 or sha(raws[n - 1]).hex() != mark:
                found.changed.append((n, f"record {n} is not the one that was seen before"))
        if sealed:
            found.notes.append(f"{sealed} of {len(raws)} records are in the {self.sealer.name}, and {len(blocks) or 'none'} of them in a Bitcoin block"
                               + (f", the last since {day(max(blocks))}" if blocks else ": their dates are only that machine's own word"))
        return out, found
