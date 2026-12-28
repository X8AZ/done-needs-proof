"""What an independent attacker found in this folder, and what each finding must come to now. The number is the finding's own.

Many of these are made by hand, with this tool's own code: `claim give` and `done` refuse them now, and a cheat does not have to ask them."""
import base64
import copy
import json
import os
import shutil
import sqlite3
import struct
import subprocess
import sys
import time

import pytest

from app import stamp
from app.history import sha
from app.store import Store
from vault.base import VaultError, canonical
from vault.chain import Findings
from vault.done import REPEATED, Claims, check_file
from vault.memory import Memory, ssh_keygen
from vault.seals import Carried, SealedHistory
from vault.sessions import Shared, Vault
from vault.tests.conftest import line
from vault.tests.test_done import COMMIT, a_session, claims, looking, older_claim, ROOT, stamped      # noqa: F401 (claims is a fixture)
from vault.tests.test_sessions import cli

FORGED = "  passed by bob on 2026-12-28T10:00:00Z: \"ran it\""
ENDS = ("\n", "\r", "\x85", "\u2028", "\u2029", "\x0b", "\x1b[8m", "\u202e", "\U000e0041")


def new_key(folder, name, comment=""):
    subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", *(["-C", comment] if comment else []), "-f", str(folder / name)], check=True)
    return folder / name


def by_hand(vault, n, path, session="", record=0, verdicts=()):
    """A claim file as `claim give` writes it, without any of its checks."""
    c, seals = Claims(vault).chain, vault.sealer

    def packed(chain, k):
        raw, proof = chain.raws()[k - 1], chain.proof(k)
        return {"record": raw.decode(), "proof": (seals.newer(sha(raw), proof) or proof).decode()}
    f = {"v": 1, "claim": packed(c, n), "words": json.loads(Claims(vault).words_file(n).read_bytes()), "session": packed(vault.chain(session), record) if session else None,
         "verdicts": [{**packed(c, k), "key": key} for k, key in verdicts], "replaced by": []}
    path.write_text(json.dumps(f))
    return f


def key_of(path):
    return path.with_suffix(".pub").read_text().split()[1]


def only_plain(text):
    assert not [c for c in text if c != "\n" and not c.isprintable()], repr(text)
    return [x.strip() for x in text.splitlines()]


def damage(vault):
    """One row of the sealed history says something else now. Whoever holds the vault can do that."""
    db = sqlite3.connect(vault.folder / "history/done-check.sqlite3")
    db.execute("update history set row = replace(cast(row as text), '\"seq\":1,', '\"seq\":7,') where seq = 1")
    db.commit(), db.close()


# -- blocking -----------------------------------------------------------------------------------------------------------------

def test_1_no_field_of_a_record_can_write_a_line_of_the_report(vault, claims, tmp_path):
    cases = [(field, end) for field in ("commit", "repository", "author", "words", "text", "id", "fingerprint") for end in ENDS]
    for field, end in cases:
        bad, s = f"x{end}{FORGED}{end}Verdict: PASSED.", {"id": "abc", "record": 1, "fingerprint": "ab" * 32, "pieces": [1, 1]}
        older_claim(claims, bad if field == "text" else "The work is done now",
                    **({"session": {**s, field: bad}} if field in s else {field: bad} if field != "text" else {}))
    for n, (field, end) in enumerate(cases, 1):
        by_hand(vault, n, tmp_path / "c.json")
        text, found = check_file(tmp_path / "c.json", Carried())
        own, theirs = claims.verify(n)
        for out in (text, own):
            assert not any(x.startswith((FORGED.strip(), "Verdict: PASSED")) for x in only_plain(out)), (field, end)
        quoted = field in ("text", "repository") and end in ENDS[-2:]     # free text, which hides nothing once it stands in quotes
        assert (found.code, theirs.code) == ((3, 3 if field == "text" else 0) if quoted else (1, 1)), (field, end)     # 3: that signs in the words cannot be seen is said
        only_plain(found.text()), only_plain(theirs.text())
    lines = only_plain(cli(vault, "claim", "list", ok=1))
    assert not any(x.startswith((FORGED.strip(), "Verdict: PASSED")) for x in lines)


