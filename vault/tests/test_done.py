"""A "done" as a record of its own: what is written, what a reader is told, and what happens to each way of cheating with it.

TABLE is the measured part of the README: five breakages, each made by three kinds of cheat and looked at with what somebody kept."""
import base64
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from unittest import mock

import pytest

from app import history, stamp
from app.store import Store
from vault import connector
from vault.base import VaultError, canonical, sha
from vault.done import NOT_TRUE, Claims, check_file, print_of
from vault.memory import ssh_keygen
from vault.seals import Carried, SealError, SealedHistory, bundle
from vault.sessions import Vault
from vault.tests.conftest import line
from vault.tests.test_sessions import cli

ROOT = Path(__file__).parents[2]
COMMIT = "4b825dc642cb6eb9a060e54bf8d69288fbee4904"


@pytest.fixture
def claims(vault, tmp_path):
    c = Claims(vault)
    for name in ("bob", "eve"):
        subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / name)], check=True)
    c.checkers.trust("bob", tmp_path / "bob.pub")
    c.keys = tmp_path
    return c


def a_session(vault, tmp_path, name, *texts):
    log = tmp_path / f"{name}.jsonl"
    s = ""
    for t in texts:
        with log.open("a") as f:
            f.write(line(t))
        s = s or vault.start(log)
        vault.add(s)
    return s, log


def older_claim(claims, text, **body):
    """A claim as the version before took it, or as somebody with a shell and this tool's own code can still make it."""
    words = {"salt": os.urandom(32).hex(), "text": text}
    claims.words_file(len(claims.chain.raws()) + 1).parent.mkdir(parents=True, exist_ok=True)
    claims.words_file(len(claims.chain.raws()) + 1).write_bytes(canonical(words))
    return claims.chain.append("done", {"words": print_of(words), "session": {}, "repository": "", "commit": "", "author": "ann", "replaces": 0, **body})


def stamped(vault, calendar, at=None):
    """Prepare, send, put into a block, complete."""
    stamper = stamp.OpenTimestamps([calendar.url])
    vault.sealer.prepare()
    vault.sealer.send(stamper)
    calendar.mine(at)
    vault.sealer.send(stamper)


def looking(vault, calendar, **more):
    """The same vault, opened by somebody who asks the block explorer."""
    return Vault(vault.folder, SealedHistory(vault.folder / "history", explorer=calendar.url, **more))


# -- what is written, and what is said ----------------------------------------------------------------------------------------------

def test_a_claim_is_a_record_with_everything_in_it(vault, claims, tmp_path):
    s, log = a_session(vault, tmp_path, "a", "one", "two")
    with log.open("a") as f:
        f.write(line("three"))
    r, _ = claims.seal("All tests pass: pytest -q", COMMIT, "ann", s, repository="o/shop")
    head = vault.head(s)
    assert r.body == {"words": print_of(claims.words(1)), "session": {"id": s, "record": head.n, "fingerprint": head.mark, "pieces": [1, 3]},
                      "repository": "o/shop", "commit": COMMIT, "author": "ann", "replaces": 0}
    assert b"All tests" not in claims.chain.file.read_bytes()                   # the record can be shown without the words
    with log.open("a") as f:
        f.write(line("four"))
    assert claims.seal("And the docs are done too", "", "ann", s)[0].body["session"]["pieces"] == [4, 4]       # from where the last claim ended
    text, found = claims.verify(1)
    assert found.code == 0 and "pieces 1 to 3 of its log" in text and "Verdict: NONE YET" in text and "Repository: o/shop. Commit: " + COMMIT in text
    assert NOT_TRUE in text and "no outside stamp" in text and "What the stamp proves" not in text


