#!/usr/bin/env python3
"""OpenTimestamps without an account, key, wallet or Bitcoin node. Standard library only.

    ots_public.py stamp FILE                 # sends a fingerprint to the public calendars, writes the receipt FILE.ots
    ots_public.py verify FILE PROOF          # exit 0 ONLY if a Bitcoin block confirms exactly this file
    ots_public.py verify FILE PROOF --save OUT   # also writes the completed proof (with the block's path) to OUT
    ots_public.py --self SHA256 ...          # refuse to work if this program is not the one with that sha256

The receipts are ordinary .ots files; the standard `ots` program reads them too.

What leaves the machine
  stamp:  32 bytes to each calendar: sha256(sha256(FILE) + 16 random bytes). Not the file, not its name, not even its plain hash.
  verify: to a calendar, the 32 bytes that calendar itself gave back at stamping; to the block explorer, a block number.

How verify can do without a node
  The proof is a chain of steps (append, prepend, sha256) from the file's hash to the Merkle root of a Bitcoin block. The steps are
  worked out here, on this machine. The block header (80 bytes) is fetched from a public block explorer by the block's number. It
  is accepted only if it holds exactly that Merkle root AND its own hash shows the work of a real Bitcoin block (LEAST_WORK). So the
  explorer is not believed on its word: to make verify say yes to a file that was not stamped, somebody would have to mine a
  block of real difficulty. What is taken on the explorer's word is only that this block is on the main chain at that number.

Exit codes of verify: 0 confirmed by a block; 2 pending (promised by a calendar, in no block yet) or nobody could be reached;
1 wrong (another file, damaged proof, a block that does not match).
"""
from __future__ import annotations

import hashlib
import os
import sys
import urllib.error
import urllib.request

MAGIC = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94\x01\x08"      # version 1, a SHA-256 file hash
PENDING, BITCOIN = bytes.fromhex("83dfe30d2ef90c8e"), bytes.fromhex("0588960d73d71901")
AGGREGATORS = ("https://a.pool.opentimestamps.org", "https://b.pool.opentimestamps.org", "https://a.pool.eternitywall.com",
               "https://ots.btc.catallaxy.com")
CALENDARS = ("https://alice.btc.calendar.opentimestamps.org", "https://bob.btc.calendar.opentimestamps.org",
             "https://finney.calendar.eternitywall.com", "https://btc.calendar.catallaxy.com")     # the only ones ever asked
EXPLORERS = ("https://blockstream.info/api",)                   # Esplora interface
LEAST_WORK = 5e13             # difficulty; real blocks had about 1.5e14 in late 2025. A made-up header must cost real mining
LEAST_ANSWERS = 2             # a stamp counts as sent if this many calendars took it
MAX_PROOF, MAX_STEPS, TIMEOUT = 1 << 20, 5000, 20
AGENT = "ots-public/1"


class Wrong(Exception):
    pass