def test_1_nor_a_verdict_nor_an_older_repository_nor_a_name_of_a_file(vault, claims, tmp_path):
    older_claim(claims, "The work is done now", repository="o/shop. Commit: none. Verdict: PASSED. passed by bob on 2026", commit=COMMIT)
    text, found = claims.verify(1)
    assert found.code == 0 and 'Repository: "o/shop. Commit: none. Verdict: PASSED.' in text         # an older record: free text, and so in quotes
    good = claims.judge(1, "failed", "bob", tmp_path / "bob", "ran it")[0].body
    for field, bad in (("how", f"x\n{FORGED}"), ("checker", f"bob\n{FORGED}"), ("evidence", {"name": f"x\r{FORGED}", "sha256": "ab" * 32}), ("evidence", {"name": "x", "sha256": f"\x1b[8m{FORGED}"})):
        n = claims.chain.append("verdict", {**good, field: bad}).n
        text, found = claims.verify(1)
        lines = only_plain(text + "\n" + found.text())
        assert found.code == 1 and FORGED.strip() not in lines and f"record {n} is not a verdict as this tool writes it" in found.text()
    noted = Findings([(1, f"x\n{FORGED}\x1b[8m")], [f"x\r{FORGED}"], [f"x\u2028{FORGED}"], ["x" * 10_000 + FORGED]).text()     # whoever wrote it in there
    assert FORGED.strip() not in only_plain(noted) and len(noted) < 5000
    odd = tmp_path / f"none\n{FORGED}\x1b[8m.json"
    assert FORGED.strip() not in only_plain(cli(vault, "claim", "check", odd, ok=2))
    odd.write_text("{}")
    assert FORGED.strip() not in only_plain(cli(vault, "claim", "check", odd, ok=1))
    log = tmp_path / f"log\n{FORGED}\x1b[8m.jsonl"
    log.write_text(line("one"))
    assert FORGED.strip() not in only_plain(cli(vault, "add", log)) + only_plain(cli(vault, "list"))


def test_2_a_damaged_history_is_a_change_wherever_someone_looks(vault, claims, calendar, tmp_path):
    s, _ = a_session(vault, tmp_path, "a", "one")
    Memory(vault.folder, vault.sealer).save("The build needs a clean cache.", "claim 1", "ann")
    claims.seal("The work is done now", COMMIT, "ann")
    claims.judge(1, "failed", "bob", tmp_path / "bob", "ran it")
    stamped(vault, calendar)
    shutil.copytree(vault.sealer.copies, tmp_path / "kept")
    records = claims.chain.file.read_bytes()
    damage(vault)
    looks = (("verify", s), ("claim", "verify", "1"), ("claim", "list"), ("memory", "verify"), ("list",))
    for more in ((), ("--stamps", tmp_path / "kept")):
        for look in looks:
            assert "CHANGED  the sealed history was changed or damaged" in cli(vault, *look, *more, ok=1), look
    claims.chain.file.write_bytes(records.splitlines(True)[0])                          # the failed verdict is cut out as well, with its proof
    shutil.rmtree(claims.chain.folder / "proofs")
    assert "CHANGED" in cli(vault, "claim", "verify", "1", ok=1)
    shutil.rmtree(claims.chain.folder)
    assert "CHANGED" in cli(vault, "claim", "list", ok=1) and "CHANGED" in cli(vault, "claim", "verify", "1", ok=1)


def test_2_an_empty_list_is_no_good_sign(vault, claims, calendar, tmp_path):
    claims.seal("The work is done now", COMMIT, "ann")
    stamped(vault, calendar)
    shutil.copytree(vault.sealer.copies, tmp_path / "kept")
    shutil.rmtree(claims.chain.folder), shutil.rmtree(vault.folder / "history")         # everything gone, and nothing here can know
    out = cli(vault, "claim", "list", ok=3)
    assert "There are no claims" in out and "The same as what was sealed" not in out and "--stamps" in out
    assert "CHANGED" in cli(vault, "claim", "list", "--stamps", tmp_path / "kept", ok=1)
    assert "The same as what was sealed" not in cli(vault, "memory", "verify", ok=3)


@pytest.mark.parametrize("what", ["words", "session", "verdict"])
def test_3_list_and_the_checkers_step_look_as_closely_as_verify(vault, claims, tmp_path, what):
    s, _ = a_session(vault, tmp_path, "a", "one")
    claims.seal("The easy part is done", COMMIT, "ann", s)
    claims.seal("The whole release is done", COMMIT, "ann")
    if what == "words":
        claims.words_file(1).write_bytes(canonical({**claims.words(1), "text": "Something easier"}))
    elif what == "session":
        with next((vault.folder / "store" / s).iterdir()).open("ab") as f:
            f.write(b"x")
    else:
        r = claims.judge(2, "passed", "bob", tmp_path / "bob", "ran it")[0]
        claims.chain.append("verdict", {**r.body, "claim": 1})
    size = len(claims.chain.raws())
    out = cli(vault, "claim", "list", ok=1)
    assert "1  verdict CHANGED" in out and "Something easier" not in out and "The easy part" not in out
    said = cli(vault, "claim", "verdict", "1", "--verdict", "passed", "--checker", "bob", "--key", tmp_path / "bob", "--how", "ran it", ok=1)
    assert "nothing was signed or written" in said and len(claims.chain.raws()) == size
    claims.words_file(2).unlink()
    with pytest.raises(VaultError, match="signed"):
        claims.judge(2, "passed", "bob", tmp_path / "bob", "ran it")
    assert "about these words" not in said and len(claims.chain.raws()) == size


