"""The sealed history's arithmetic: numbered rows, each holding the fingerprint of the one before, and a Merkle root over
a batch of them. Nothing here touches a database, a file or the network, so an outsider can read it in one sitting.

What it can show: a row has not changed since it was stamped. What it cannot show: that the row was true.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from dataclasses import asdict, dataclass
from datetime import datetime, timezone

FIRST = "0" * 64                                    # what row 1 names as the row before it
# "shared" rows may be covered by an outside stamp. "private" ones (a private repository whose team has not said yes)
# are numbered and chained the same way, but no value made from them ever leaves the machine.
BOOKS = ("shared", "private")
NOTE = "\n\nHistory: "                             # starts the paragraph a posted check ends with; not part of the evidence
ENDS = ("verdict", "failed try", "interrupted")     # how a started run can end; "not posted" may follow a verdict


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def moment(ts: str) -> float:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()


def canonical(thing) -> bytes:
    """The one way to write a value down, so that it has one fingerprint."""
    return json.dumps(thing, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


# -- rows --------------------------------------------------------------------------------------------------------------

def make_row(before: bytes | None, book: str, kind: str, body: dict, ts: str = "", salt: str = "") -> bytes:
    """The next row, as the exact bytes that are stored, fingerprinted and handed out. The random salt is there because a
    row is small: without it, its fingerprint could be matched by trying every likely row."""
    last = json.loads(before) if before else {"seq": 0}
    return canonical({"v": 1, "book": book, "seq": last["seq"] + 1, "ts": ts or now(), "kind": kind, "body": body,
                      "salt": salt or secrets.token_hex(32), "prev": sha(before).hex() if before else FIRST})


def read_row(raw: bytes) -> dict:
    """The row in these bytes; ValueError if they are not a row written in the one way."""
    try:
        row = json.loads(raw)
        same = canonical(row) == raw
    except (ValueError, RecursionError):
        raise ValueError("not a row of this history") from None
    if not same or not isinstance(row, dict) or set(row) != {"v", "book", "seq", "ts", "kind", "body", "salt", "prev"} \
            or row["v"] != 1 or type(row["seq"]) is not int or row["seq"] < 1 or not isinstance(row["body"], dict):
        raise ValueError("not a row of this history")
    moment(str(row["ts"]))
    if len(bytes.fromhex(str(row["salt"]))) != 32:
        raise ValueError("a row without a proper salt")
    return row


def salted(salt: str, what: str, data: bytes) -> str:
    """The fingerprint of something the row only points to: `what` is "evidence" or "log"."""
    return hmac.new(bytes.fromhex(salt), what.encode() + b"\0" + data, hashlib.sha256).hexdigest()


def evidence(conclusion: str, title: str, summary: str, text: str) -> bytes:
    """What the check reported, as bytes. The app keeps only the fingerprint; the report itself is the check on GitHub."""
    return canonical({"conclusion": conclusion, "title": title, "summary": summary, "text": text})


def log_fingerprint(file, salt: str) -> str:
    """What a team writes after `Session-Log:` in a commit message. Made on their machine; the log never leaves it."""
    h = hmac.new(bytes.fromhex(salt), digestmod=hashlib.sha256)
    while part := file.read(1 << 20):
        h.update(part)
    return h.hexdigest()


# -- batches: the Merkle tree of RFC 6962, where a leaf cannot pass for a branch and no row can be counted twice ----------

def leaf(raw_row: bytes) -> bytes:
    return sha(b"\0" + sha(raw_row))


def branch(left: bytes, right: bytes) -> bytes:
    return sha(b"\1" + left + right)


def split(n: int) -> int:
    """The largest power of two below n."""
    return 1 << (n - 1).bit_length() - 1


def root(leaves: list[bytes]) -> bytes:
    if len(leaves) == 1:
        return leaves[0]
    k = split(len(leaves))
    return branch(root(leaves[:k]), root(leaves[k:]))


def path(leaves: list[bytes], i: int) -> list[bytes]:
    """What must be known beside leaf i to work out the root, from the bottom up."""
    if len(leaves) == 1:
        return []
    k = split(len(leaves))
    return path(leaves[:k], i) + [root(leaves[k:])] if i < k else path(leaves[k:], i - k) + [root(leaves[:k])]


def climb(i: int, n: int, beside: list[bytes]) -> list[tuple[bytes, bool]]:
    """Every step from leaf i of n to the root, as (neighbour, whether it stands on the left)."""
    sides = []
    while n > 1:
        k = split(n)
        sides.append(i >= k)
        i, n = (i - k, n - k) if i >= k else (i, k)
    if len(sides) != len(beside):
        raise ValueError("this proof does not fit a batch of that size")
    return list(zip(beside, reversed(sides)))


def root_from(at: bytes, i: int, n: int, beside: list[bytes]) -> bytes:
    for other, on_left in climb(i, n, beside):
        at = branch(other, at) if on_left else branch(at, other)
    return at


@dataclass(frozen=True)
class Seal:
    """All that may ever be given to an outside stamping service. A batch is rows seq - leaf_count + 1 to seq."""
    seq: int
    ts: str
    root: str
    leaf_count: int

    def __post_init__(self):
        if type(self.seq) is not int or type(self.leaf_count) is not int or not 1 <= self.leaf_count <= self.seq \
                or not isinstance(self.root, str) or len(self.root) != 64:
            raise ValueError("not a seal")
        bytes.fromhex(self.root), moment(str(self.ts))

    @property
    def first(self) -> int:
        return self.seq - self.leaf_count + 1

    def written(self) -> bytes:
        return canonical(asdict(self))

    @classmethod
    def read(cls, raw: bytes) -> "Seal":
        try:
            seal = cls(**json.loads(raw))
        except (TypeError, ValueError, RecursionError):
            raise ValueError("not a seal") from None
        if seal.written() != raw:
            raise ValueError("not a seal")
        return seal


def seal(rows: list[bytes], ts: str = "") -> Seal:
    return Seal(read_row(rows[-1])["seq"], ts or now(), root([leaf(r) for r in rows]).hex(), len(rows))