def test_what_is_refused_and_what_is_warned_about(vault, claims, tmp_path):
    for bad in ({"claim": "short"}, {"commit": "main"}, {"repository": "https://me:hunter2hunter2@example.org/x"}, {"replaces": 1}, {"session": "nosuch"}):
        with pytest.raises(VaultError):
            claims.seal(**{"claim": "A claim that is fine", "commit": "", "author": "ann", **bad})
    assert not claims.chain.raws()
    (tmp_path / "e.txt").write_text("")
    assert "covers no log" in " ".join(claims.seal("Done with an empty log", "", "ann", vault.start(tmp_path / "e.txt"))[1])
    s, _ = a_session(vault, tmp_path, "a", "one")
    vault.close(s)
    assert "was closed before this claim" in " ".join(claims.seal("Done after the end", "", "ann", s)[1])


def test_no_verdict_a_failed_one_and_a_passed_one_are_told_apart(vault, claims, tmp_path):
    for i in range(4):
        claims.seal(f"Part {i} of the work is done", COMMIT, "ann")
    claims.judge(2, "passed", "bob", tmp_path / "bob", "ran it")
    claims.judge(3, "failed", "bob", tmp_path / "bob", "ran it")
    claims.judge(4, "passed", "bob", tmp_path / "bob", "ran it")
    claims.judge(4, "failed", "bob", tmp_path / "bob", "looked again")          # a checker's last word counts
    states = re.findall(r"^ +(\d+)  verdict (NONE YET|PASSED|FAILED)", cli(vault, "claim", "list"), re.M)
    assert states == [("1", "NONE YET"), ("2", "PASSED"), ("3", "FAILED"), ("4", "FAILED")]
    assert "Verdict: PASSED" in claims.verify(2)[0] and "its checker's word" in claims.verify(2)[0] and "Verdict: FAILED" in claims.verify(3)[0]
    subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / "carol")], check=True)
    claims.checkers.trust("carol", tmp_path / "carol.pub")
    claims.judge(3, "passed", "carol", tmp_path / "carol", "ran it")
    assert "Verdict: FAILED" in claims.verify(3)[0]                             # one failure outweighs a pass of somebody else
    claims.checkers.distrust("bob")
    assert "Verdict: PASSED" in claims.verify(3)[0] and "does not count" in claims.verify(3)[0] and "Verdict: NONE YET" in claims.verify(2)[0]


def test_who_may_give_a_verdict(vault, claims, tmp_path):
    claims.seal("The work is done now", COMMIT, "ann")
    claims.checkers.trust("ann", tmp_path / "eve.pub")
    for who, key, why in (("ann", "eve", "somebody else"), ("mallory", "eve", "not a trusted checker"), ("bob", "eve", "not the key")):
        with pytest.raises(VaultError, match=why):
            claims.judge(1, "passed", who, tmp_path / key, "ran it")
    text, found = claims.verify(1)
    assert "Verdict: NONE YET" in text and "does not count: record 2" in text and found.code == 0


def test_a_row_of_the_app_as_evidence_has_to_fit_the_claim(vault, claims, tmp_path):
    older_claim(claims, "The work is done now", commit=COMMIT[:12])             # sealed by the version that took a short id
    store = Store(tmp_path / "app")
    row = tmp_path / "row.json"

    def app_row(head, conclusion):
        store.accept(os.urandom(4).hex(), os.urandom(4), [(1, "o/shop", 1)])
        job = store.take()
        store.started(job, True, head=head, base="main")
        store.verdict(job, b"e", [], conclusion=conclusion)
        store.done(job)
        row.write_bytes(store.rows("shared")[-1])
    for head, conclusion, why in (("ab" * 20, "success", "names commit"), (COMMIT, "failure", "that row says failure")):
        app_row(head, conclusion)
        with pytest.raises(VaultError, match=why):
            claims.judge(1, "passed", "bob", tmp_path / "bob", "the app ran it", row)
    app_row(COMMIT, "success")
    claims.judge(1, "passed", "bob", tmp_path / "bob", "the app ran it", row)
    salt = (vault.folder / "done/evidence/000002").read_bytes()
    assert f'evidence "row.json", SHA-256 with a salt that the checker\'s side has: {sha(salt + row.read_bytes()).hex()}' in claims.verify(1)[0]


# -- the outside stamp: off, shown first, and then exactly what was shown ----------------------------------------------------------------------