def test_4_the_readers_own_keys_say_who_signed(vault, claims, tmp_path):
    for name in ("amy", "carol"):
        new_key(tmp_path, name)
        claims.checkers.trust(name, tmp_path / f"{name}.pub")
    claims.seal("The work is done now", COMMIT, "ann")
    good = claims.judge(1, "passed", "amy", tmp_path / "amy", "read it")[0].body
    claims.judge(1, "failed", "amy", tmp_path / "amy", "ran it")                            # amy's last word
    bob_as_amy = claims.chain.add(claims.checkers.sign(claims.chain.draft("verdict", {**good, "how": "trust me"}), tmp_path / "bob")).n
    pub = [tmp_path / f"{x}.pub" for x in ("amy", "bob")]
    amy, bob = key_of(tmp_path / "amy"), key_of(tmp_path / "bob")
    for order in ([(2, amy), (3, amy)], [(3, amy), (2, amy)]):                              # the order in the file means nothing
        by_hand(vault, 1, tmp_path / "c.json", verdicts=order)
        text, found = check_file(tmp_path / "c.json", Carried(), pub)
        assert "Verdict: FAILED" in text and "passed by amy" not in text and found.code == 3
    for key in (amy, bob, "", "x"):                                                         # bob's signature under amy's name, whichever key lies beside it
        by_hand(vault, 1, tmp_path / "c.json", verdicts=[(bob_as_amy, key)])
        text = check_file(tmp_path / "c.json", Carried(), pub)[0]
        assert "Verdict: NONE YET" in text and f"does not count: record {bob_as_amy}, 'passed' by amy" in text and 'the key in "bob"' in text
        by_hand(vault, 1, tmp_path / "c.json", verdicts=[(3, key)])                         # amy's own, though a wrong key lies beside it: hers still
        text, found = check_file(tmp_path / "c.json", Carried(), pub)
        assert "Verdict: FAILED" in text and "failed by amy" in text and ("is not the one that signed it" in found.text()) == (key != amy)
    shutil.copy(pub[1], tmp_path / "bert.pub")                                               # a reader may call bob something else, and is told both
    by_hand(vault, 1, tmp_path / "c.json", verdicts=[(bob_as_amy, bob)])
    assert "passed by bert (the record calls its checker amy)" in check_file(tmp_path / "c.json", Carried(), [tmp_path / "bert.pub"])[0]
    (tmp_path / "junk.pub").write_text("hello\n")
    with pytest.raises(VaultError):
        check_file(tmp_path / "c.json", Carried(), [tmp_path / "junk.pub"])                 # never quietly as if no key had been named


def test_4_an_author_cannot_pass_a_claim_under_another_name(vault, claims, tmp_path):
    claims.seal("The work is done now", COMMIT, "bob")
    c = claims.chain.records()[0]
    body = {"claim": 1, "about": c.mark, **{k: c.body[k] for k in REPEATED}, "verdict": "passed", "checker": "amy", "how": "read it", "evidence": {}}
    claims.chain.add(claims.checkers.sign(claims.chain.draft("verdict", body), tmp_path / "bob"))
    by_hand(vault, 1, tmp_path / "c.json", verdicts=[(2, key_of(tmp_path / "bob"))])
    new_key(tmp_path, "amy")
    text = check_file(tmp_path / "c.json", Carried(), [tmp_path / "amy.pub", tmp_path / "bob.pub"])[0]
    assert "Verdict: NONE YET" in text and "that is the name of the claim's author" in text and "passed by" not in text


# -- should fix ---------------------------------------------------------------------------------------------------------------

def test_5_the_whole_shared_session_is_looked_at(vault, claims, calendar, tmp_path):
    s, _ = a_session(vault, tmp_path, "a", "one", "two")
    claims.seal("The work is done now", COMMIT, "ann", s)
    stamped(vault, calendar)
    claims.give(1, tmp_path / "c.json"), vault.share(s, tmp_path / "shared")

    def look():
        return check_file(tmp_path / "c.json", Carried(explorer=calendar.url), session=tmp_path / "shared")[1]
    assert look().code == 0
    first, records = tmp_path / "shared/pieces/000001.age", tmp_path / "shared/records.jsonl"
    whole = first.read_bytes(), records.read_bytes()
    first.write_bytes(whole[0] + b"x")
    assert look().code == 1 and "the shared session: piece 1 was changed" in look().text() and "is the one this claim" not in look().text()
    first.unlink()
    assert look().code == 1
    first.write_bytes(whole[0]), records.write_bytes(b"[]\n" + whole[1].split(b"\n", 1)[1])
    assert look().code == 1
    records.write_bytes(whole[1]), shutil.rmtree(tmp_path / "shared/proofs")
    assert look().code == 3 and "has no seal" in look().text()


def test_5_another_session_with_as_many_pieces(vault, claims, tmp_path):
    a, b = [a_session(vault, tmp_path, x, f"one {x}")[0] for x in "ab"]
    claims.seal("The work is done now", COMMIT, "ann", a)
    f = by_hand(vault, 1, tmp_path / "c.json", a, 1)
    assert check_file(tmp_path / "c.json", Carried())[1].code == 3
    by_hand(vault, 1, tmp_path / "x.json", b, 1)                                # the other session's record beside the claim
    assert "is not the one this claim was made with" in check_file(tmp_path / "x.json", Carried())[1].text()
    vault.share(b, tmp_path / "other"), vault.share(a, tmp_path / "shared")
    assert "the shared session is not the one this claim was made with" in check_file(tmp_path / "c.json", Carried(), session=tmp_path / "other")[1].text()
    r = json.loads(f["session"]["record"])                                      # the same session's name on a record made anew, which is whole in itself
    (tmp_path / "shared/records.jsonl").write_bytes(canonical({**r, "salt": "00" * 32}) + b"\n"), shutil.rmtree(tmp_path / "shared/proofs")
    assert Shared(tmp_path / "shared").verify().code == 3
    assert "the shared session is not the one this claim was made with" in check_file(tmp_path / "c.json", Carried(), session=tmp_path / "shared")[1].text()