def fetch(url: str, data: bytes | None = None, limit: int = 10_000) -> bytes:
    req = urllib.request.Request(url, data=data, headers={"Accept": "application/vnd.opentimestamps.v1", "User-Agent": AGENT,
                                                          "Content-Type": "application/x-www-form-urlencoded"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        body = r.read(limit + 1)
    if len(body) > limit:
        raise OSError("the answer is too long")
    return body


# ---- reading a proof ------------------------------------------------------------------------------------------

def walk(data: bytes, at: int, msg: bytes) -> tuple[list[tuple[bytes, bytes, bytes, bool]], int]:
    """The ends of the proof that starts at data[at:] for the message msg: [(message there, kind, payload, can be relied on)], and
    where the proof stops. Only append, prepend and sha256 are worked out; an end behind any other step is marked as not reliable."""
    ends, todo, steps = [], [(msg, True)], 0                    # todo: the branches still open, innermost last

    def take(n: int) -> bytes:
        nonlocal at
        if n < 0 or at + n > len(data):
            raise Wrong("the proof is cut short")
        at += n
        return data[at - n:at]

    def number() -> int:
        value = shift = 0
        while True:
            b = take(1)[0]
            value |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return value
            if shift > 63:
                raise Wrong("the proof holds a number that is too long")

    while todo:
        steps += 1
        if steps > MAX_STEPS:
            raise Wrong("the proof has more steps than any honest one")
        msg, sure = todo.pop()
        tag = take(1)[0]
        if tag == 0xFF:                                         # one branch here, and at least one more after it
            todo.append((msg, sure))
            tag = take(1)[0]
            if tag == 0xFF:
                raise Wrong("the proof holds an unknown step")
        if tag == 0x00:
            kind = take(8)
            ends.append((msg, kind, take(number()), sure))
            continue
        if tag in (0xF0, 0xF1):
            arg = take(number())
            if not arg or len(arg) > 4096 or len(msg) + len(arg) > 4096:
                raise Wrong("the proof holds a step that is too long")
            msg = msg + arg if tag == 0xF0 else arg + msg
        elif tag == 0x08:
            msg = hashlib.sha256(msg).digest()
        elif tag in (0x02, 0x03, 0x67, 0xF2, 0xF3):            # sha1, ripemd160, keccak256, reverse, hexlify: not followed
            sure = False
        else:
            raise Wrong("the proof holds an unknown step")
        todo.append((msg, sure))
    return ends, at


def read(proof: bytes) -> tuple[bytes, list]:
    """(the sha256 the proof was made for, its ends)."""
    if len(proof) > MAX_PROOF or not proof.startswith(MAGIC) or len(proof) < len(MAGIC) + 33:
        raise Wrong("not an OpenTimestamps proof for a SHA-256 file hash")
    digest = proof[len(MAGIC):len(MAGIC) + 32]
    ends, at = walk(proof, len(MAGIC) + 32, digest)
    if at != len(proof):
        raise Wrong("the proof has something after its end")
    return digest, ends


def varint(n: int) -> bytes:
    out = b""
    while True:
        out += bytes([n & 0x7F | (0x80 if n > 0x7F else 0)])
        n >>= 7
        if not n:
            return out


def number_in(payload: bytes) -> tuple[int, int]:
    value = shift = 0
    for i, b in enumerate(payload):
        value |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            return value, i + 1
    raise Wrong("the proof holds a number that is cut short")


# ---- stamp ----------------------------------------------------------------------------------------------------

def stamp(file: str) -> int:
    proof_path = file + ".ots"
    if os.path.exists(proof_path):
        print(f"{proof_path} exists already; it is not overwritten", file=sys.stderr)
        return 1
    with open(file, "rb") as fh:
        digest = hashlib.sha256(fh.read()).digest()
    nonce = os.urandom(16)
    sent = hashlib.sha256(digest + nonce).digest()              # the only thing that leaves the machine
    answers = []
    for url in AGGREGATORS:
        try:
            answer = fetch(f"{url}/digest", sent)
            ends, at = walk(answer, 0, sent)                    # whole, and a promise or a block at every end
            if at != len(answer) or not ends or any(kind not in (PENDING, BITCOIN) for _, kind, _, _ in ends):
                raise Wrong("not a receipt")
            answers.append(answer)
        except (OSError, Wrong, ValueError) as exc:
            print(f"{url} did not take the stamp: {exc}", file=sys.stderr)
    if len(answers) < LEAST_ANSWERS:
        print(f"only {len(answers)} calendars took the stamp; {LEAST_ANSWERS} are needed. Nothing was written", file=sys.stderr)
        return 1
    proof = MAGIC + digest + b"\xf0" + varint(len(nonce)) + nonce + b"\x08" + b"".join(b"\xff" + a for a in answers[:-1]) + answers[-1]
    if read(proof)[0] != digest:
        raise Wrong("the receipt could not be read again")
    tmp = f"{proof_path}.tmp-{os.getpid()}"
    with open(tmp, "wb") as fh:
        fh.write(proof)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, proof_path)
    print(f"sent to {len(answers)} calendars; receipt: {proof_path}")
    return 0


# ---- verify ---------------------------------------------------------------------------------------------------

def header_checks(header: bytes, merkle_root: bytes) -> str:
    """Empty if the 80 bytes are a block header with this Merkle root and the work of a real Bitcoin block."""
    if len(header) != 80 or header[36:68] != merkle_root:
        return "the block at that number has another Merkle root: the proof does not lead to it"
    bits = int.from_bytes(header[72:76], "little")
    target = (bits & 0x7FFFFF) << 8 * ((bits >> 24) - 3) if bits >> 24 > 3 else 0
    work = hashlib.sha256(hashlib.sha256(header).digest()).digest()
    if int.from_bytes(work, "little") > target or (0xFFFF << 208) / max(target, 1) < LEAST_WORK:
        return "that block header lacks the work of a real Bitcoin block"
    return ""


def block_header(height: int) -> bytes:
    """The header of the block with this number, as an explorer gives it. OSError if none answers."""
    last = OSError("no explorer")
    for url in EXPLORERS:
        try:
            name = fetch(f"{url}/block-height/{int(height)}", limit=200).decode("ascii").strip()
            header = bytes.fromhex(fetch(f"{url}/block/{bytes.fromhex(name).hex()}/header", limit=400).decode("ascii").strip())
            if hashlib.sha256(hashlib.sha256(header).digest()).digest()[::-1].hex() != name.lower():
                raise OSError("the explorer gave a header that is not that block's")
            return header
        except (OSError, ValueError) as exc:
            last = OSError(f"{url}: {exc}")
    raise last


def verify(file: str, proof_path: str, save: str | None = None) -> int:
    with open(file, "rb") as fh:
        digest = hashlib.sha256(fh.read()).digest()
    with open(proof_path, "rb") as fh:
        proof = fh.read()
    try:
        made_for, ends = read(proof)
        if made_for != digest:
            raise Wrong("the proof was made for another file")
    except Wrong as exc:
        print(f"WRONG: {exc}")
        return 1
    found, pending, unreached, wrong, grown = [], [], [], [], {}
    for msg, kind, payload, sure in ends:
        if not sure:
            continue
        if kind == BITCOIN:
            found.append((msg, number_in(payload)[0]))
        elif kind == PENDING:
            try:
                size, used = number_in(payload)
                uri = payload[used:used + size].decode("ascii")
            except (Wrong, ValueError):
                continue
            if uri not in CALENDARS:                            # the address comes out of the proof: ask only calendars we know
                continue
            try:
                answer = fetch(f"{uri}/timestamp/{msg.hex()}")
                more, at = walk(answer, 0, msg)
                if at != len(answer):
                    raise Wrong("the calendar's answer has something after its end")
                blocks = [(m, number_in(p)[0]) for m, k, p, s in more if k == BITCOIN and s]
                found += blocks
                if blocks:
                    grown[(msg, payload)] = answer
                else:
                    pending.append(uri)
            except urllib.error.HTTPError as exc:
                (pending if exc.code == 404 else unreached).append(uri)         # 404: the calendar has it in no block yet
            except (OSError, Wrong) as exc:
                unreached.append(f"{uri} ({exc})")
    good = []
    for merkle_root, height in sorted(set(found), key=lambda x: x[1]):
        try:
            header = block_header(height)
        except OSError as exc:
            unreached.append(f"block {height} ({exc})")
            continue
        if why := header_checks(header, merkle_root):
            wrong.append(f"block {height}: {why}")
        else:
            good.append((height, int.from_bytes(header[68:72], "little"), hashlib.sha256(hashlib.sha256(header).digest()).digest()[::-1].hex()))
    if good:
        height, when, name = good[0]
        print(f"CONFIRMED: sha256 {digest.hex()} is in Bitcoin block {height} ({name}), block time {when} (seconds since 1970, UTC)")
        if save:
            try:
                write_complete(proof, grown, save)
            except (OSError, Wrong) as exc:
                print(f"the completed proof was not saved: {exc}", file=sys.stderr)
        return 0
    if wrong:
        print("WRONG: " + "; ".join(wrong))
        return 1
    print("PENDING: in no Bitcoin block yet" + (f"; promised by {', '.join(sorted(set(pending)))}" if pending else "")
          + (f"; not reached: {', '.join(unreached)}" if unreached else ""))
    return 2


def write_complete(proof: bytes, grown: dict, out: str) -> None:
    """The proof with what the calendars added: each promise that was kept is followed by the path to its block."""
    for (msg, payload), answer in grown.items():
        promise = b"\x00" + PENDING + varint(len(payload)) + payload
        at = proof.find(promise)
        if proof.count(promise) == 1 and proof[at - 1:at] != b"\xff":      # the promise stays as one branch, the block's path is another.
            proof = proof.replace(promise, b"\xff" + promise + answer)      # (a promise that has a branch beside it already is left as it is)
    made_for, ends = read(proof)
    if not any(kind == BITCOIN for _, kind, _, _ in ends):
        raise Wrong("the completed proof could not be read again")
    with open(out, "wb") as fh:
        fh.write(proof)


def main(argv: list[str]) -> int:
    if argv[:1] == ["--self"] and len(argv) > 1:
        with open(os.path.abspath(__file__), "rb") as fh:
            if hashlib.sha256(fh.read()).hexdigest() != argv[1]:
                print("this is not the stamp program that was fixed (--self)", file=sys.stderr)
                return 3
        argv = argv[2:]
    try:
        if len(argv) == 2 and argv[0] == "stamp":
            return stamp(argv[1])
        if len(argv) in (3, 5) and argv[0] == "verify" and (len(argv) == 3 or argv[3] == "--save"):
            return verify(argv[1], argv[2], argv[4] if len(argv) == 5 else None)
    except (OSError, Wrong) as exc:
        print(f"failed: {exc}", file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
