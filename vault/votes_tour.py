"""python3 -m vault vote tour: one blind vote from beginning to end, with five made-up judges, in a folder that is deleted at the end.

Nobody here is a real model: the votes are written below. The outside stamp is practice, a stand-in on this machine (app/tests/fake_calendar.py)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from app.stamp import OpenTimestamps, library
from vault.base import VaultError, now
from vault.memory import Memory, ssh_keygen
from vault.seals import Carried, SealedHistory
from vault.sessions import Vault
from vault.tour import show
from vault.votes import DRILL, DRILL_ONLY, UNCOUNTED, Votes, check_file, out_of_envelope, thing_of

ANN = "The totals are right on all twelve files, but a negative amount is rounded the wrong way, and no test looks at that."
VOTES = {
    "ann": {"answer": "not ready", "reasons": ANN, "vendor": "Example One", "model": "made-up-large", "version": "3"},
    "bob": {"answer": "ready", "reasons": "Looks fine to me.", "vendor": "Example Two", "model": "invented-pro", "version": "1.5"},
    "carol": {"answer": "ready", "reasons": "Every test passes and the change is small enough to read in full.", "vendor": "Example Three", "model": "pretend-mini", "version": "7"},
    "dave": {"answer": "ready", "reasons": "I ran the tests twice and compared the output with last month's file.", "vendor": "Example Three", "model": "Pretend Mini", "version": "7"},
}


def tour() -> int:
    library()                                               # says what to install, before anything is made
    os.environ["no_proxy"] = os.environ["NO_PROXY"] = "127.0.0.1"        # the stand-in is on this machine: do not ask a proxy for it
    from app.tests.fake_calendar import FakeCalendar
    begun = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="done-vault-votes-") as t:
        calendar = FakeCalendar()
        try:
            held = walk(Path(t), calendar)
        finally:
            calendar.http.shutdown()
    print(f"\nThat took {time.monotonic() - begun:.0f} seconds. The judges are made up, everything was in a folder that is deleted now, and nothing left this machine.")
    if not held:
        print("SOMETHING DID NOT WORK AS IT SHOULD: look for a step above that does not say what its title says.")
    return 0 if held else 1


def walk(here: Path, calendar) -> bool:
    practice, held = {"explorer": calendar.url, "least_work": 0}, []         # the stand-in's blocks have next to no work in them; real ones must have it
    vault = Vault(here / "vault", SealedHistory(here / "vault/history", **practice))
    vault.init(here / "recovery.key")
    votes, names = Votes(vault), [*VOTES, "mallory"]
    for name in names:
        subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(here / name)], check=True)
    (here / "totals.py").write_text("def total(rows):\n    return round(sum(rows), 2)\n")
    deadline = (datetime.now(timezone.utc) + timedelta(seconds=25)).strftime("%Y-%m-%dT%H:%M:%SZ")
    votes.new("Is totals.py ready to be released?", thing_of(here / "totals.py"), ["ready", "not ready"], [(n, here / f"{n}.pub") for n in names], "olga", deadline)
    show("1. Olga opens a ballot for five judges   python3 -m vault vote new \"...\" --thing totals.py --answer ready --answer \"not ready\" --judge ann=ann.pub ...",
         votes.show(1)[0])

    kept = {name: votes.cast(1, name, here / name, vote)[0] for name, vote in VOTES.items()}
    votes.receive(1, "mallory", here / "mallory")               # her tool signs a receipt before it shows her anything
    text = votes.show(1, judge="mallory")[0]
    held.append(not any(v["reasons"] in text or v["model"] in text for v in VOTES.values()))
    show("2. Four judges lock their votes   python3 -m vault vote cast 1 --judge ann --key ann --from ann.json", "What Mallory sees now:", *text.split("\n")[5:])

    said = []
    try:
        out_of_envelope(kept["ann"].body["envelope"], here / "mallory")
        held.append(False)
    except VaultError as exc:
        said.append(f"She tries to open Ann's envelope with her own key: {str(exc).replace(str(here) + '/', '')}")
    shutil.copytree(here / "vault", here / "copy")
    copied = Votes(Vault(here / "copy", SealedHistory(here / "copy/history", **practice)))
    chain = copied.chain(1)
    chain.add(Memory(here / "copy", None).sign(chain.draft("lock", {**kept["ann"].body, "judge": "mallory"}), here / "mallory"))
    copied.give(1, here / "copied.json")                        # any command that writes also writes the incident down
    lock = next(x for x in copied.look(1)[2].locks if x.judge == "mallory")
    held.append(lock.void == "copied" and lock.incident is not None)
    show("3. Mallory has not looked at the file and tries to copy", *said,
         "With a program of her own she locks a copy of Ann's locked vote under her own name (done here in a copy of the vault). It is void, and an incident is sealed:", str(lock.incident.body),
         "And had nobody looked: Ann's name is part of the fingerprint of Ann's vote, so Mallory could never have opened it.")

    while now() < deadline:
        time.sleep(0.5)
    closed = votes.close(1)
    vault.sealer.prepare()
    vault.sealer.send(OpenTimestamps([calendar.url]))
    calendar.mine()
    show("4. The deadline passes. Olga closes the ballot and has it stamped BEFORE anything is opened (PRACTICE: a stand-in on this machine, not a public stamp)",
         f"Line to keep: {closed.n}:{closed.mark}", *vault.sealer.send(OpenTimestamps([calendar.url])))
    time.sleep(2)                                               # a real opening comes hours after the stamp. This one comes too soon for it, so here the kept line has to do

    for name in ("ann", "carol", "dave"):                       # each with its own command, as three different people would do it
        votes.open(1, [here / name])
    _, said = votes.cast(1, "mallory", here / "mallory", {"answer": "not ready", "vendor": "Example Four", "model": "faked-ultra", "version": "2", "reasons":
                                                          "The totals are right on all twelve files, but a negative amount is rounded the wrong way, and I see no test for that."})
    votes.open(1, [here / "mallory"])
    show("5. Ann, Carol and Dave open their votes. No opening comes from Bob. Now Mallory can read Ann's vote, and locks one with nearly the same words", *said)

    votes.give(1, here / "ballot.json")
    keys, reader = [here / f"{n}.pub" for n in names], Carried(**practice)
    text, found = check_file(here / "ballot.json", reader, keys, thing_of(here / "totals.py"), (closed.n, closed.mark))
    held += [found.code != 1, f"bob: {UNCOUNTED}: no opening in this copy" in text, f"mallory: {UNCOUNTED}: no vote" in text, "LATE" in text, "'ready': 2".replace("'", '"') in text,
             "'ready' 1, 'not ready' 1".replace("'", '"') in text, DRILL not in text, text.startswith(DRILL_ONLY + "there is no opening in this copy for the vote of bob"), "carol and dave report the same model" in text,
             "nearly the same words" in text]
    show("6. Somebody else gets one file and checks it   python3 -m vault vote check ballot.json --judge ann.pub ... --thing totals.py --seen LINE", text, found.text())

    text = check_file(here / "ballot.json", Carried(), keys)[0]
    held.append(text.startswith(DRILL))
    show("7. The same file, checked without the kept line and without looking at the stamp. Its first line now is", text.split("\n")[0])

    edited = json.loads((here / "ballot.json").read_bytes())
    edited["ballot"][-5]["record"] = edited["ballot"][-5]["record"].replace('"answer":"not ready"', '"answer":"ready"')
    (here / "ballot.json").write_text(json.dumps(edited))
    text, found = check_file(here / "ballot.json", reader, keys)
    held.append(found.code == 1 and "VOTED" not in text)
    show("8. Now the file is changed: Ann's opened vote becomes \"ready\". The same check again", text.split("\n")[-1], found.text())
    return all(held)

