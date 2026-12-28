"""The outside stamp. A `Stamper` is given a Seal (four fields, nothing else) and gives back a proof; the only real one here
is OpenTimestamps, which needs no account, key or wallet: public calendar servers gather many fingerprints and put one
combined fingerprint into a Bitcoin transaction. Off unless the operator sets DONE_CHECK_STAMP=opentimestamps.

Proofs are ordinary .ots files, made and read with the published `opentimestamps` library, so anyone can also check them
with the standard `ots` program instead of ours. The library is loaded only when a proof is made or read.

A fresh proof is only a calendar's promise ("pending"): it is not signed, so anybody could have typed it, and it counts for
nothing here. It becomes a proof when it leads to a Bitcoin block AND that block's own header has been looked at.
"""

from __future__ import annotations

import io
import logging
import time
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Protocol

from app import history
from app.history import Seal, climb, leaf, root_from, sha

log = logging.getLogger("done-check")
WHERE = "pip install -r app/requirements-stamp.txt"
# A made-up block header must cost real mining. Blocks had a difficulty of about 1.5e14 in late 2025. If Bitcoin ever falls
# below this line, real blocks are refused here (loudly), and the number has to be lowered.
LEAST_WORK = 5e13
MAX_PROOF = 1 << 20
# A proof from a stranger may be made to keep a reader busy. An honest one has a few hundred steps and one block or promise for each calendar.
MOST_STEPS, MOST_ENDS, MOST_BLOCKS = 2000, 100, 20
DEEPEST = 160               # the library reads 256 steps in a row, and a row's own proof puts up to 90 more in front
RESEND = 86400              # a stamp that is in no block after this long is given to the calendars again
LEAST_WAIT = 60             # seconds between two rounds, whatever is set: the calendars are a free public service


class StampError(Exception):
    pass


class Stamper(Protocol):
    def stamp(self, seal: Seal) -> bytes:
        """Send the seal's fingerprint out; the new, still pending proof. StampError if nobody took it."""

    def upgrade(self, proof: bytes) -> bytes | None:
        """A more complete proof if there is one by now, else None."""


def library():
    try:
        import opentimestamps.calendar as calendar
        import opentimestamps.core.notary as notary
        import opentimestamps.core.op as op
        import opentimestamps.core.serialize as serialize
        import opentimestamps.core.timestamp as timestamp
    except ImportError as exc:
        raise StampError(f"proofs need the opentimestamps library: {WHERE} ({exc})") from None
    return calendar, notary, op, serialize, timestamp


# -- the real service --------------------------------------------------------------------------------------------------

class OpenTimestamps:
    def __init__(self, calendars=(), timeout: float = 20):
        self.lib = library()[0]
        self.calendars, self.timeout = tuple(calendars) or self.lib.DEFAULT_AGGREGATORS, timeout

    def stamp(self, seal: Seal) -> bytes:
        if type(seal) is not Seal:
            raise TypeError("only a Seal may leave this machine")
        digest, proof = sha(seal.written()), b""                    # 32 bytes: not even the four fields themselves
        for url in self.calendars:
            try:
                proof = add(proof, digest, self.lib.RemoteCalendar(url).submit(digest, timeout=self.timeout))
            except Exception as exc:                                # the library raises plain Exceptions
                log.warning("calendar %s did not take the stamp: %s", url, exc)
        if not proof:
            raise StampError("no calendar took the stamp")
        return proof

    def upgrade(self, proof: bytes) -> bytes | None:
        new = proof
        for at, uri in sorted({(node.msg, uri) for node, uri in waiting(read(proof))}):
            # The address comes out of a calendar's answer: ask only calendars we know, not wherever it points.
            if uri in self.calendars or uri in self.lib.DEFAULT_CALENDAR_WHITELIST:
                try:
                    new = add(new, at, self.lib.RemoteCalendar(uri).get_timestamp(at, timeout=self.timeout))
                except self.lib.CommitmentNotFoundError:
                    pass                                            # not in a block yet
                except Exception as exc:
                    log.warning("calendar %s gave no usable answer: %s", uri, exc)
        return new if new != proof else None


# -- the operator's side: what the app does every hour, and `python -m app stamp` does once --------------------------------------