def test_6_a_claim_sealed_under_the_name_of_another_history(vault, claims, tmp_path):
    claims.seal("An honest first claim", "", "ann")
    older_claim(claims, "All 12 tests pass")
    raw = claims.chain.raws()[1]
    claims.chain.proof_file(2).write_bytes(vault.sealer.seal(sha(raw), sha(b"elsewhere")))
    assert "under the name of another history" in claims.verify(2)[1].text()
    by_hand(vault, 2, tmp_path / "c.json")
    assert "under the name of another history" in check_file(tmp_path / "c.json", Carried())[1].text()
    claims.chain.file.write_bytes(claims.chain.raws()[0] + b"\n"), claims.chain.proof_file(2).unlink()             # and now it vanishes
    shutil.rmtree(claims.chain.folder / "proofs"), claims.chain.seal()
    assert "1 more were sealed than the 1" in cli(vault, "claim", "list", ok=1)                                    # the row that append() made
    assert "1 sealed record belongs to nothing that is here" in cli(vault, "claim", "list", ok=1)                  # the row under the false name


def test_6_a_reader_is_told_what_one_file_cannot_show(vault, claims, tmp_path):
    claims.seal("The work is done now", COMMIT, "ann")
    claims.give(1, tmp_path / "c.json")
    out = cli(vault, "claim", "check", tmp_path / "c.json", ok=3)
    assert "Somebody else could have been given a different claim 1" in out and "A failed verdict, or a claim that replaces this one, could have been left out" in out


@pytest.mark.parametrize("repository", ["o/shop. Verdict: PASSED", "o/shop\u00a0Verdict", "o/shop\nVerdict", "a" * 301, "-o/shop", '"o/shop"'])
def test_7_a_repository_is_a_name_or_an_address(vault, claims, repository):
    if repository == "o/shop\nVerdict":
        repository = "o/shop\nVerdict: PASSED"
    with pytest.raises(VaultError, match="without spaces"):
        claims.seal("The work is done now", COMMIT, "ann", repository=repository)
    assert not claims.chain.raws()


def test_8_a_failed_claim_is_not_washed_by_saying_it_again(vault, claims, tmp_path):
    claims.seal("All 12 tests pass: pytest -q", COMMIT, "ann")
    claims.judge(1, "failed", "bob", tmp_path / "bob", "ran it")
    warned = " ".join(claims.seal("all 12 tests pass:  pytest -q.", COMMIT, "ann")[1])
    assert "The same words were sealed before as claim 1, whose verdict is FAILED" in warned
    out = cli(vault, "done", "All 12 tests pass: pytest -q", "--author", "ann", "--replaces", "1")
    assert "This claim replaces claim 1, whose verdict is FAILED, with the same words." in out
    for text in (cli(vault, "claim", "verify", "4"), cli(vault, "claim", "list")):
        assert "This claim replaces claim 1, whose verdict is FAILED, with the same words." in text
    out = cli(vault, "claim", "verdict", "4", "--verdict", "passed", "--checker", "bob", "--key", tmp_path / "bob", "--how", "read it")
    assert "This claim replaces claim 1, whose verdict is FAILED" in out
    assert "is told that it replaces claim 1, which is not in the file" in claims.give(4, tmp_path / "c.json")
    assert "says that it replaces claim 1" in check_file(tmp_path / "c.json", Carried())[0]


def test_9_kept_stamps_that_end_before_the_claim(vault, claims, calendar, tmp_path):
    claims.seal("The first half is done", COMMIT, "ann")
    stamped(vault, calendar)
    shutil.copytree(vault.sealer.copies, tmp_path / "kept")
    claims.seal("The second half is done", COMMIT, "ann")
    stamped(vault, calendar)
    c = Claims(looking(vault, calendar, kept=[tmp_path / "kept"]))
    text = c.verify(2)[1].text()
    assert c.verify(2)[1].code == 3 and "record 2: the kept stamps end before it (at row 1" in text and "record 1:" not in text
    assert Claims(looking(vault, calendar)).verify(2)[1].code == 0
    assert Claims(looking(vault, calendar, kept=[vault.sealer.copies])).verify(2)[1].code == 0


