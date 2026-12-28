"""Small things every part uses. Records are written down and fingerprinted the same way as in the sealed history of app/:
JSON with sorted keys and no spaces, SHA-256, a random salt in every record, and the fingerprint of the record before."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

FIRST = "0" * 64


class VaultError(Exception):
    """Something the user can read and act on."""


class Changed(VaultError):
    """The same, when the reason is that something is not what was sealed: exit code 1."""


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def canonical(thing) -> bytes:
    return json.dumps(thing, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def sha(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def write(path: Path, data: bytes, mode: int = 0o600) -> None:
    """All of it or nothing, also when the power goes."""
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    part = path.with_name(f".{path.name}.{os.getpid()}.part")
    fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(part, path)
    finally:
        part.unlink(missing_ok=True)


def read_some(path: str | Path, most: int) -> bytes:
    """A file that somebody else may have made: never read further than an honest one goes, and never wait for a pipe in a folder."""
    with open(path, "rb") as f:
        data = f.read(most + 1)
    if len(data) > most:
        raise VaultError(f"{one_line(path, 300)} is longer than {most:,} bytes: this tool does not write such a file, and it was not read")
    return data


def sync_folder(folder: Path) -> None:
    """Renames and deletions reach the disk only with their folder."""
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def append_line(path: Path, raw: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw + b"\n")
        f.flush()
        os.fsync(f.fileno())


class Busy:
    """One writer at a time."""

    def __init__(self, path: Path):
        self.path = path

    def __enter__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.file = open(self.path, "a")
        fcntl.flock(self.file, fcntl.LOCK_EX)
        return self

    def __exit__(self, *_):
        self.file.close()


def plain(text) -> str:
    """The last step before a terminal: lines stay lines, and nothing is left in them that a terminal would obey or hide."""
    return "\n".join("".join(c for c in line if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp")) for line in str(text).split("\n"))


BLANK = "\u115f\u1160\u2800\u3164\uffa0"       # letters and signs by their class, and nothing to see on a screen


def one_line(text: str, most: int) -> str:
    """Text from someone else, fit to be shown: one line, no control or invisible characters, not too long."""
    text = "".join(" " if c in "\n\r\t\v\f\x85\u2028\u2029" + BLANK else c for c in str(text))
    text = "".join(c for c in text if unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co", "Cn") and not 0xFE00 <= ord(c) <= 0xFE0F
                   and not 0xE0000 <= ord(c) <= 0xE0FFF)
    text = re.sub(r"\s+", " ", text).strip()
    return text if len(text) <= most else text[:most - 3] + "..."