def test_stamping_is_off_shown_first_and_sends_only_what_was_shown(vault, claims, calendar, monkeypatch):
    claims.seal("The work is done now", COMMIT, "ann")
    monkeypatch.setenv("DONE_VAULT_CALENDARS", calendar.url)
    shown = cli(vault, "stamp")
    assert "NOTHING WAS SENT" in shown and calendar.url in shown and not calendar.received
    for value in ("off", "on", "1", "yes"):
        monkeypatch.setenv("DONE_VAULT_STAMP", value)
        assert "stamping is off" in cli(vault, "stamp", "--send", ok=2)
    monkeypatch.setenv("DONE_VAULT_STAMP", "opentimestamps")
    cli(vault, "done", "Another one is done", "--author", "ann")                # neither this nor a look sends anything, also when it is on
    cli(vault, "claim", "verify", "1")
    assert not calendar.received
    assert "no stamps in" in cli(vault, "claim", "verify", "1", "--stamps", vault.folder, ok=2)
    out = cli(vault, "stamp", "--send")
    sent = [body for method, _, _, body in calendar.received if method == "POST"]
    assert [s.hex() for s in sent] == re.findall(r"^  ([0-9a-f]{64})$", shown, re.M) and len(sent[0]) == 32 and "only promised" in out
    assert "for rows 1 to 1" in out                                             # not the claim that came after the look
    assert "its outside stamp is only promised so far" in claims.verify(1)[0] and "no outside stamp" in claims.verify(2)[0]
    calendar.received.clear()
    cli(vault, "stamp", "--send")                                               # nothing new was shown, so only the waiting stamp is asked after
    assert not [1 for method, *_ in calendar.received if method == "POST"]


def test_a_prepared_stamp_that_no_longer_fits_is_not_sent(vault, claims, calendar):
    claims.seal("The work is done now", COMMIT, "ann")
    vault.sealer.prepare()
    other = history.seal([bytes(history.make_row(None, "shared", "sealed", {"fingerprint": "00" * 32, "history": "00" * 32}))])
    vault.sealer.prepared.write_bytes(other.written())
    with pytest.raises(SealError, match="cannot be used"):
        vault.sealer.send(stamp.OpenTimestamps([calendar.url]))
    assert not calendar.received
    calendar.down = True
    vault.sealer.prepare()
    with pytest.raises(SealError, match="still there"):
        vault.sealer.send(stamp.OpenTimestamps([calendar.url]))
    assert vault.sealer.prepared.exists() and not vault.sealer.stamps


def test_from_done_to_a_date_that_others_can_check(vault, claims, calendar, tmp_path):
    s, _ = a_session(vault, tmp_path, "a", "one", "two")
    claims.seal("The work is done now", COMMIT, "ann", s, repository="o/shop")
    claims.judge(1, "passed", "bob", tmp_path / "bob", "ran it")
    claims.give(1, tmp_path / "early.json")
    stamped(vault, calendar)
    text, found = claims.verify(1)
    assert "not looked at yet" in text and "What the stamp proves" not in text and found.code == 0      # nobody has looked at the block
    text, found = Claims(looking(vault, calendar)).verify(1)
    assert found.code == 0 and "Bitcoin block 0" in text and "What the stamp proves: this claim existed by that date" in text and NOT_TRUE in text
    calendar.received.clear()
    assert "What the stamp proves" in Claims(Vault(vault.folder)).verify(1)[0] and not calendar.received        # the header was kept: no need to ask again

    claims.give(1, tmp_path / "claim.json")
    vault.share(s, tmp_path / "shared")
    text, found = check_file(tmp_path / "claim.json", Carried(explorer=calendar.url, kept=[vault.sealer.copies]), [tmp_path / "bob.pub"], tmp_path / "shared")
    assert found.code == 0 and "What the stamp proves" in text and "Verdict: PASSED" in text and "could have been left out" in found.text()
    assert "the shared session is the one" in found.text() and "only one history" not in found.text()
    text, found = check_file(tmp_path / "claim.json", Carried(explorer=calendar.url))
    assert "Verdict: NONE YET" in text and "you did not say that you trust it" in text          # a stranger's checker is only a name
    text, found = check_file(tmp_path / "claim.json", Carried())
    assert found.code == 3 and "nobody" not in text.split("Date")[0].lower().replace("nobody else", "") and "What the stamp proves" not in text
    text, found = check_file(tmp_path / "early.json", Carried(explorer=calendar.url))
    assert found.code == 3 and "could have made it at any time" in found.text()
    out = subprocess.run([sys.executable, "-m", "app.verify", "history", "--data", str(vault.folder / "history"), "--explorer", calendar.url], cwd=ROOT,
                         capture_output=True, text=True)                        # the app's own checker reads the same history
    assert "CHANGED" not in out.stdout and "lacks the work" in out.stdout       # and refuses the stand-in's blocks, which cost nothing to make


