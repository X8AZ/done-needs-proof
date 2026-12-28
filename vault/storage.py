"""Where locked files are kept. A place is a plug-in with four calls. Only LocalFolder is built.

The three others are descriptions with a price estimate. They hold no address, no key and no wallet, and every attempt to use one
fails with "not built". Names of outside services are used only to say what is meant; none of them is a partner of this project.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from vault.base import VaultError, write

PRICES_FROM = "research of 28 Dec 2026; prices move, look again before you decide"


class NotBuilt(VaultError):
    pass


@dataclass(frozen=True)
class Cost:
    low: float              # US dollars
    high: float
    per: str                # "once" or "month"
    why: str

    def __str__(self) -> str:
        def money(x: float) -> str:
            return f"${x:,.2f}" if x >= 0.1 else f"{x * 100:.2g} cents"
        amount = money(self.low) if self.low == self.high else f"{money(self.low)} to {money(self.high)}"
        return f"about {amount} {'a month' if self.per == 'month' else 'once'} ({self.why})" if self.high else f"nothing ({self.why})"


class Storage(Protocol):
    name: str
    built: bool
    can_delete: bool        # False: whatever is put there stays for good, so only the key can be destroyed

    def put(self, name: str, data: bytes) -> str:
        """Keep a LOCKED file; the address to get it back with."""

    def get(self, address: str) -> bytes: ...

    def delete(self, address: str) -> None: ...

    def estimate(self, size: int, files: int = 1) -> Cost: ...


class LocalFolder:
    name, built, can_delete = "folder on this machine", True, True

    def __init__(self, folder: str | Path):
        self.folder = Path(folder)

    def place(self, address: str) -> Path:
        if not re.fullmatch(r"[A-Za-z0-9_-]+(?:/[A-Za-z0-9_-]+)*\.age", address):
            raise VaultError("not an address in this storage")
        return self.folder / address

    def put(self, name: str, data: bytes) -> str:
        if not data.startswith(b"age-encryption.org/v1\n"):
            raise VaultError("only locked files are put in storage")
        write(self.place(name), data)
        return name

    def get(self, address: str) -> bytes:
        try:
            return self.place(address).read_bytes()
        except OSError:
            raise VaultError(f"{address} is missing from the storage") from None

    def delete(self, address: str) -> None:
        self.place(address).unlink(missing_ok=True)

    def estimate(self, size: int, files: int = 1) -> Cost:
        return Cost(0, 0, "month", "your own disk")


class Planned:
    """A place that is NOT BUILT. It can say what it would cost and nothing else."""

    name, built, can_delete, about = "", False, False, ""

    def refuse(self, *_):
        raise NotBuilt(f"{self.name}: not built. Nothing was sent. Only the price estimate works.")

    put = get = delete = refuse

    def estimate(self, size: int, files: int = 1) -> Cost:
        raise NotImplementedError


class Walrus(Planned):
    name, can_delete = "Walrus", True
    about = "Rented by time: it lapses when nobody pays. Many small files are dear, so a session would be stored as one file."

    def estimate(self, size: int, files: int = 1) -> Cost:
        month = (4.5 * size / 1e9 + 0.064 * files) * 0.023
        return Cost(month, month, "month", "$0.023 per GB a month on the stored size: 4.5 times the file plus about 64 MB for each file")


class Arweave(Planned):
    name = "Arweave"
    about = "Paid once and permanent. It can never be deleted: only destroying the key makes a session unreadable, and only while the lock holds."

    def estimate(self, size: int, files: int = 1) -> Cost:
        return Cost(58 * size / 2**30, 92 * size / 2**30, "once", "$58 to $92 per GiB, moves with the token")


class Zcash(Planned):
    name = "Zcash"
    about = ("Permanent, in 512-byte notes; the dearest by far. Its own note encryption is not post-quantum, so only an already locked file "
             "should ever go there.")

    def estimate(self, size: int, files: int = 1) -> Cost:
        notes = max(2, -(-size // 512))
        return Cost(notes * 1000 / 1e8 * 800, notes * 5000 / 1e8 * 800, "once",
                    f"{notes:,} notes; fee 5,000 zat each now, 1,000 proposed; at $800 per ZEC")


PLANNED = (Walrus(), Arweave(), Zcash())


def prices(size: int, files: int = 1) -> str:
    lines = [f"{size / 1e6:.2f} MB of locked files would cost:", f"  Local folder: {LocalFolder('.').estimate(size, files)}"]
    lines += [f"  {p.name} [NOT BUILT]: {p.estimate(size)}. {p.about}" for p in PLANNED]
    return "\n".join([*lines, f"Estimates only, from {PRICES_FROM}. Personal data does not belong on a public chain, locked or not."])