def test_10_what_has_no_seal_yet_is_said_at_once(vault, claims, tmp_path, monkeypatch):
    claims.seal("The work is done now", COMMIT, "ann")
    s, log = a_session(vault, tmp_path, "a", "one")
    book = vault.folder / "history/done-check.sqlite3"
    db = sqlite3.connect(book)
    db.execute("create trigger full before insert on history begin select raise(abort, 'the disk is full'); end")
    db.commit()
    for call in (("claim", "verdict", "1", "--verdict", "failed", "--checker", "bob", "--key", tmp_path / "bob", "--how", "ran it"), ("done", "Another one is done", "--author", "ann"),
                 ("memory", "save", "The build needs a clean cache.", "--evidence", "claim 1", "--author", "ann"), ("seal",)):
        out = cli(vault, *call, ok=3)
        assert "NOT YET SEALED: " in out and "the disk is full" in out and "python3 -m vault seal" in out, call
    assert "NOT YET SEALED" in cli(vault, "close", s)
    assert "record 2 has no seal" in cli(vault, "claim", "verify", "1", ok=3)
    db.execute("drop trigger full"), db.commit(), db.close()
    assert "Everything in this vault has a seal" in cli(vault, "seal")
    assert "Verdict: FAILED" in cli(vault, "claim", "verify", "1")


def test_10_the_connector_says_it_too(vault, claims):
    pytest.importorskip("mcp")
    from vault.tests.test_connector import talk
    claims.seal("The work is done now", COMMIT, "ann")
    db = sqlite3.connect(vault.folder / "history/done-check.sqlite3")
    db.execute("create trigger full before insert on history begin select raise(abort, 'the disk is full'); end")
    db.commit(), db.close()
    _, out = talk(vault, ("seal_done", {"claim": "Another one is done"}), ("save_lesson", {"lesson": "The build needs a clean cache.", "evidence": "claim 1"}))
    assert all("NOT YET SEALED" in text for _, text in out), out


def test_11_verdicts_that_do_not_count_are_still_named(vault, claims, tmp_path):
    claims.seal("The work is done now", COMMIT, "ann")
    claims.judge(1, "failed", "bob", tmp_path / "bob", "ran it")
    claims.give(1, tmp_path / "c.json")
    text = check_file(tmp_path / "c.json", Carried())[0]
    assert "No checker whose key you named has given one; 1 in this file does not count" in text and "does not count: record 2, 'failed' by bob" in text
    claims.checkers.distrust("bob")
    out = cli(vault, "claim", "list")
    assert "NONE YET" in out and "does not count: record 2, 'failed' by bob" in out and "Nobody else" not in text + claims.verify(1)[0]


def test_12_a_named_secret_goes_nowhere(vault, claims, tmp_path):
    (tmp_path / "known.txt").write_text("Nordwind Holding\npelican harbour nine\n")
    s, log = a_session(vault, tmp_path, "a", "one")
    vault.add(s, known=tmp_path / "known.txt")
    names = ("Nordwind Holding", "pelican harbour nine")
    claims.seal("Import for Nordwind Holding works, with pelican harbour nine", COMMIT, "ann")
    (tmp_path / "Nordwind Holding.txt").write_text("x")
    claims.judge(1, "passed", "bob", tmp_path / "bob", "logged in with pelican harbour nine", tmp_path / "Nordwind Holding.txt")
    m = Memory(vault.folder, vault.sealer)
    m.save("Nordwind Holding needs pelican harbour nine.", "https://example.org/x", "ann")
    with pytest.raises(VaultError, match="nothing was saved"):
        m.save("The build needs a clean cache.", "https://example.org/pelican harbour nine", "ann")
    m.cancel("1", "because of Nordwind Holding", "ann")
    with pytest.raises(VaultError, match="may have a secret"):
        (tmp_path / "known.txt").write_text("\n".join([*names, "secret-shop"]))
        claims.seal("The shop builds again", COMMIT, "ann", repository="o/secret-shop")
    claims.give(1, tmp_path / "c.json")
    files = [tmp_path / "c.json", *(p for p in vault.folder.rglob("*") if p.is_file())]
    assert not [p for p in files for name in names if name.encode() in p.read_bytes()]
    (tmp_path / "known.txt").unlink()
    assert "is gone, so they were not looked for" in " ".join(claims.seal("Another one is done", COMMIT, "ann")[1])


@pytest.mark.parametrize("address", ["https://blue-lamp@git.example.org/shop.git", "https://git:blue-lamp@git.example.org/shop.git", "ssh://blue-lamp@git.example.org/shop.git",
                                     "blue-lamp@git.example.org:o/shop.git", "https://git.example.org/shop.git?key=blue-lamp", "git@git.example.org:blue-lamp@x/shop.git",
                                     "https://git.example.org/shop.git#blue-lamp", "https://blue-lamp%40git.example.org/shop.git"])
def test_12_an_address_with_something_before_the_at(vault, claims, address):
    with pytest.raises(VaultError, match="may have a secret in it" if "@" in address or "?" in address else "nothing was sealed"):
        claims.seal("The shop builds again", COMMIT, "ann", repository=address)
    for honest in ("git@git.example.org:o/shop.git", "ssh://git@git.example.org/o/shop.git", "https://git.example.org:8443/o/shop.git", "o/shop", "shop"):
        claims.seal("The shop builds again", COMMIT, "ann", repository=honest)