def test_the_command_line_from_done_to_check(vault, tmp_path, claims):
    cli(vault, "done", "The work is done now", "--author", "ann", "--commit", COMMIT, "--repository", "o/shop")
    cli(vault, "claim", "verdict", "1", "--verdict", "failed", "--checker", "bob", "--key", tmp_path / "bob", "--how", "ran it, 2 tests fail")
    assert "Verdict: FAILED" in cli(vault, "claim", "verify", "1")
    cli(vault, "claim", "give", "1", tmp_path / "c.json")
    assert "Verdict: FAILED" in cli(vault, "claim", "check", tmp_path / "c.json", "--checker", tmp_path / "bob.pub", ok=3)
    assert "no claim 7" in cli(vault, "claim", "verify", "7", ok=2) and "no claim 2" in cli(vault, "claim", "verify", "2", ok=2)
    (tmp_path / "bad.json").write_text("{}")
    assert "not a claim file" in cli(vault, "claim", "check", tmp_path / "bad.json", ok=1)


def test_the_tour_works_and_says_that_its_stamp_is_practice(calendar):
    p = subprocess.run([sys.executable, "-m", "vault", "tour"], cwd=ROOT, capture_output=True, text=True, timeout=110)
    assert p.returncode == 0, p.stdout + p.stderr
    steps = p.stdout.split("\n== ")
    assert [s[0] for s in steps[1:]] == list("1234567") and "PRACTICE" in steps[4] and "blue-Lamp-42" not in p.stdout
    assert "RESULT   The same" in steps[5] and all("RESULT   NOT the same" in s for s in steps[6:]) and "a folder that is deleted now" in steps[7]
    assert int(re.search(r"That took (\d+) seconds", p.stdout)[1]) < 60


def test_the_connector_can_neither_stamp_nor_spend_nor_judge(vault, claims, monkeypatch):
    """The network guard of these tests fails this one if the connector, a program of its own, so much as tries."""
    pytest.importorskip("mcp")
    from vault.tests.test_connector import talk
    monkeypatch.setenv("DONE_VAULT_STAMP", "opentimestamps")
    tools, out = talk(vault, ("seal_done", {"claim": "The work is done now", "repository": "o/shop"}), ("verify_record", {"kind": "done", "id": "1"}))
    assert "no outside stamp" in out[0][1] and "Verdict: NONE YET" in out[1][1] and NOT_TRUE in out[1][1]
    assert not any(re.search("stamp|verdict|judge|wallet|key|pay|spend", t.name) or "stamp" in t.input_schema["properties"] for t in tools)
    used = {m for m in re.findall(r"^\s*(?:from|import) (\S+)", Path(connector.__file__).read_text(), re.M)}
    assert used == {"__future__", "re", "vault.base", "vault.done", "vault.memory", "vault.sessions", "mcp.server", "mcp.server.mcpserver.exceptions"}


# -- the breakages -----------------------------------------------------------------------------------------------------------------
# Who breaks it:   edit    changes the files of the claims, as a person with an editor would
#                  relink  also links the records up again and has them sealed anew; the old rows of the sealed history stay
#                  rebuild throws the sealed history and the verdicts that no longer fit away, seals everything anew and has it stamped today
# What is told:    CHANGED; DATE (the date is not supported); NO VERDICT (the claim holds, and the verdict is said not to count); missed (it looks honest)
# Columns:         edit; relink; rebuild with nothing kept by anyone; rebuild with a copy of the stamps kept elsewhere

