"""Small things every part uses. Records are written down and fingerprinted the same way as in the sealed history of app/:
JSON with sorted keys and no spaces, SHA-256, a random salt in every record, and the fingerprint of the record before."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import shutil
import stat
import threading
import unicodedata
from datetime import datetime, timezone
from functools import wraps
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
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), "rb") as f:
        if not stat.S_ISREG(os.fstat(f.fileno()).st_mode):
            raise VaultError(f"{one_line(path, 300)} is not an ordinary file, and it was not read")
        data = b"".join(iter(lambda: f.read(1 << 20) if f.tell() <= most else b"", b""))    # as it comes: read(most) would take that much memory at once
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
    """One at a time, among all programs that use this path. Who has it may take it again, so a step that takes it can be part of a larger one.
    `reading`: nothing is written while it is held. Then it is no reason to stop if the lock itself cannot be written, as on a disk that is
    read-only, and no folder is made for it."""

    held = threading.local()

    def __init__(self, path: Path, reading: bool = False):
        self.path, self.reading = Path(path), reading

    def __enter__(self):
        self.key, mine = os.path.realpath(self.path), self.held.__dict__
        if self.key not in mine:
            if not self.reading:
                self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            try:
                file = open(self.path, "a")
            except OSError:
                if not self.reading:
                    raise
                file = None
            if file:
                fcntl.flock(file, fcntl.LOCK_EX)
            mine[self.key] = [0, file]
        mine[self.key][0] += 1
        return self

    def __exit__(self, *_):
        mine = self.held.__dict__
        mine[self.key][0] -= 1
        if not mine[self.key][0]:
            file = mine.pop(self.key)[1]
            if file:
                file.close()


def alone(f):
    """For a method that reads, decides and writes: nobody else reads or writes this vault in between. There is one lock for a whole vault, because
    sessions, claims and memory are sealed in one history and speak of each other."""
    @wraps(f)
    def step(self, *args, **kwargs):
        with self.lock():
            return f(self, *args, **kwargs)
    return step


def still(f):
    """For a method that only reads: nobody writes in between, so what it reads first and last fits together."""
    @wraps(f)
    def step(self, *args, **kwargs):
        with self.lock(reading=True):
            return f(self, *args, **kwargs)
    return step


# -- showing text --------------------------------------------------------------------------------------------------------------------------
# Everything that is shown goes through plain(), as the last step before the screen or the connector. Text from a file or a person is put on one
# line with one_line() before that, and into quotation marks with memory.quoted(). All three use visible(), so there is one list of signs.

BLANK = "\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0\U0001d159"       # letters and signs by their class, and nothing to see on a screen
HIDDEN = ("Cc", "Cf", "Cs", "Co", "Cn")
MAY_BE_THEIRS = re.compile('"|(?:CHANGED|DATE   |NOT YET|note   ) ')      # a line with a quotation, or a finding: it may name a file, and others choose names too
GOES_ON = "  | "                     # begins each further line of one that was broken


def visible(text: str) -> str:
    """The same text with nothing in it that a screen would obey, hide or show as a blank that is no space."""
    if text.isascii() and text.isprintable():
        return text
    out, above = [], 0
    for c in text:
        kind = unicodedata.category(c)
        if c in BLANK or c in "\n\r\t\v\f\x85" or kind in ("Zs", "Zl", "Zp"):
            c = " "
        elif kind in HIDDEN or c == "\u034f" or 0x180B <= ord(c) <= 0x180F or 0xFE00 <= ord(c) <= 0xFE0F or 0xE0000 <= ord(c) <= 0xE0FFF:
            continue
        above = above + 1 if kind in ("Mn", "Me") else 0
        if above < 5:                                       # a tower of accents would cover the lines above it
            out.append(c)
    return "".join(out)


def one_line(text: str, most: int) -> str:
    """Text from someone else, fit to be shown: one line, no control, invisible or blank-looking characters, not too long."""
    text = " ".join(visible(str(text)).split())
    return text if len(text) <= most else text[:most - 3] + "..."


def plain(text, always: bool = False) -> str:
    """The last step before a screen. Lines stay lines, with nothing hidden in them. A line with text of others in it (`always`: every line) is broken here, at the width of the
    screen (COLUMNS, or the terminal's own, or 80), and each further line begins with a mark. If the screen broke it, whoever wrote the text could
    choose what stands at the start of a line, and make it look like one of ours. Doing it twice changes nothing."""
    width = max(shutil.get_terminal_size((80, 24)).columns, 20) - 1
    return "\n".join(part for line in map(visible, str(text).split("\n")) for part in (broken(line, width) if always or MAY_BE_THEIRS.search(line) else [line]))


def broken(line: str, width: int) -> list[str]:
    out, at, room = [], 0, width
    while at < len(line) or not out:
        used, end = 0, at
        while end < len(line) and used + (size := 2 if unicodedata.east_asian_width(line[end]) in ("W", "F") else 1) <= room:
            used, end = used + size, end + 1
        if end < len(line) and (space := line.rfind(" ", at, end + 1)) > (at + end) // 2 and line[at:space].strip():
            end = space                                     # better between two words, if there is a place for that in the second half
        out.append(GOES_ON * bool(out) + line[at:end])
        at, room = end + (line[end:end + 1] == " "), width - len(GOES_ON)
    return out