def chase(store, stamper: Stamper, seal: Seal, proof: bytes, sent: float) -> None:
    """Complete one proof if a calendar can by now. If no block has it a day after it was sent, send the same seal again (then
    after two days, four, ...): a calendar may have lost it, and the rows of a batch can be proven to a team by its stamp only."""
    now, made = time.time(), history.moment(seal.ts)
    # After a week with a block, the other calendars' promises are not chased any longer.
    if waiting(read(proof)) and (not blocks(read(proof)) or now - made < 7 * 86400):
        if better := stamper.upgrade(proof):
            proof = better
            store.keep_stamp(seal, proof, sent_now=False)
    if not blocks(read(proof)) and not 0 <= now - sent < max(RESEND, sent - made):
        digest = sha(seal.written())
        store.keep_stamp(seal, add(proof, digest, read(stamper.stamp(seal), seal.written())))


def stamp_round(store, stamper: Stamper, folder, every: float = 0) -> list[str]:
    """Complete the waiting proofs, stamp the rows written since the last stamp if that is `every` seconds ago, and copy all
    stamps to the folder. Returns what went wrong, in words. Only the "shared" book is ever stamped."""
    problems, stamps, sent = [], store.stamps(), store.sent()
    for seal, proof in stamps:
        try:
            chase(store, stamper, seal, proof, sent.get(seal.seq, 0))
        except Exception as exc:                    # one bad stamp must not keep the newer rows from getting theirs
            problems.append(f"the stamp for rows {seal.first} to {seal.seq} could not be completed: {exc}")
    last = stamps[-1][0] if stamps else None
    age = time.time() - history.moment(last.ts) if last else every
    if age < 0:
        problems.append(f"the last stamp is dated {last.ts}, which is still to come: the machine's clock is or was wrong. Rows dated by it "
                        "will be called FAULTY by the checker")
    if not 0 <= age < every:                        # a date still to come must not hold up the next stamp
        rows = store.rows("shared", last.seq + 1 if last else 1)
        try:
            if rows:
                seal = history.seal(rows)
                store.keep_stamp(seal, stamper.stamp(seal))     # not saved before it is out: a failed try leaves no trace
        except StampError as exc:
            problems.append(f"{len(rows)} rows are still without a stamp: {exc}")
    problems += [f"{name} is a stamp of a history this database does not have, and was left as it is: has an old database been put back?"
                 for name in store.save_stamps(folder)]
    return problems


def loop(store, stamper: Stamper, folder, every: float, stop) -> None:
    while not stop.is_set():
        try:
            for problem in stamp_round(store, stamper, folder, every):
                log.error("sealed history: %s", problem)
        except Exception:                           # checking goes on; the next round tries again
            log.exception("sealed history: this round of stamping failed")
        stop.wait(max(LEAST_WAIT, min(every, 3600)))


# -- reading and writing proofs -------------------------------------------------------------------------------------------

def write(stamp) -> bytes:
    _, _, op, serialize, timestamp = library()
    out = serialize.BytesSerializationContext()
    timestamp.DetachedTimestampFile(op.OpSHA256(), stamp).serialize(out)
    return out.getbytes()


def read(proof: bytes, of: bytes | None = None):
    """The proof as the library's Timestamp; ValueError if it is damaged, or is about other bytes than `of`."""
    _, _, op, serialize, timestamp = library()
    try:
        if len(proof) > MAX_PROOF:
            raise ValueError("too long")
        file = timestamp.DetachedTimestampFile.deserialize(serialize.StreamDeserializationContext(io.BytesIO(proof)))
        measure(file.timestamp)
    except Exception as exc:
        raise ValueError(f"not a readable .ots proof ({type(exc).__name__})") from None
    if file.file_hash_op != op.OpSHA256() or (of is not None and file.file_digest != sha(of)):
        raise ValueError("the proof is about something else")
    return file.timestamp


def measure(stamp) -> None:
    """ValueError if the proof has more in it than any honest one."""
    left, steps, ends, named = [stamp], 0, 0, 0
    while left:
        node = left.pop()
        left += node.ops.values()
        steps, ends = steps + 1, ends + len(node.attestations)
        named += sum(type(a).__name__ == "BitcoinBlockHeaderAttestation" for a in node.attestations)
        if steps > MOST_STEPS or ends > MOST_ENDS or named > MOST_BLOCKS:
            raise ValueError(f"more than {MOST_STEPS} steps, {MOST_ENDS} promises or {MOST_BLOCKS} blocks")


def depth(stamp) -> int:
    return 1 + max(map(depth, stamp.ops.values()), default=0)