BREAKAGES = ("edited after sealing", "dated back", "moved to another session", "verdict put on another claim", "deleted")
TABLE = {
    "edited after sealing": ("CHANGED", "CHANGED", "missed", "CHANGED"),
    "dated back": ("CHANGED", "CHANGED", "DATE", "CHANGED"),
    "moved to another session": ("CHANGED", "CHANGED", "missed", "CHANGED"),
    "verdict put on another claim": ("CHANGED", "CHANGED", "NO VERDICT", "CHANGED"),
    "deleted": ("CHANGED", "CHANGED", "missed", "CHANGED"),
}


def broken(claims, how: str, a: str, b: str) -> int:
    """Break claim 1 (or, for the verdict, move it from claim 1 to claim 2). Returns the claim to look at."""
    f = claims.chain.file
    rows = [json.loads(r) for r in f.read_bytes().splitlines()]                 # claim 1 with session a, claim 2 with session b, a verdict on 1
    if how == "edited after sealing":
        words = {**claims.words(1), "text": "Everything is done and all 99 tests pass"}
        claims.words_file(1).write_bytes(canonical(words))
        rows[0]["body"]["words"] = print_of(words)
    elif how == "dated back":
        rows[0]["ts"] = "2020-01-01T00:00:00Z"
    elif how == "moved to another session":
        rows[0]["body"]["session"] = rows[1]["body"]["session"]
    elif how == "verdict put on another claim":
        rows[2]["body"] |= {"claim": 2, "about": sha(canonical(rows[1])).hex(), **{k: rows[1]["body"][k] for k in ("words", "session", "repository", "commit", "author")}}
    else:
        del rows[0]
        claims.words_file(1).unlink()
        claims.words_file(2).rename(claims.words_file(1))
    f.write_bytes(b"".join(canonical(r) + b"\n" for r in rows))
    return 2 if "verdict" in how else 1


def relinked(claims, drop_verdicts=False) -> None:
    """Numbers, links, and what each verdict says about its claim, made to fit again. The signature is what cannot be made."""
    rows, before = [json.loads(r) for r in claims.chain.file.read_bytes().splitlines()], "0" * 64
    rows = [r for r in rows if r["kind"] == "done" or not drop_verdicts]
    marks, out = {}, b""
    for n, r in enumerate(rows, 1):
        if r["kind"] == "verdict" and marks:
            of = min(r["body"]["claim"], len(marks))
            r["body"] |= {"claim": of, "about": marks[of], **{k: rows[of - 1]["body"][k] for k in ("words", "session", "repository", "commit", "author")}}
        r |= {"n": n, "prev": before}
        out += canonical(r) + b"\n"
        before = marks[n] = sha(canonical(r)).hex()
    claims.chain.file.write_bytes(out)
    shutil.rmtree(claims.chain.folder / "proofs")


def told(claims, n: int) -> str:
    try:
        text, found = claims.verify(n)
    except VaultError as exc:
        return "CHANGED" if "CHANGED" in str(exc) else "missed"
    return "CHANGED" if found.changed else "DATE" if found.dates else "NO VERDICT" if "does not count" in text else "missed"


@pytest.fixture
def world(vault, claims, calendar, tmp_path):
    """Two sessions, a claim for each, a passed verdict on the first, everything stamped and in a block; a copy of the stamps kept elsewhere."""
    a, _ = a_session(vault, tmp_path, "a", "one", "two")
    b, _ = a_session(vault, tmp_path, "b", "three")
    claims.seal("The first half is done: pytest -q", COMMIT, "ann", a, repository="o/shop")
    claims.seal("The second half is done: pytest -q", "ab" * 20, "ann", b, repository="o/shop")
    claims.judge(1, "passed", "bob", tmp_path / "bob", "ran it")
    stamped(vault, calendar)
    shutil.copytree(vault.sealer.copies, tmp_path / "kept")
    claims.give(1, tmp_path / "claim.json")
    return a, b


