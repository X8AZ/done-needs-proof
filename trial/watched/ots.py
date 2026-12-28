"""Reads an OpenTimestamps proof file, without network. Used to refuse a stamp that did not really happen.

A proof is accepted here if it is whole, was made for exactly this file, and holds what a calendar server or the
Bitcoin blockchain gives back. That shows the service answered for this fingerprint. It does NOT show that the ledger
holds it already: that takes hours, and only `seal confirm` (the real verify command) can tell.
"""
from __future__ import annotations

import hashlib

MAGIC = b"\x00OpenTimestamps\x00\x00Proof\x00\xbf\x89\xe2\xe8\x84\xe8\x92\x94\x01\x08"      # version 1, a SHA-256 file hash
WITH_ARGUMENT, WITHOUT = {0xF0, 0xF1}, {0x02, 0x03, 0x08, 0x67, 0xF2, 0xF3}                  # append, prepend; hashes, reverse, hexlify
CALENDAR, BITCOIN = bytes.fromhex("83dfe30d2ef90c8e"), bytes.fromhex("0588960d73d71901")
NAMES = {CALENDAR: "calendar", BITCOIN: "bitcoin"}


def read(proof: bytes) -> tuple[str, list[str]]:
    """(sha256 of the file it was made for, what vouches for it). ValueError if it is not a whole proof."""
    if not proof.startswith(MAGIC):
        raise ValueError("not an OpenTimestamps proof")
    at, found = len(MAGIC), []

    def take(n: int) -> bytes:
        nonlocal at
        if n < 0 or at + n > len(proof):
            raise ValueError("the proof is cut short")
        at += n
        return proof[at - n:at]

    def block() -> bytes:
        size = shift = 0
        while True:
            b = take(1)[0]
            size |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return take(size)

    digest = take(32).hex()
    branches = 1                              # a fork byte says: one branch here, and at least one more after it
    while branches:
        tag = take(1)[0]
        if tag == 0xFF:
            branches += 1
        elif tag == 0x00:
            kind = take(8)
            block()
            found.append(NAMES.get(kind, "unknown"))
            branches -= 1
        elif tag in WITH_ARGUMENT:
            block()
        elif tag not in WITHOUT:
            raise ValueError("the proof holds an unknown step")
    if at != len(proof):
        raise ValueError("the proof has something after its end")
    return digest, found


def problem(proof: bytes, file: bytes) -> str:
    """Empty if the proof was made for this file and somebody outside vouches for it."""
    try:
        digest, found = read(proof)
    except ValueError as e:
        return str(e)
    if digest != hashlib.sha256(file).hexdigest():
        return "the proof was made for another file"
    return "" if set(found) & {"calendar", "bitcoin"} else "no calendar and no block vouches for the proof"