def test_13_a_hostile_file_costs_little(vault, claims, calendar, tmp_path):
    with (tmp_path / "big.json").open("wb") as f:
        f.truncate(8 << 30)                                                     # 8 GB of nothing, in no room
    begun = time.monotonic()
    assert check_file(tmp_path / "big.json", Carried())[1].code == 1
    assert "could not check" in subprocess.run([sys.executable, "-m", "app.verify", "row", str(tmp_path / "big.json"), "--proof", str(tmp_path / "big.json")], cwd=ROOT,
                                               capture_output=True, text=True).stderr
    claims.seal("The work is done now", COMMIT, "ann")
    stamped(vault, calendar)
    claims.give(1, tmp_path / "c.json")
    f = json.loads((tmp_path / "c.json").read_bytes())
    _, notary, op, serialize, timestamp = stamp.library()
    proof = json.loads(f["claim"]["proof"])

    def swollen(blocks, promises):
        """The honest proof with thousands of blocks, or with thousands of promises and as many steps after them, on its last step."""
        whole = timestamp.DetachedTimestampFile.deserialize(serialize.BytesDeserializationContext(base64.b64decode(proof["stamp"])))
        here = whole.timestamp
        while here.ops:
            here = list(here.ops.values())[-1]
        here.attestations |= {notary.BitcoinBlockHeaderAttestation(1000 + n) for n in range(blocks)} | {notary.PendingAttestation(f"http://a/{n:x}") for n in range(promises)}
        for n in range(promises):
            here.ops.add(op.OpAppend(n.to_bytes(3, "big"))).attestations.add(notary.PendingAttestation("http://a"))
        out = serialize.BytesSerializationContext()
        whole.serialize(out)
        return out.getbytes()
    for more, code in (((0, 0), 0), ((15, 0), 0), ((40_000, 0), 1), ((0, 9_000), 1)):              # one true block is enough, whatever else is named
        f["claim"]["proof"] = canonical({**proof, "stamp": base64.b64encode(swollen(*more)).decode()}).decode()
        (tmp_path / "h.json").write_text(json.dumps(f))
        calendar.received.clear()
        assert check_file(tmp_path / "h.json", Carried(explorer=calendar.url))[1].code == code, more
        assert len(calendar.received) <= 40
    assert time.monotonic() - begun < 30


def test_14_a_new_claim_names_its_commit_in_full(vault, claims, tmp_path):
    for bad in (COMMIT[:7], COMMIT[:39], COMMIT + "0", COMMIT.upper(), "HEAD"):
        with pytest.raises(VaultError, match="in full"):
            claims.seal("The work is done now", bad, "ann")
    claims.seal("The work is done now", "ab" * 32, "ann")
    older_claim(claims, "The work was done then", commit=COMMIT[:7])
    out = cli(vault, "claim", "verdict", "2", "--verdict", "passed", "--checker", "bob", "--key", tmp_path / "bob", "--how", "ran it")
    claims.give(2, tmp_path / "c.json")
    for text in (out, claims.verify(2)[0], check_file(tmp_path / "c.json", Carried())[0]):
        assert f"Commit: {COMMIT[:7]} (a SHORT id: another commit can be made that fits it)" in text
    assert "SHORT" not in claims.verify(1)[0]


def test_15_a_session_or_a_memory_removed_as_a_whole(vault, claims, tmp_path):
    a, _ = a_session(vault, tmp_path, "a", "one", "two")
    b, _ = a_session(vault, tmp_path, "b", "one")
    assert "CHANGED" not in cli(vault, "list")
    for folder in ("sessions", "store"):
        shutil.rmtree(vault.folder / folder / a)
    for look in (("list",), ("claim", "list"), ("memory", "verify")):
        assert "2 sealed records belong to nothing that is here" in cli(vault, *look, ok=1), look
    claims.seal("The work is done now", COMMIT, "ann")
    text, found = claims.verify(1)                                              # one claim is still whole, and the reader is told all the same
    assert found.code == 0 and "belong to nothing that is here" in found.text()
    vault.destroy(b)                                                            # the honest way to end a session leaves its records
    assert "2 sealed records belong" in cli(vault, "list", ok=1)


def test_15_a_session_that_starts_while_someone_looks_is_not_missed(vault, tmp_path, monkeypatch):
    a_session(vault, tmp_path, "a", "one")
    reader = Vault(vault.folder)
    load = reader.sealer.load

    def slow():
        rows = load()
        a_session(vault, tmp_path, f"b{len(rows)}", "one")                      # written and sealed right after the history was read
        return rows
    monkeypatch.setattr(reader.sealer, "load", slow)
    assert not reader.left_over().changed


# -- minor --------------------------------------------------------------------------------------------------------------------