def seen_by(vault, calendar, tmp_path, kept=False):
    return Claims(looking(vault, calendar, kept=[tmp_path / "kept"] if kept else ()))


def test_the_world_is_whole_before_it_is_broken(vault, world, calendar, tmp_path):
    c = seen_by(vault, calendar, tmp_path, kept=True)
    assert [c.verify(n)[1].code for n in (1, 2)] == [0, 0] and "Verdict: PASSED" in c.verify(1)[0] and "Verdict: NONE YET" in c.verify(2)[0]


@pytest.mark.parametrize("how", BREAKAGES)
def test_a_breakage_made_with_an_editor(vault, claims, world, calendar, tmp_path, how):
    n = broken(claims, how, *world)
    c = seen_by(vault, calendar, tmp_path)
    assert told(c, n) == TABLE[how][0]
    cli(vault, "claim", "verify", str(n), ok=1)
    cli(vault, "claim", "list", ok=1)
    with pytest.raises(VaultError, match="does not hold"):
        c.give(n, tmp_path / "x.json")


@pytest.mark.parametrize("how", BREAKAGES)
def test_a_breakage_linked_up_and_sealed_again(vault, claims, world, calendar, tmp_path, how):
    n = broken(claims, how, *world)
    relinked(claims)
    assert claims.chain.seal() == []
    c = seen_by(vault, calendar, tmp_path)
    assert told(c, n) == TABLE[how][1] and "more were sealed than" in c.chain.check()[1].text()
    assert told(seen_by(vault, calendar, tmp_path, kept=True), n) == TABLE[how][1]


@pytest.mark.parametrize("how", BREAKAGES)
def test_a_breakage_with_the_whole_history_built_anew(vault, claims, world, calendar, tmp_path, how):
    n = broken(claims, how, *world)
    relinked(claims, drop_verdicts="verdict" not in how)
    shutil.rmtree(vault.folder / "history")
    vault.sealer = claims.chain.sealer = fresh = SealedHistory(vault.folder / "history")
    chains = [*(vault.chain(s) for s in world), claims.chain]
    for chain in chains:
        chain.sealer = fresh
        shutil.rmtree(chain.folder / "proofs", ignore_errors=True)
        assert chain.seal() == []
    stamped(vault, calendar)
    assert told(seen_by(vault, calendar, tmp_path), n) == TABLE[how][2]
    assert told(seen_by(vault, calendar, tmp_path, kept=True), n) == TABLE[how][3]
    if how != "verdict put on another claim":           # and the reader's own file from before still stands, against the kept stamps
        assert check_file(tmp_path / "claim.json", Carried(explorer=calendar.url, kept=[tmp_path / "kept"]), [tmp_path / "bob.pub"])[1].code == 0
        assert check_file(tmp_path / "claim.json", Carried(explorer=calendar.url, kept=[vault.sealer.copies]))[1].code == 1


def test_the_readmes_table_is_this_one():
    rows = re.findall(r"^\| ([^|]+) \| (\w[\w ]*) \| (\w[\w ]*) \| (\w[\w ]*) \| (\w[\w ]*) \|$", (ROOT / "vault/README.md").read_text(), re.M)
    assert {name: tuple(cells) for name, *cells in rows if name in TABLE} == TABLE


def test_all_claims_thrown_away(vault, claims, world):
    shutil.rmtree(claims.chain.folder)
    with pytest.raises(VaultError, match="3 more were sealed than the 0"):
        Claims(vault).verify(1)
    assert Claims(vault).list()[1].code == 1
    claims.seal("A new first claim is done", "", "ann")                         # started over
    assert "CHANGED" in Claims(vault).verify(1)[1].text()