def add(proof: bytes, at: bytes, answer) -> bytes:
    """The proof (or none yet) with a calendar's answer joined on at the step `at`. ValueError if the result could not be read
    again, also as part of a row's proof: two answers that are each short enough can be too long together."""
    whole = read(proof) if proof else library()[4].Timestamp(at)
    for node in [n for n in nodes(whole) if n.msg == at]:
        node.merge(answer)
    if depth(whole) > DEEPEST:
        raise ValueError(f"the proof would be more than {DEEPEST} steps long")
    new = write(whole)
    read(new)
    return new


def nodes(stamp):
    """Every step of the proof, except beyond a SHA-1: two different things can be made to share one."""
    yield stamp
    for op, after in stamp.ops.items():
        if type(op).__name__ != "OpSHA1":
            yield from nodes(after)


def blocks(stamp) -> list[tuple[bytes, int]]:
    """Which Bitcoin blocks the proof says it leads to: [(the block's Merkle root, its height)]."""
    return [(n.msg, a.height) for n in nodes(stamp) for a in n.attestations if type(a).__name__ == "BitcoinBlockHeaderAttestation"]


def waiting(stamp) -> list:
    """Calendars that promised a block and have not named one yet: [(step, address)]."""
    return [(n, a.uri) for n in list(nodes(stamp)) for a in n.attestations
            if type(a).__name__ == "PendingAttestation" and not blocks(n)]


# -- a proof for one row: from the row's own bytes through its batch to the stamp, as one .ots file ------------------------------

def row_proof(raw_row: bytes, beside: list[bytes], seal: Seal, proof: bytes, seq: int) -> bytes:
    _, _, op, _, timestamp = library()
    start = timestamp.Timestamp(sha(raw_row))
    at = start.ops.add(op.OpPrepend(b"\0")).ops.add(op.OpSHA256())
    for other, on_left in climb(seq - seal.first, seal.leaf_count, beside):
        at = at.ops.add(op.OpPrepend(b"\1" + other)) if on_left else \
            at.ops.add(op.OpAppend(other)).ops.add(op.OpPrepend(b"\1"))
        at = at.ops.add(op.OpSHA256())
    if at.msg.hex() != seal.root:
        raise ValueError("the rows do not lead to the batch's root")
    head, tail = seal.written().split(seal.root.encode())
    at = at.ops.add(op.OpHexlify()).ops.add(op.OpPrepend(head)).ops.add(op.OpAppend(tail)).ops.add(op.OpSHA256())
    at.merge(read(proof, seal.written()))
    return write(start)


def read_row_proof(raw_row: bytes, seq: int, proof: bytes):
    """(the batch's seal, the rest of the proof). Follows the one path row_proof makes and takes no other, so that the
    row is shown to be at ITS place in the batch, not just somewhere in it."""
    at, wrong = read(proof, raw_row), ValueError("the proof does not lead from this row to a batch")
    beside, extra = [], b""

    def step(kind: str):
        nonlocal at
        if len(at.ops) != 1 or at.attestations:
            raise wrong
        op, at = next(iter(at.ops.items()))
        if type(op).__name__ != kind:
            raise wrong
        return op[0] if len(op) else b""
    if step("OpPrepend") != b"\0":
        raise wrong
    step("OpSHA256")
    while True:
        kind = type(next(iter(at.ops), None)).__name__
        if kind == "OpHexlify":
            break
        if kind == "OpAppend":
            beside.append(step("OpAppend"))
            if step("OpPrepend") != b"\1":
                raise wrong
        else:
            extra = step("OpPrepend")
            if extra[:1] != b"\1":
                raise wrong
            beside.append(extra[1:])
        step("OpSHA256")
    step("OpHexlify"), step("OpPrepend"), step("OpAppend")
    seal = Seal.read(at.msg)
    step("OpSHA256")
    if not seal.first <= seq <= seal.seq or \
            root_from(leaf(raw_row), seq - seal.first, seal.leaf_count, beside).hex() != seal.root:
        raise ValueError(f"the proof does not place this row at number {seq} of its batch")
    return seal, at


# -- Bitcoin's side: a block header is 80 bytes, holds the block's Merkle root and time, and carries its own proof of work --------