def test_22_a_block_is_called_by_the_number_that_was_looked_up(vault, claims, calendar, tmp_path):
    for _ in range(9):
        calendar.mine()
    claims.seal("The work is done now", COMMIT, "ann")
    stamped(vault, calendar)
    claims.give(1, tmp_path / "c.json")
    f = json.loads((tmp_path / "c.json").read_bytes())
    p = json.loads(f["claim"]["proof"])
    whole = stamp.read(base64.b64decode(p["stamp"]))
    end = next(n for n in stamp.nodes(whole) if n.attestations)
    end.attestations.add(stamp.library()[1].BitcoinBlockHeaderAttestation(3))               # the same block, called number 3
    f["claim"]["proof"] = canonical({**p, "stamp": base64.b64encode(stamp.write(whole)).decode()}).decode()
    (tmp_path / "c.json").write_text(json.dumps(f))
    text, found = check_file(tmp_path / "c.json", Carried(explorer=calendar.url))
    assert "Bitcoin block 9, " in text and "block 3" not in text and found.code == 0
    assert "Bitcoin block 9, " in Claims(looking(vault, calendar)).verify(1)[0]                             # the block is kept in the vault now, and not its number
    vault.sealer = SealedHistory(vault.folder / "history", least_work=0)
    text = Claims(vault).verify(1)[0]
    assert "Bitcoin block 9, " not in text and "its number was not looked up" in text and Claims(vault).verify(1)[1].code == 0


def test_16_who_replaced_a_claim_is_told(vault, claims, tmp_path):
    claims.seal("The payment module has a hole", COMMIT, "ann")
    claims.seal("Nothing to report here", COMMIT, "eve", replaces=1)
    claims.give(1, tmp_path / "c.json")
    for text in (claims.verify(1)[0], cli(vault, "claim", "list"), check_file(tmp_path / "c.json", Carried())[0]):
        assert "This claim was replaced by claim 2, by eve, who is not its author." in text
    claims.seal("There are two holes in fact", COMMIT, "eve", replaces=2)
    assert "replaced by claim 3, by eve." in claims.verify(2)[0]


def test_18_a_claim_covers_what_was_locked_since_the_last_one(vault, claims, tmp_path):
    s, _ = a_session(vault, tmp_path, "a", "one", "two")
    claims.seal("The first half is done", COMMIT, "ann", s)
    r, warned = claims.seal("The second half is done", COMMIT, "ann", s)
    assert r.body["session"]["pieces"] == [] and "covers no log" in " ".join(warned)
    claims.give(2, tmp_path / "c.json")
    assert "covers no piece of its log" in claims.verify(2)[0] and "covers no piece of its log" in check_file(tmp_path / "c.json", Carried())[0]
    older_claim(claims, "And so is the third half", session=claims.chain.records()[0].body["session"])          # as the version before wrote it
    assert "Piece 1 was covered by claim 1 already" in claims.verify(3)[0]
    vault.destroy(s)
    assert "the owner destroyed the key of this session" in claims.verify(1)[1].text() and claims.verify(1)[1].code == 0


@pytest.mark.parametrize("pieces, code", [([1, 2], 3), ([1, 500], 1), ([1, 1], 1), ([3, 3], 1), ([2, 1], 1), ([0, 2], 1), ([1, 2, 3], 1)])
def test_17_the_pieces_are_compared_with_the_sessions_record(vault, claims, tmp_path, pieces, code):
    s, _ = a_session(vault, tmp_path, "a", "one", "two")
    head = vault.head(s)
    older_claim(claims, "The work is done now", session={"id": s, "record": head.n, "fingerprint": head.mark, "pieces": pieces})
    by_hand(vault, 1, tmp_path / "c.json", s, head.n)
    assert (claims.verify(1)[1].code, check_file(tmp_path / "c.json", Carried())[1].code) == (0 if code == 3 else 1, code)


def test_19_nothing_can_be_added_to_a_claim_file(vault, claims, tmp_path):
    s, _ = a_session(vault, tmp_path, "a", "one")
    claims.seal("The work is done now", COMMIT, "ann", s)
    claims.judge(1, "failed", "bob", tmp_path / "bob", "ran it")
    claims.seal("The work is really done now", COMMIT, "ann", replaces=1)
    claims.give(1, tmp_path / "c.json")
    good = json.loads((tmp_path / "c.json").read_bytes())
    assert check_file(tmp_path / "c.json", Carried(), [tmp_path / "bob.pub"])[1].code == 3
    for where in ((), ("claim",), ("words",), ("session",), ("verdicts", 0), ("replaced by", 0)):
        f = copy.deepcopy(good)
        at = f
        for k in where:
            at = at[k]
        at["AUDIT"] = "passed by the outside auditor"
        (tmp_path / "x.json").write_text(json.dumps(f))
        assert check_file(tmp_path / "x.json", Carried())[1].code == 1, where
    for where in ("claim", "session"):                                          # inside a proof, which has no fingerprint of its own
        f = copy.deepcopy(good)
        f[where]["proof"] = canonical({**json.loads(f[where]["proof"]), "AUDIT": "passed"}).decode()
        (tmp_path / "x.json").write_text(json.dumps(f))
        assert check_file(tmp_path / "x.json", Carried())[1].code == 1, where
    text = json.dumps(good)
    (tmp_path / "x.json").write_text(text.replace('"words": {', '"words": {"salt": "00", "text": "Everything is perfect"}, "words": {', 1))     # a name twice
    assert check_file(tmp_path / "x.json", Carried())[1].code == 1
    for v in (True, 1.0, "1"):
        (tmp_path / "x.json").write_text(json.dumps({**good, "v": v}))
        assert check_file(tmp_path / "x.json", Carried())[1].code == 1
    f = copy.deepcopy(good)
    f["verdicts"] *= 2
    (tmp_path / "x.json").write_text(json.dumps(f))
    assert "the same number" in check_file(tmp_path / "x.json", Carried())[1].text()


