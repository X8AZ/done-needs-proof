"""python3 -m vault tour: the whole path once, on a made-up session, in a folder that is deleted at the end.

The outside stamp in it is practice: a stand-in for the stamp servers and for Bitcoin runs on this machine (app/tests/fake_calendar.py), so nothing
leaves it. Everything else is the same code as in a real vault.
"""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

from app.stamp import OpenTimestamps, library
from vault.base import plain
from vault.done import Claims, check_file
from vault.memory import ssh_keygen
from vault.seals import Carried, SealedHistory
from vault.sessions import Vault


def show(title: str, *text: str) -> None:
    print(plain(f"\n== {title}\n" + "\n".join("   " + line for t in text for line in t.split("\n"))), flush=True)


def tour() -> int:
    library()                                               # says what to install, before anything is made
    os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"        # the stand-in is on this machine: do not ask a proxy for it
    from app.tests.fake_calendar import FakeCalendar
    begun = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="done-vault-tour-") as t:
        here, calendar = Path(t), FakeCalendar()
        try:
            held = walk(here, calendar)
        finally:
            calendar.http.shutdown()
    print(f"\nThat took {time.monotonic() - begun:.0f} seconds. Everything was in a folder that is deleted now, and nothing left this machine.")
    if not held:
        print("SOMETHING DID NOT WORK AS IT SHOULD: look for a step above that does not say what its title says.")
    return 0 if held else 1


def walk(here: Path, calendar) -> bool:
    practice = {"explorer": calendar.url, "least_work": 0}          # the stand-in's blocks have next to no work in them; real ones must have it
    vault = Vault(here / "vault", SealedHistory(here / "vault/history", **practice))
    vault.init(here / "recovery.key")
    log = here / "log.txt"
    log.write_text("agent: I fix the rounding in totals.py\nDB_PASSWORD=blue-Lamp-42\nagent: pytest -q says 12 passed\n")
    session = vault.start(log)
    show("1. Lock a made-up session           python3 -m vault add log.txt", f"Session {session}", vault.add(session).text())

    claims = Claims(vault)
    claim, _ = claims.seal("The rounding in totals.py is fixed: pytest -q says 12 passed", "4b825dc642cb6eb9a060e54bf8d69288fbee4904", "my-agent", session,
                           repository="example/shop")
    show("2. The agent says \"done\", sealed before anyone checks   python3 -m vault done \"...\" --author my-agent --session ID", claims.verify(claim.n)[0])

    subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-f", str(here / "bob")], check=True)
    claims.checkers.trust("bob", here / "bob.pub")
    claims.judge(claim.n, "passed", "bob", here / "bob", "ran pytest -q on that commit")
    show("3. Somebody else checks it, and signs a verdict   python3 -m vault claim verdict 1 --verdict passed --checker bob --key KEY --how \"...\"",
         next(x for x in claims.verify(claim.n)[0].split("\n") if x.startswith("  passed")).strip())

    seal = vault.sealer.prepare()
    said = vault.sealer.send(OpenTimestamps([calendar.url]))
    calendar.mine()
    vault.sealer.send(OpenTimestamps([calendar.url]))
    show("4. Stamp it (PRACTICE: a stand-in on this machine, not a public stamp)   python3 -m vault stamp", "This is all that a stamp sends out, 32 bytes made from:",
         seal.written().decode(), said[0], "A real one takes some hours to get into a Bitcoin block. The stand-in made its own block at once.")

    claims.give(claim.n, here / "claim.json")
    reader = Carried(**practice)
    text, found = check_file(here / "claim.json", reader, [here / "bob.pub"])
    good = found.code
    show("5. A reader gets one file and checks it   python3 -m vault claim check claim.json --checker bob.pub --explorer URL", text, found.text())

    edited = json.loads((here / "claim.json").read_bytes())
    edited["words"]["text"] = edited["words"]["text"].replace("12 passed", "99 passed")
    (here / "claim.json").write_text(json.dumps(edited))
    text, found = check_file(here / "claim.json", reader, [here / "bob.pub"])
    show("6. Now the file is changed: 12 tests become 99. The same check again", text.split("\n")[1], found.text())
    caught = found.code

    records = vault.folder / "done/records.jsonl"
    records.write_bytes(records.read_bytes().replace(claim.ts[:4].encode() + b"-", b"2020-", 1))
    _, found = claims.verify(claim.n)
    show("7. And in the vault itself the claim is dated back to 2020   python3 -m vault claim verify 1", found.text())
    return (good, caught, found.code) == (0, 1, 1)