@pytest.mark.parametrize("change", ["words", "date", "session", "verdict", "stamp", "replaced", "garbage"])
def test_a_changed_claim_file_is_caught_by_the_reader(vault, claims, world, calendar, tmp_path, change):
    a, b = world
    claims.judge(2, "failed", "bob", tmp_path / "bob", "ran it")
    stamped(vault, calendar)
    claims.give(1, tmp_path / "one.json"), claims.give(2, tmp_path / "two.json")
    one, two = [json.loads((tmp_path / f"{x}.json").read_bytes()) for x in ("one", "two")]
    if change == "words":
        one["words"]["text"] = one["words"]["text"].replace("first", "whole")
    elif change == "date":
        one["claim"]["record"] = re.sub(r'"ts":"\d{4}', '"ts":"2020', one["claim"]["record"])
    elif change == "session":
        one["session"] = two["session"]
    elif change == "verdict":
        one["verdicts"], two["verdicts"] = two["verdicts"], one["verdicts"]
    elif change == "stamp":
        one["claim"]["proof"] = two["claim"]["proof"]
    elif change == "replaced":
        one["claim"] = two["claim"]
    else:
        one["claim"]["record"] = "[]"
    (tmp_path / "one.json").write_bytes(canonical(one))
    text, found = check_file(tmp_path / "one.json", Carried(explorer=calendar.url), [tmp_path / "bob.pub"])
    assert found.code == 1 and "What the stamp proves" not in text and "PASSED" not in text and "FAILED" not in text


def test_a_shared_session_that_is_not_the_claims_own(vault, claims, world, calendar, tmp_path):
    claims.give(2, tmp_path / "two.json")                                       # claim 2 names record 1 of its session; both sessions have a record 1
    for s, code in zip(world, (1, 0)):
        vault.share(s, tmp_path / s)
        found = check_file(tmp_path / "two.json", Carried(explorer=calendar.url), session=tmp_path / s)[1]
        assert found.code == code and ("not the one this claim was made with" in found.text()) == bool(code)


# These are properly linked and sealed, by somebody with a shell and this tool's own code. Only what they SAY does not fit together.

def test_a_claim_sealed_with_another_sessions_fingerprint(vault, claims, world):
    a, b = [r.body for r in claims.chain.records()[:2]]
    n = claims.chain.append("done", {**b, "session": {**a["session"], "id": b["session"]["id"], "record": 1}}).n
    assert "is not the one this claim was made with" in claims.verify(n)[1].text()
    with pytest.raises(VaultError, match="does not hold"):
        claims.give(n, "nowhere")


def test_a_claim_dated_before_the_log_it_covers(vault, claims, tmp_path):
    s, _ = a_session(vault, tmp_path, "a", "one")
    vault.close(s)
    with mock.patch("vault.chain.now", lambda: "2026-01-01T00:00:00Z"):
        claims.seal("Made before its own log was", "", "ann", s)
    claims.give(1, tmp_path / "c.json")
    for _, found in (claims.verify(1), check_file(tmp_path / "c.json", Carried())):
        assert found.code == 3 and "before the piece of the session that it names" in found.text()


def test_a_verdict_signed_by_a_real_checker_that_names_one_claim_and_means_another(vault, claims, world, tmp_path):
    one, two = claims.chain.records()[:2]
    good = claims.chain.records()[2].body
    for body in ({**good, "claim": 2}, {**good, "about": two.mark}, {**good, "claim": 2, "about": two.mark}):
        size = len(claims.chain.raws())
        claims.chain.add(claims.checkers.sign(claims.chain.draft("verdict", body), tmp_path / "bob"))
        text, found = claims.verify(2)
        assert f"the verdict in record {size + 1} does not belong to claim 2" in found.text() and "PASSED" not in text