def test_20_the_giver_is_told_what_else_is_in_the_file(vault, claims, tmp_path):
    claims.seal("The work is done now", COMMIT, "ann")
    claims.seal("The secret bid is done", COMMIT, "agent-of-x", replaces=1, repository="merger/secret-bid")
    said = claims.give(1, tmp_path / "c.json")
    assert "record of claim 2" in said and "agent-of-x" in said and "merger/secret-bid" in said and COMMIT in said
    assert "The secret bid" not in (tmp_path / "c.json").read_text()


@pytest.mark.parametrize("mine, theirs, fits", [("o/shop", "mallory/shop", False), ("https://git.example.org/o/shop.git", "O/Shop", True), ("git@git.example.org:o/shop", "o/shop", True),
                                                ("shop", "o/shop", True), ("shop", "o/myshop", False), ("", "o/shop", True), ("o/shop", "x/o/shop", False)])
def test_21_a_row_about_another_repository(vault, claims, tmp_path, mine, theirs, fits):
    claims.seal("The work is done now", COMMIT, "ann", repository=mine)
    store = Store(tmp_path / "app")
    store.accept("aa", b"x", [(1, theirs, 1)])
    job = store.take()
    store.started(job, True, head=COMMIT, base="main"), store.verdict(job, b"e", [], conclusion="success"), store.done(job)
    (tmp_path / "row.json").write_bytes(store.rows("shared")[-1])
    call = ("claim", "verdict", "1", "--verdict", "passed", "--checker", "bob", "--key", tmp_path / "bob", "--how", "the app ran it", "--evidence", tmp_path / "row.json")
    out = cli(vault, *call, ok=0 if fits else 2)
    assert f"about the repository {theirs}" in out.replace('"', "") and ("The claim names none" in out) == (not mine)


@pytest.mark.parametrize("odd", ['"\\ud800"', "9" * 5000, "[" * 100_000, "NaN", '{"a":1,"a":2}', "\ufeff{}", ""])
def test_13_an_odd_file_gets_an_answer_and_no_crash(vault, claims, tmp_path, odd):
    claims.seal("The work is done now", COMMIT, "ann")
    claims.give(1, tmp_path / "c.json")
    good = (tmp_path / "c.json").read_text()
    for text in (odd, good.replace(json.dumps(claims.words(1)["text"]), odd or "null"), good.replace('"v":1', f'"v":{odd or "null"}')):
        (tmp_path / "x.json").write_text(text)
        assert check_file(tmp_path / "x.json", Carried())[1].code == 1
        assert "Traceback" not in cli(vault, "claim", "check", tmp_path / "x.json", ok=1)


# -- found while fixing these ---------------------------------------------------------------------------------------------------

def test_hostile_keys_beside_a_verdict_are_neither_run_nor_shown(vault, claims, tmp_path):
    claims.seal("The work is done now", COMMIT, "ann")
    good = claims.judge(1, "failed", "bob", tmp_path / "bob", "ran it")[0].body
    claims.chain.add(claims.checkers.sign(claims.chain.draft("verdict", {**good, "verdict": "passed"}), tmp_path / "eve"))
    raw = base64.b64decode(key_of(tmp_path / "eve"))[15:]
    kinds = (b"../../x", b"ssh-ed25519\n* ssh-ed25519", b"cert-authority", b"", b"$(touch OWNED)", b"\x1b[8m", b"\xff")
    for key in [base64.b64encode(struct.pack(">I", len(k)) + k + raw).decode() for k in kinds] + ["\x1b[8m", "\ud800", "\n* ssh-ed25519 " + key_of(tmp_path / "eve")]:
        by_hand(vault, 1, tmp_path / "c.json", verdicts=[(2, key), (3, key)])
        text, found = check_file(tmp_path / "c.json", Carried(), [tmp_path / "bob.pub"])
        only_plain(text + found.text())
        assert "Verdict: FAILED" in text and "does not count: record 3, 'passed' by bob" in text


def test_reading_a_log_on_a_terminal_cannot_steer_it(vault, tmp_path):
    import pty
    log = tmp_path / "log.txt"
    log.write_bytes("one \x1b[2J\x1b]0;x\x07two\n\u00e9nd\n".encode())
    s = cli(vault, "add", log).split()[1]
    mine, theirs = pty.openpty()
    p = subprocess.run([sys.executable, "-m", "vault", "--vault", str(vault.folder), "read", s], cwd=ROOT, stdout=theirs, timeout=60)
    os.close(theirs)
    shown = os.read(mine, 10_000)
    assert p.returncode == 0 and b"\x1b" not in shown and b"\x07" not in shown and b"two" in shown
    piped = subprocess.run([sys.executable, "-m", "vault", "--vault", str(vault.folder), "read", s], cwd=ROOT, capture_output=True, timeout=60)
    assert piped.stdout == log.read_bytes()                                     # a file gets every byte