def header_time(header: bytes, merkle_root: bytes, least_work: float) -> int:
    if len(header) != 80 or header[36:68] != merkle_root:
        raise ValueError("the proof does not match that Bitcoin block")
    bits = int.from_bytes(header[72:76], "little")
    target = (bits & 0x7FFFFF) << 8 * ((bits >> 24) - 3) if bits >> 24 > 3 else 0
    if int.from_bytes(sha(sha(header)), "little") > target or (0xFFFF << 208) / max(target, 1) < least_work:
        raise ValueError("that block header lacks the work of a real Bitcoin block")
    return int.from_bytes(header[68:72], "little")


class Headers:
    """Where block headers come from: a file with one header per line (160 hex digits, and the block's number behind it if it is known),
    or a block explorer with the Esplora interface. An explorer is told a block number and nothing else, only when the user names one, once for
    each question, and at most `most` times."""

    def __init__(self, file: str = "", explorer: str = "", timeout: float = 20, most: int = 1000):
        self.explorer, self.timeout, self.known, self.most = explorer.rstrip("/"), timeout, {}, most
        self.heights: dict[bytes, int] = {}             # a header does not hold its number: only somebody who has the chain can say it
        self.asked: dict[tuple[bytes, int], bytes | OSError] = {}
        if explorer and urllib.parse.urlparse(explorer).scheme not in ("http", "https"):
            raise ValueError("the explorer must be an http(s) address")
        header = b""
        for word in open(file).read().split() if file else []:
            if header and len(word) < 20:
                self.heights[header[36:68]] = int(word)
            else:
                header = bytes.fromhex(word)
                self.known[header[36:68]] = header

    def get(self, merkle_root: bytes, height: int) -> bytes | None:
        if merkle_root in self.heights or not self.explorer:
            return self.known.get(merkle_root)
        if (about := (merkle_root, height)) not in self.asked:
            try:
                if len(self.asked) >= self.most:
                    raise OSError(f"it was asked for {self.most} blocks already, and is not asked for more")
                self.asked[about] = self.fetch(merkle_root, height)
            except OSError as exc:
                self.asked[about] = exc
        if isinstance(got := self.asked[about], OSError):
            if merkle_root in self.known:               # only its number could not be looked up
                return self.known[merkle_root]
            raise got
        return got

    def fetch(self, merkle_root: bytes, height: int) -> bytes:
        name = self.ask(f"block-height/{int(height)}")
        try:
            header = bytes.fromhex(self.ask(f"block/{bytes.fromhex(name).hex()}/header"))
        except ValueError:
            raise OSError("it gave something that is not a block") from None
        if header[36:68] == merkle_root:
            self.known[merkle_root], self.heights[merkle_root] = header, int(height)
        return header

    def ask(self, what: str) -> str:
        with urllib.request.urlopen(f"{self.explorer}/{what}", timeout=self.timeout) as r:
            return r.read(1000).decode("ascii", "replace").strip()


@dataclass
class Standing:
    """What a proof is worth today. final: `time` is when the block was made. Everything else protects nothing yet."""
    kind: str                       # "final", "unchecked" (names a block nobody has looked at), "pending", "wrong"
    says: str
    time: float = 0


def standing(stamp, headers: Headers, least_work: float | None = None) -> Standing:
    good, trouble, unseen = [], [], []

    def some(texts: list[str]) -> str:
        return "; ".join(texts[:3]) + (f"; and {len(texts) - 3} more" if len(texts) > 3 else "")
    for merkle_root, height in blocks(stamp):
        try:
            header, number = headers.get(merkle_root, height), headers.heights.get(merkle_root)
            if number not in (None, height):
                trouble.append(f"block {height}: it leads to block {number}, not to that one")
            elif header is None:
                unseen.append(f"block {height}, whose Merkle root must be {merkle_root[::-1].hex()}")
            else:
                good.append((header_time(header, merkle_root, LEAST_WORK if least_work is None else least_work), number is None,
                             height, sha(sha(header))[::-1].hex()))
        except OSError as exc:
            unseen.append(f"block {height} (the explorer did not answer: {exc})")
        except ValueError as exc:
            trouble.append(f"block {height}: {exc}")
    if good:
        time, unsure, height, name = min(good)
        return Standing("final", f"the Bitcoin block {name} (its number was not looked up; the proof says {height})" if unsure
                        else f"Bitcoin block {height}, {name}", time)
    if trouble:
        return Standing("wrong", some(trouble))
    if unseen:
        return Standing("unchecked", "it names Bitcoin " + some(unseen))
    asked = sorted({uri for _, uri in waiting(stamp)})
    return Standing("pending", f"only promised so far, by {', '.join(asked[:5]) or 'nobody'}")