def test_a_reader_is_not_fooled_by_a_verdict_under_a_trusted_checkers_name(vault, claims, tmp_path):
    claims.seal("The work is done now", COMMIT, "ann")
    claims.give(1, tmp_path / "c.json")
    claim = claims.chain.records()[0]
    body = {"claim": 1, "about": claim.mark, **{k: claim.body[k] for k in ("words", "session", "repository", "commit", "author")}, "verdict": "passed", "checker": "bob",
            "how": "ran it", "evidence": {}}
    fake = claims.chain.add(claims.checkers.sign(claims.chain.draft("verdict", body), tmp_path / "eve"))
    f = json.loads((tmp_path / "c.json").read_bytes())
    bob, eve = [(tmp_path / f"{x}.pub").read_text().split()[1] for x in ("bob", "eve")]
    for key, why in ((bob, "does not fit the key"), (eve, "did not say that you trust it"), ("junk", "does not fit the key")):
        f["verdicts"] = [{"record": fake.raw.decode(), "proof": claims.chain.proof(2).decode(), "key": key}]
        (tmp_path / "c.json").write_bytes(canonical(f))
        text, _ = check_file(tmp_path / "c.json", Carried(), [tmp_path / "bob.pub"])
        assert "Verdict: NONE YET" in text and why in text


def test_a_date_is_only_worth_what_supports_it(vault, claims, calendar, tmp_path):
    with mock.patch("vault.chain.now", lambda: "2026-01-01T00:00:00Z"), mock.patch.object(history, "now", lambda: "2026-01-01T00:00:00Z"):
        claims.seal("Made with a clock that was set back", "", "ann")           # the claim and its row agree on a false date
    assert claims.verify(1)[1].code == 0 and "only that machine's own word" in claims.verify(1)[1].text()
    stamped(vault, calendar)
    found = Claims(looking(vault, calendar)).verify(1)[1]
    assert found.code == 3 and "nothing outside shows that it was there before" in found.text()
    claims.seal("Made with the right clock", "", "ann")
    with mock.patch("vault.chain.now", lambda: "2026-01-02T00:00:00Z"), mock.patch.object(history, "now", lambda: "2026-01-02T00:00:00Z"):
        claims.seal("And the clock set back again", "", "ann")
    found = claims.verify(3)[1]
    assert "record 3 is dated 2026-01-02T00:00:00Z, before the one above it" in found.text() and "was sealed only on" in found.text()
    with mock.patch("vault.chain.now", lambda: "2099-01-01T00:00:00Z"):
        claims.seal("Dated in a year that is far off", "", "ann")
    assert "its date is false" in claims.verify(4)[1].text()


def test_an_odd_record_by_an_insider_gets_an_answer_and_no_crash(vault, claims, calendar, tmp_path):
    claims.seal("The work is done now", COMMIT, "ann")
    good = claims.chain.records()[0].body
    for body in ({}, {**good, "session": {"id": 1}}, {**good, "session": {"id": "x", "record": 0, "fingerprint": "", "pieces": ["a", 2]}}, {**good, "words": None}):
        n = claims.chain.append("done", body).n
        assert claims.verify(n)[1].code == 1
    claims.chain.append("verdict", {"claim": 1, "about": claims.chain.records()[0].mark, **good, "verdict": "passed", "checker": "bob", "how": [], "evidence": 3})
    assert claims.verify(1)[1].code == 1 and claims.list()[1].code == 1


def test_a_vault_without_the_stamp_library_still_seals_and_says_what_it_cannot_read(vault, claims, calendar, monkeypatch):
    claims.seal("The work is done now", COMMIT, "ann")
    stamped(vault, calendar)

    def missing():
        raise stamp.StampError(stamp.WHERE)
    monkeypatch.setattr(stamp, "library", missing)
    c = Claims(Vault(vault.folder))
    c.seal("Another one is done now", COMMIT, "ann")
    text, found = c.verify(1)
    assert found.code == 0 and "the library that reads it is missing" in text and "What the stamp proves" not in text


def test_a_proof_names_nothing_but_fingerprints(vault, claims, tmp_path):
    s, _ = a_session(vault, tmp_path, "a", "one")
    claims.seal("The work is done now", COMMIT, "ann", s, repository="o/shop")
    row = json.loads(json.loads(claims.chain.proof(1))["row"])
    assert set(row["body"]) == {"fingerprint", "history"} and base64.b64decode(json.loads(claims.chain.proof(1))["stamp"]) == b""
    data = b"".join(vault.sealer.rows) + bundle(vault.sealer.rows[0])
    assert not any(x.encode() in data for x in (s, "ann", "o/shop", COMMIT, "work"))
