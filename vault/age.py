"""The published age tools (https://age-encryption.org), called as programs. Every lock and key here is theirs, none is ours.

Keys are age's post-quantum hybrid kind (X25519 with ML-KEM-768), which needs age 1.3 or newer. Secret keys are given to age
through a pipe, never as an argument or a temporary file.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from vault.base import VaultError

NEED = (1, 3)
INSTALL = ("Get age 1.3 or newer, with age-keygen, from https://github.com/FiloSottile/age/releases, your package manager, or: "
           "go install filippo.io/age/cmd/...@v1.3.2\nIf it is not on the PATH, set DONE_VAULT_TOOLS to its folder.")
STANZA = b"-> mlkem768x25519 "


class AgeError(VaultError):
    pass


def version(program: str) -> tuple[int, ...]:
    try:
        text = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ()
    m = re.match(r"v?(\d+)\.(\d+)\.?(\d*)", text.strip())
    return tuple(int(x or 0) for x in m.groups()) if m else ()


@lru_cache
def program(name: str) -> str:
    """The first copy that is new enough; old copies on the PATH are passed over."""
    folder, seen = os.environ.get("DONE_VAULT_TOOLS"), []
    for place in [folder] if folder else [*os.get_exec_path(), str(Path.home() / "go/bin")]:
        path = shutil.which(name, path=place)
        if path:
            found = version(path)
            if found >= NEED:
                return path
            seen.append(f"{path} is {'.'.join(map(str, found)) or 'unreadable'}")
    raise AgeError(f"no {name} of version 1.3 or newer was found{' (' + '; '.join(seen) + ')' if seen else ''}.\n{INSTALL}")


def run(args: list[str], data: bytes = b"") -> bytes:
    p = subprocess.run(args, input=data, capture_output=True, timeout=600)
    if p.returncode:
        raise AgeError(p.stderr.decode("utf-8", "replace").split("\n")[0][:300] or "age failed")
    return p.stdout


@dataclass(frozen=True)
class Key:
    secret: str
    public: str


def is_public(text: str) -> bool:
    return bool(re.fullmatch(r"age1pq1[0-9a-z]{1900,2000}", text))


def new_key() -> Key:
    text = run([program("age-keygen"), "-pq"]).decode()
    secret, public = re.search(r"AGE-SECRET-KEY-PQ-1[0-9A-Z]+", text), re.search(r"age1pq1[0-9a-z]+", text)
    if not secret or not public or not is_public(public[0]):
        raise AgeError("age-keygen did not give a post-quantum key")
    return Key(secret[0], public[0])


def public_of(secret: str) -> str:
    public = run([program("age-keygen"), "-y"], secret.encode()).decode().strip()
    if not is_public(public):
        raise AgeError("this is not a post-quantum age key")
    return public


def lock(data: bytes, *publics: str) -> bytes:
    if not publics or not all(is_public(p) for p in publics):
        raise AgeError("only age post-quantum public keys (age1pq1...) are locked to")
    args = [program("age"), "--encrypt"]
    for p in publics:
        args += ["-r", p]
    locked = run(args, data)
    if locked.split(b"\n---", 1)[0].count(STANZA) != len(publics):
        raise AgeError("age did not make a post-quantum lock")
    return locked


SECRET = re.compile(r"AGE-SECRET-KEY-PQ-1[0-9A-Z]{40,200}")


def unlock(locked: bytes, secret: str) -> bytes:
    """AgeError if the key is another one, or a single byte of the file has changed. Only one key of our own kind is ever given to age: another line
    could make it start a program (AGE-PLUGIN-...), and a long text would not fit into the pipe."""
    if not SECRET.fullmatch(secret):
        raise AgeError("this is not one post-quantum age key (AGE-SECRET-KEY-PQ-1...)")
    read, write = os.pipe()                             # the key goes through this pipe, the file through standard input
    try:
        with os.fdopen(write, "wb") as w:               # an age key is about 80 bytes: it fits in the pipe's own buffer
            w.write(secret.encode() + b"\n")
        p = subprocess.run([program("age"), "--decrypt", "-i", f"/dev/fd/{read}"], input=locked, capture_output=True, timeout=600,
                           pass_fds=(read,))
    finally:
        os.close(read)
    if p.returncode:
        raise AgeError(p.stderr.decode("utf-8", "replace").split("\n")[0][:300] or "age failed")
    return p.stdout


def read_secret(path: str | os.PathLike) -> str:
    """The one secret key in an age identity file."""
    with open(path, "rb") as f:                             # a pipe is welcome here: a recovery key may come out of another program
        text = f.read(1 << 16).decode("utf-8", "replace")
    found = [line for line in text.splitlines() if SECRET.fullmatch(line)]
    if len(found) != 1:
        raise AgeError(f"{path} does not hold one post-quantum age key")
    return found[0]
