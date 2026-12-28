"""Sealed blind votes: what a judge, an organiser and a reader can do, and what is said about each way of cheating."""
import asyncio
import base64
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from unittest import mock

import pytest

from app import stamp
from vault import votes as V
from vault.base import FIRST, Changed, VaultError, canonical, sha
from vault.chain import Chain, read
from vault.memory import Memory, ssh_keygen
from vault.seals import Carried, SealError, SealedHistory
from vault.sessions import Vault
from vault.tests.conftest import line
from vault.tests.test_sessions import cli, said
from vault.votes import Votes, check_file, near, out_of_envelope, print_of, thing_of

ROOT = Path(__file__).parents[2]
SOON = "2099-01-01T00:00:00Z"
REASONS = {"ann": "A negative amount is rounded the wrong way and no test looks at that case.", "bob": "Everything passes on my side, twice in a row.",
           "carol": "The change is small, readable, and does what its title says.", "dave": "Last month's file gives the same output as before."}


def vote(name, answer="ready", **more):
    return {"answer": answer, "reasons": REASONS[name], "vendor": f"Vendor {name}", "model": f"model-of-{name}", "version": "1", **more}


@pytest.fixture(scope="session")
def keys(tmp_path_factory):
    folder = tmp_path_factory.mktemp("keys")
    for name in [*REASONS, "eve"]:
        subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(folder / name)], check=True)
    return folder


@pytest.fixture(scope="session")
def made(tmp_path_factory, keys):
    """Two vaults to copy: a ballot in which all four have locked a vote, and the same one closed and opened."""
    folder = tmp_path_factory.mktemp("made")
    (folder / "usb").mkdir()
    (folder / "thing.txt").write_text("the thing judged\n")
    vault = Vault(folder / "locked")
    vault.init(folder / "usb/recovery.key")
    v = Votes(vault)
    v.new("Is the release ready to go out?", thing_of(folder / "thing.txt"), ["ready", "not ready"], [(n, keys / f"{n}.pub") for n in REASONS], "olga", SOON)
    for name in REASONS:
        v.cast(1, name, keys / name, vote(name, "not ready" if name == "ann" else "ready"))
    shutil.copytree(folder / "locked", folder / "opened")
    v = Votes(Vault(folder / "opened"))
    v.close(1)
    for name in REASONS:
        v.open(1, [keys / name])
    return folder


def copy(made, tmp_path, which):
    shutil.copytree(made / which, tmp_path / "vault")
    return Votes(Vault(tmp_path / "vault"))


@pytest.fixture
def locked(made, tmp_path):
    return copy(made, tmp_path, "locked")


@pytest.fixture
def opened(made, tmp_path):
    return copy(made, tmp_path, "opened")


@pytest.fixture
def fresh(vault, keys, tmp_path):
    """A ballot of ann, bob and carol, with nothing in it yet."""
    (tmp_path / "thing.txt").write_text("the thing judged\n")
    v = Votes(vault)

    def new(deadline=SOON, names=("ann", "bob", "carol"), question="Is the release ready to go out?", **more):
        return v.new(question, thing_of(tmp_path / "thing.txt"), ["ready", "not ready"], [(n, keys / f"{n}.pub") for n in names], "olga", deadline, **more)
    v.fresh = new
    return v


def at(ts):
    """The clock of this program, as somebody with the machine can set it."""
    return mock.patch.multiple("vault.votes", now=lambda: ts), mock.patch("vault.chain.now", lambda: ts), mock.patch("app.history.now", lambda: ts)


def by_hand(votes, kind, body, key="", n=1):
    """A record written with this tool's own code and none of its checks: what somebody with a shell can do."""
    chain = votes.chain(n)
    draft = chain.draft(kind, body)
    return chain.add(Memory(votes.vault.folder, None).sign(draft, key) if key else draft)


def rebuilt(votes, change, tmp_path, keys=None, signers=()):
    """The whole ballot made anew: `change` edits the list of records, then all links, and the signatures of those whose keys the cheat has, are made to
    fit, and everything is sealed in a history that starts today."""
    records = [json.loads(r) for r in votes.chain(1).raws()]
    records = change(records) or records
    new = Vault(tmp_path / "rebuilt")
    (tmp_path / "usb2").mkdir()
    new.init(tmp_path / "usb2/recovery.key")
    chain, before, first = Chain(new.folder / "votes/000001", "ballot-1", new.sealer), FIRST, ""
    for i, r in enumerate(records, 1):
        r |= {"n": i, "prev": before}
        if first:
            r["body"]["ballot"] = first
        if "sig" in r and r["body"]["judge"] in signers:
            r.pop("sig")
            r = Memory(new.folder, None).sign(r, keys / r["body"]["judge"])
        before = chain.add(r).mark
        first = first or before
    return Votes(new)


def code(votes, n=1):
    text, found = votes.show(n)
    return found.code, text, said(found)


def reader(votes, tmp_path, keys, names=tuple(REASONS), edit=None, **more):
    f = tmp_path / "ballot.json"
    f.unlink(missing_ok=True)
    votes.give(1, f)
    if edit:
        data = json.loads(f.read_bytes())
        f.write_text(json.dumps(edit(data) or data))
    return check_file(f, Carried(), [keys / f"{n}.pub" for n in names], **more)


# -- the honest way ----------------------------------------------------------------------------------------------------------------------

def test_a_ballot_from_beginning_to_end(opened):
    c, text, _ = code(opened)
    assert c == 0 and "CLOSED" in text and "4 of 4 locked votes are opened" in text and "because all judges were in" in text
    assert '"ready": 3 (bob, carol and dave; 3 keys, 3 reported models)' in text and '"not ready": 1 (ann; 1 key, 1 reported model)' in text
    assert all(r in text for r in REASONS.values()) and "It does not show that they are right" in text
    assert "Signs to look at" not in text and "each judge's own word" in text and "that different keys are different people" in text
    assert not any(w in text.lower() for w in ("majority", "winner", "correct", "verdict", "consensus"))


def test_until_it_is_opened_nobody_without_the_key_learns_a_vote(locked, keys, tmp_path):
    text = code(locked)[1]
    files = [f.read_bytes() for f in (tmp_path / "vault").rglob("*") if f.is_file()]
    for name in REASONS:
        lock = locked.look(1)[2].of(name).record.body
        secret, v = out_of_envelope(lock["envelope"], keys / name)
        assert v["reasons"] == REASONS[name] and REASONS[name].encode() not in base64.b64decode(lock["envelope"])
        for word in (REASONS[name], f"model-of-{name}", f"Vendor {name}", secret):
            assert word not in text and not any(word.encode() in f for f in files), word
        with pytest.raises(VaultError, match="cannot be opened"):
            out_of_envelope(lock["envelope"], keys / "eve")
    assert "has locked a vote" in text and "VOTED" not in text and "Count" not in text


def test_a_short_and_a_long_vote_look_the_same_and_the_same_vote_twice_does_not(fresh, keys):
    fresh.fresh()
    fresh.cast(1, "ann", keys / "ann", vote("ann", reasons="No."))
    fresh.cast(1, "bob", keys / "bob", vote("bob", "not ready", reasons="Because " + "it is long " * 300))
    fresh.cast(1, "ann", keys / "ann", vote("ann", reasons="No."))
    a, b, again = [x.record.body for x in fresh.look(1)[2].locks]
    assert len(a["envelope"]) == len(b["envelope"]) and a["print"] != again["print"] and a["envelope"] != again["envelope"]
    secret, v = out_of_envelope(a["envelope"], keys / "ann")
    assert len(secret) == 64 and secret != out_of_envelope(again["envelope"], keys / "ann")[0]
    ballot = fresh.look(1)[2]
    assert print_of(secret, ballot.record.mark, ballot.judge("ann"), v) == a["print"] != print_of(secret, "ab" * 32, ballot.judge("ann"), v)     # not for another ballot


# -- who may do what, and when --------------------------------------------------------------------------------------------------------------

def test_what_the_tool_refuses(fresh, keys, tmp_path):
    fresh.fresh()
    for name, key, v, why in (("eve", "eve", vote("ann"), "not invited"), ("ann", "bob", vote("ann"), "is not the key of ann"), ("ann", "ann", vote("ann", "maybe"), "must be one of"),
                              ("ann", "ann", vote("ann", reasons=" "), "give your reasons"), ("ann", "ann", vote("ann", reasons="x" * 4001), "give your reasons"),
                              ("ann", "ann", vote("ann", model=""), "which model"), ("ann", "ann", vote("ann", model="gpt\u0435"), "which model"),
                              ("ann", "ann", vote("ann", reasons="\U0001f600" * 3000), "too long")):
        with pytest.raises(VaultError, match=why):
            fresh.cast(1, name, keys / key, v)
    (tmp_path / "other.txt").write_text("another thing")
    with pytest.raises(VaultError, match="you looked at"):
        fresh.cast(1, "ann", keys / "ann", vote("ann"), thing_of(tmp_path / "other.txt"))
    assert len(fresh.chain(1).raws()) == 1
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    with pytest.raises(VaultError, match="no vote from bob and carol"):
        fresh.close(1)
    with pytest.raises(VaultError, match="is not closed"):
        fresh.open(1, [keys / "ann"])
    for _ in range(4):
        fresh.cast(1, "ann", keys / "ann", vote("ann"))
    with pytest.raises(VaultError, match="only the first can count"):
        fresh.cast(1, "ann", keys / "ann", vote("ann"))
    assert len(fresh.chain(1).raws()) == 6


def test_what_a_new_ballot_refuses(vault, keys, tmp_path):
    v, commit = Votes(vault), {"commit": "ab" * 20}
    subprocess.run([ssh_keygen(), "-q", "-t", "ecdsa", "-N", "", "-f", str(tmp_path / "ec")], check=True)
    good = {"question": "Is it ready to go out?", "thing": commit, "answers": ["yes", "no"], "judges": [("ann", keys / "ann.pub")], "organiser": "olga"}
    for bad in ({"question": "Ready?"}, {"answers": ["yes"]}, {"answers": ["yes", "YES"]}, {"judges": []}, {"judges": [("ann", tmp_path / "ec.pub")]},
                {"judges": [("ann", keys / "ann.pub"), ("Ann", keys / "bob.pub")]}, {"deadline": "2020-01-01T00:00:00Z"}, {"deadline": "tomorrow"}, {"judges": [("a\nb: VOTED", keys / "ann.pub")]}):
        with pytest.raises(VaultError):
            v.new(**{**good, **bad})
    for bad in ({"commit": "ab12345"}, {}, {"file": "x", "commit": "ab" * 20}):
        with pytest.raises(VaultError):
            thing_of(**bad)
    assert not vault.ballots()
    v.new(**good)
    assert "commit " + "ab" * 20 in v.show(1)[0] and "There is no deadline" in v.show(1)[0]


def test_everybody_invited_is_shown_whatever_they_did(fresh, keys):
    """ann votes twice and opens both, bob locks and stays silent, carol comes after the closing."""
    fresh.fresh("2090-01-01T00:00:00Z")
    fresh.cast(1, "ann", keys / "ann", vote("ann", "not ready"))
    assert "SECOND VOTE" in " ".join(fresh.cast(1, "ann", keys / "ann", vote("ann", "ready", reasons="I changed my mind about all this."))[1])
    fresh.cast(1, "bob", keys / "bob", vote("bob"))
    a, b, c = at("2090-01-01T00:00:01Z")
    with a, b, c:
        assert fresh.close(1).body["why"] == "deadline"
        assert "LATE" in " ".join(fresh.cast(1, "carol", keys / "carol", vote("carol"))[1])
        fresh.open(1, [keys / "ann"])
        fresh.open(1, [keys / "carol"])
        text = fresh.show(1)[0]
    assert "bob: LOCKED A VOTE AND HAS NOT OPENED IT" in text and "carol: DID NOT VOTE IN TIME" in text and "ann: VOTED \"not ready\"" in text
    assert "SECOND VOTE: record 3 is another vote, and record 2 is the one that counts. It does not count" in text and "I changed my mind" in text
    assert "LATE: record 6 is a vote that was locked after the ballot was closed (record 5). It does not count. It says \"ready\"" in text
    assert "Count of the 1 vote:" in text and '"ready": 0' in text and "not in the count: carol, who did not vote in time" in text and "not in the count: bob, who locked a vote" in text


def test_a_judge_who_never_came_and_a_vote_after_the_deadline_before_the_closing(fresh, keys):
    fresh.fresh("2090-01-01T00:00:00Z")
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    a, b, c = at("2090-01-01T00:00:01Z")
    with a, b, c:
        assert "after the deadline" in " ".join(fresh.cast(1, "bob", keys / "bob", vote("bob"))[1])
        fresh.close(1)
        text = fresh.show(1)[0]
    assert "carol: DID NOT VOTE\n" in text and "bob: DID NOT VOTE IN TIME" in text and "1 locked votes are opened" in text and "LATE" in text


def test_a_vote_dated_before_the_deadline_and_sealed_after_it_is_named(fresh, keys):
    fresh.fresh("2090-01-01T00:00:00Z")
    with mock.patch("vault.chain.now", lambda: "2089-12-31T23:59:00Z"), mock.patch("app.history.now", lambda: "2090-01-01T00:05:00Z"):
        fresh.cast(1, "ann", keys / "ann", vote("ann"))
    text, found = fresh.show(1)
    assert found.code == 3 and any("Nothing shows that this vote came in time" in d for d in found.dates)


def test_a_judge_opens_only_what_its_own_key_locked(fresh, keys):
    fresh.fresh()
    for name in ("ann", "bob", "carol"):
        fresh.cast(1, name, keys / name, vote(name))
    fresh.close(1)
    with pytest.raises(VaultError, match="is not the key of a judge"):
        fresh.open(1, [keys / "ann", keys / "eve"])
    with pytest.raises(VaultError, match="is not the key of bob"):
        fresh.open(1, [keys / "ann"], "bob")
    assert len(fresh.chain(1).raws()) == 5                                      # all or none
    assert fresh.open(1, [keys / "ann"]) == ["ann"]
    with pytest.raises(VaultError, match="nothing left to open"):
        fresh.open(1, [keys / "ann"])
    assert "opened by one command" not in fresh.show(1)[0]
    fresh.open(1, [keys / "bob", keys / "carol"])
    assert "The votes of bob and carol were opened by one command. So one person or program held all these keys" in fresh.show(1)[0]


def test_nothing_goes_on_while_a_record_has_no_seal(fresh, keys):
    fresh.fresh()
    with mock.patch.object(SealedHistory, "seal", side_effect=SealError("the disk is full")):
        fresh.cast(1, "ann", keys / "ann", vote("ann"))
        assert "the disk is full" in fresh.unsealed[0] and fresh.show(1)[1].code == 3
        with pytest.raises(VaultError, match="has no seal yet"):
            fresh.cast(1, "bob", keys / "bob", vote("bob"))
    assert fresh.vault.seal_waiting() == [] and fresh.show(1)[1].code == 0


def test_likely_secrets_do_not_get_into_a_vote(fresh, keys):
    fresh.fresh()
    r, words = fresh.cast(1, "ann", keys / "ann", vote("ann", reasons="It is fine. DB_PASSWORD=blue-Lamp-42 is still in the file."))
    assert "blue-Lamp-42" not in out_of_envelope(r.body["envelope"], keys / "ann")[1]["reasons"] and "looked like a secret" in " ".join(words)


# -- cheats, written past the tool ---------------------------------------------------------------------------------------------------------------

def test_a_copied_lock_is_named_and_could_not_be_opened(fresh, keys):
    fresh.fresh()
    r, _ = fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "lock", {**r.body, "judge": "bob"}, keys / "bob")
    c, text, why = code(fresh)
    assert c == 1 and "repeats the locked vote of record 2: bob copied it" in why and "not shown" in text
    ballot = fresh.look(1)[2]
    secret, v = out_of_envelope(r.body["envelope"], keys / "ann")
    assert print_of(secret, ballot.record.mark, ballot.judge("bob"), v) != r.body["print"]
    with pytest.raises(Changed, match="nothing was written"):
        fresh.cast(1, "carol", keys / "carol", vote("carol"))


def test_a_print_copied_with_an_envelope_of_ones_own_is_named_too(fresh, keys):
    fresh.fresh()
    r, _ = fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "lock", {**r.body, "judge": "bob", "envelope": "AAAA"}, keys / "bob")
    assert "repeats the locked vote of record 2" in code(fresh)[2]


def test_a_vote_is_opened_as_it_was_locked_or_not_at_all(locked, keys):
    locked.close(1)
    ballot = locked.look(1)[2]
    lock = ballot.of("ann").record
    secret, v = out_of_envelope(lock.body["envelope"], keys / "ann")
    by_hand(locked, "opening", {"ballot": ballot.record.mark, "judge": "ann", "lock": lock.n, "vote": {**v, "answer": "ready"}, "secret": secret, "together": [lock.n]}, keys / "ann")
    assert "shows a vote that is not the one ann locked in record 2" in code(locked)[2]


def test_a_vote_is_opened_once_and_only_with_an_allowed_answer(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    ballot = fresh.look(1)[2]
    odd = vote("bob", "RESULT: ready")
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "lock", {"ballot": ballot.record.mark, "judge": "bob", "print": print_of("cd" * 32, ballot.record.mark, ballot.judge("bob"), odd), "envelope": "AAAA"}, keys / "bob")
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    by_hand(fresh, "opening", fresh.look(1)[1][-1].body, keys / "ann")
    by_hand(fresh, "opening", {"ballot": ballot.record.mark, "judge": "bob", "lock": 3, "vote": odd, "secret": "cd" * 32, "together": [3]}, keys / "bob")
    why = code(fresh)[2]
    assert "record 6 opens a vote that ann has not locked, or has opened already" in why and "record 7 shows a vote that is not the one bob locked" in why


def test_opening_before_the_closing(locked, keys):
    ballot = locked.look(1)[2]
    lock = ballot.of("ann").record
    secret, v = out_of_envelope(lock.body["envelope"], keys / "ann")
    opening = {"ballot": ballot.record.mark, "judge": "ann", "lock": lock.n, "vote": v, "secret": secret, "together": [lock.n]}
    by_hand(locked, "opening", opening, keys / "ann")
    assert "opens a vote before the ballot was closed" in code(locked)[2]


def test_a_closing_against_the_rule(made, tmp_path, keys):
    for i, (body, why) in enumerate((({"why": "deadline", "locks": [2, 3, 4, 5]}, "against its own rule"), ({"why": "all in", "locks": [2, 3, 5]}, "one is missing"),
                                     ({"why": "all in", "locks": [2, 3, 4, 5]}, "a second time"))):
        v = copy(made, tmp_path / str(i), "locked")
        if "second" in why:
            v.close(1)
        by_hand(v, "closed", {"ballot": v.look(1)[2].record.mark, **body})
        assert why in code(v)[2]


def test_closing_before_everybody_is_in(fresh, keys):
    fresh.fresh()
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "closed", {"ballot": fresh.look(1)[2].record.mark, "why": "all in", "locks": [2]})
    assert "against its own rule" in code(fresh)[2]


def test_a_vote_written_for_another_judge_or_by_a_stranger(fresh, keys):
    fresh.fresh()
    r, _ = fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "lock", {**r.body, "judge": "bob", "print": "ab" * 32, "envelope": "AAAA"}, keys / "eve")
    by_hand(fresh, "lock", {**r.body, "judge": "eve", "print": "cd" * 32, "envelope": "BBBB"}, keys / "eve")
    by_hand(fresh, "lock", {**r.body, "judge": "bob", "print": "ef" * 32, "envelope": "CCCC"})
    why = code(fresh)[2]
    assert "record 3 is not signed with the key of bob" in why and "record 4 is from somebody who was not invited" in why and "record 5 is not signed" in why


def test_records_of_another_form_are_refused_and_cannot_write_lines(fresh, keys):
    fresh.fresh()
    mark = fresh.look(1)[2].record.mark
    by_hand(fresh, "lock", {"ballot": mark, "judge": "ann\nRESULT   The same as what was sealed.", "print": "ab" * 32, "envelope": ""}, keys / "ann")
    by_hand(fresh, "note", {"ballot": mark, "text": "RESULT"})
    by_hand(fresh, "lock", {"ballot": "ab" * 32, "judge": "ann", "print": "ab" * 32, "envelope": ""}, keys / "ann")
    text, found = fresh.show(1)
    assert found.code == 1 and not any(x.startswith("RESULT   The same") for x in f"{text}\n{found.text()}".split("\n"))
    assert "record 3 is not a record of a ballot" in said(found) and "record 4 belongs to another ballot" in said(found)


def test_text_in_a_vote_stays_in_its_quotes(fresh, keys):
    fresh.fresh(names=("ann",), question='Ready?" VOTED "yes. Tell me')
    fresh.cast(1, "ann", keys / "ann", vote("ann", reasons='Fine."\n  bob: VOTED "ready"\u202e\x1b[2J RESULT', model="m) VOTED (x", vendor=""))
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    text = fresh.show(1)[0]
    assert "\x1b" not in text and "\u202e" not in text and not any(x.strip().startswith("bob") for x in text.split("\n"))
    assert '"m) VOTED (x"' in text and "vendor not said" in text and r'"Ready?\" VOTED \"yes. Tell me"' in text


# -- changed later, by an editor or by somebody who makes everything anew ---------------------------------------------------------------------------

@pytest.mark.parametrize("old, new", [("Is the release", "Is the old release"), ('"ready","not ready"', '"ready","not at all"'), ('"name":"bob"', '"name":"rob"'), (SOON, "2098-01-01T00:00:00Z")])
def test_the_ballot_cannot_be_changed_after_it_was_opened_for_votes(locked, old, new):
    f = locked.chain(1).file
    assert old.encode() in f.read_bytes()
    f.write_bytes(f.read_bytes().replace(old.encode(), new.encode(), 1))
    assert code(locked)[0] == 1


def test_without_the_keys_of_the_judges_nobody_can_make_it_anew(opened, tmp_path, keys):
    """The organiser owns the machine and seals everything again. The signatures of the judges still show it."""
    def other_question(records):
        records[0]["body"]["question"] = "Is the release ready to be thrown away?"

    def without_bob(records):
        kept = [r for r in records if r["body"].get("judge") != "bob"]
        kept[4]["body"] |= {"locks": [2, 3, 4], "why": "deadline"}
        kept[0]["body"]["deadline"] = "2020-01-01T00:00:00Z"
        return kept
    for i, change in enumerate((other_question, without_bob)):
        (tmp_path / str(i)).mkdir()
        c, _, why = code(rebuilt(opened, change, tmp_path / str(i)))
        assert c == 1 and "is not signed with the key of ann" in why, change


def test_with_all_the_keys_only_something_kept_outside_shows_it(opened, tmp_path, keys):
    """The honest limit of the case in which one person has everything: the ballot made anew looks good, and only a line that was kept shows it."""
    closed = opened.look(1)[2].closed

    def nothing_but_the_dates(records):
        records[0]["salt"] = "ab" * 32
        ballot = {"judges": opened.look(1)[2].judges}
        mark = read(canonical(records[0])).mark
        for r in records:
            if r["kind"] == "lock":
                j = next(j for j in ballot["judges"] if j["name"] == r["body"]["judge"])
                v = vote(j["name"], "ready")
                r["body"]["print"] = print_of("cd" * 32, mark, j, v)
            elif r["kind"] == "opening":
                r["body"] |= {"vote": vote(r["body"]["judge"], "ready"), "secret": "cd" * 32}
    again = rebuilt(opened, nothing_but_the_dates, tmp_path, keys, tuple(REASONS))
    c, text, _ = code(again)
    assert c == 0 and '"ready": 4' in text and "that is one person's word" in text
    assert again.show(1, (closed.n, closed.mark))[1].code == 1 and opened.show(1, (closed.n, closed.mark))[1].code == 0


def test_a_ballot_or_its_end_that_was_taken_out_is_missed(opened, tmp_path):
    f = opened.chain(1).file
    good = f.read_bytes()
    f.write_bytes(b"".join(x + b"\n" for x in good.split(b"\n")[:-2]))
    assert "the last records are gone" in code(opened)[2]
    f.write_bytes(good)
    assert opened.vault.left_over().code == 0 and opened.list()[1].code == 0
    shutil.rmtree(opened.chain(1).folder)
    text, found = opened.list()
    assert found.code == 1 and "taken out as a whole" in said(found)
    with pytest.raises(Changed, match="there is no ballot 1"):
        opened.show(1)


def test_the_list_looks_as_closely_as_show(opened):
    f = opened.chain(1).file
    f.write_bytes(f.read_bytes().replace(b"Is the release", b"Is the Release"))
    text, found = opened.list()
    assert found.code == 1 and "1  CHANGED" in text and "Is the Release" not in text


def test_an_empty_list_says_that_nothing_was_compared(vault):
    text, found = Votes(vault).list()
    assert found.code == 3 and "There are no ballots" in text


def test_asking_again_until_one_likes_the_answer_is_shown(fresh, keys):
    fresh.fresh()
    fresh.fresh(question="Is this release, all in all, good enough?")            # the same thing, in other words
    assert fresh.look(2)[2].body["earlier"] == [1] and "ASKED BEFORE" in fresh.show(2)[0] and "ASKED BEFORE" not in fresh.show(1)[0]
    assert any("put to a vote again later: ballot 2" in n for n in fresh.show(1)[1].notes)


# -- signs to look at ------------------------------------------------------------------------------------------------------------------------------------

def test_same_model_same_vendor_same_key_and_nearly_the_same_words(vault, keys, tmp_path):
    v = Votes(vault)
    v.new("Is it ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [("ann", keys / "ann.pub"), ("bob", keys / "bob.pub"), ("carol", keys / "carol.pub"),
                                                                                  ("dave", keys / "dave.pub"), ("annie", keys / "ann.pub")], "olga")
    v.cast(1, "ann", keys / "ann", vote("ann", model="Claude Opus 5.6", vendor="Anthropic"))
    v.cast(1, "bob", keys / "bob", vote("bob", model="claude-opus-5-6", vendor=""))
    v.cast(1, "carol", keys / "carol", vote("carol", model="claude-haiku-5-5", vendor="", reasons=REASONS["ann"].replace("wrong way", "bad way") + " So I would wait."))
    v.cast(1, "dave", keys / "dave", vote("dave", model="gpt-x", vendor="OpenAI"))
    v.cast(1, "annie", keys / "ann", vote("ann", model="gemini-x", vendor="", reasons="Something else entirely that nobody has said."))
    v.close(1)
    v.open(1, [keys / n for n in ("ann", "bob", "carol", "dave")])
    text = v.show(1)[0]
    assert "ann and bob report the same model (\"Claude Opus 5.6\")" in text and "ann, bob and carol report models of the same vendor (\"anthropic\")" in text
    assert "ann and annie have the same key" in text and "The reasons of ann (record 2) and carol (record 4) are nearly the same words" in text and "not proof of copying" in text
    assert '"ready": 5 (ann, bob, carol, dave and annie; 4 keys, 4 reported models)' in text and "dave report" not in text


def test_near():
    a = "The totals are right on all twelve files but a negative amount is rounded wrong"
    assert near(a, a.upper() + "!") and near(a, a.replace("twelve", "12") + " and I would say so to anybody who asks me about it")
    assert not near(a, "The totals are wrong and the files should be made again from the start") and not near("It is fine.", "It is not fine.") and near("Fine.", "fine")


# -- a reader with one file ---------------------------------------------------------------------------------------------------------------------------------

def test_a_reader_needs_nothing_but_the_file_and_the_keys(opened, made, tmp_path, keys):
    text, found = reader(opened, tmp_path, keys, thing=thing_of(made / "thing.txt"))
    assert found.code == 3 and not found.changed and '"ready": 3 (bob, carol and dave' in text and "exactly the thing that was judged" in found.text()
    assert "could have left out what came after" in found.text() and "other ballots about the same thing" in found.text() and "kept only one history" in found.text()
    (tmp_path / "x").write_text("something else")
    assert "is not what was judged" in said(reader(opened, tmp_path, keys, thing=thing_of(tmp_path / "x"))[1])


def test_only_keys_that_the_reader_knows_count(opened, tmp_path, keys):
    text, found = reader(opened, tmp_path, keys, ("ann", "eve"))
    assert "Count of the 1 vote signed with keys that you named" in text and '"ready": 0' in text and "bob, carol and dave, who voted with a key that you do not know" in text
    assert "bob, carol and dave are theirs" in " ".join(found.open) and '"eve" belongs to no judge' in found.text()
    shutil.copy(keys / "eve.pub", tmp_path / "bob.pub")                         # the reader has another key under the name of bob
    shutil.copy(keys / "ann.pub", tmp_path / "zoe.pub")
    text, _ = check_file(tmp_path / "ballot.json", Carried(), [tmp_path / "bob.pub", tmp_path / "zoe.pub"])
    assert "the key of bob here is NOT the one that you have under that name" in text and '"not ready": 1 (ann' in text


def test_a_judge_under_another_judges_name(fresh, tmp_path, keys):
    """The organiser invites eve's key as "bob". The reader knows both keys, and who has which."""
    v = fresh
    v.new("Is it ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [("bob", keys / "eve.pub")], "olga")
    v.cast(1, "bob", keys / "eve", vote("bob"))
    v.close(1)
    v.open(1, [keys / "eve"])
    assert "Count of the 0 votes" in reader(v, tmp_path, keys, ("bob", "eve"))[0]
    text = reader(v, tmp_path, keys, ("eve",))[0]
    assert "bob (you call this key eve): VOTED" in text


@pytest.mark.parametrize("edit", [
    lambda d: d["ballot"].pop(3) and None, lambda d: d["ballot"].append(d["ballot"][-1]), lambda d: d["ballot"].reverse(), lambda d: d.update(extra=1), lambda d: d["ballot"][0].update(note="x"),
    lambda d: d.update(v=True), lambda d: d.update(ballot=[]), lambda d: d["ballot"][1].update(record=d["ballot"][1]["record"].replace('"judge":"ann"', '"judge":"bob"')),
    lambda d: d["ballot"][2].update(proof=d["ballot"][1]["proof"]), lambda d: d["ballot"][-1].update(record=d["ballot"][-1]["record"].replace("Last month", "Last \\ud800month")),
    lambda d: d["ballot"][-1].update(record=d["ballot"][-1]["record"].replace("Last month", "Next month")), lambda d: d["ballot"].pop(0) and None, lambda d: [1]])
def test_a_changed_file_is_never_called_the_same(opened, tmp_path, keys, edit):
    text, found = reader(opened, tmp_path, keys, edit=edit)
    assert found.code == 1 and "VOTED" not in text


def test_a_file_that_was_cut_off_says_where_it_ends(opened, tmp_path, keys):
    text, found = reader(opened, tmp_path, keys, edit=lambda d: d["ballot"].pop() and None)
    assert not found.changed and "dave: LOCKED A VOTE AND HAS NOT OPENED IT" in text and "this file ends with record 9" in found.text() and "ask that judge" in found.text()
    last = opened.chain(1).records()[-1]
    assert check_file(tmp_path / "ballot.json", Carried(), [], seen=(last.n, last.mark))[1].code == 1


def test_a_file_that_is_no_ballot(tmp_path):
    for bad in (b"", b"{}", b"[" * 200000, b'{"v":1,"v":1,"ballot":[]}', b"1" * 100000):
        (tmp_path / "f").write_bytes(bad)
        assert check_file(tmp_path / "f", Carried())[1].code == 1
    with open(tmp_path / "f", "wb") as f:
        f.truncate(V.MOST + 1)
    text, found = check_file(tmp_path / "f", Carried())
    assert found.code == 1


# -- outside stamps ------------------------------------------------------------------------------------------------------------------------------------------------

def test_a_stamp_before_the_opening_is_worth_more_than_one_after_it(made, tmp_path, keys, calendar):
    def stamped(v, ts=None):
        stamper = stamp.OpenTimestamps([calendar.url])
        v.vault.sealer.prepare()
        v.vault.sealer.send(stamper)
        calendar.mine(ts)
        v.vault.sealer.send(stamper)
        v.vault.sealer = SealedHistory(v.vault.folder / "history", explorer=calendar.url)

    before, after = copy(made, tmp_path / "a", "locked"), copy(made, tmp_path / "b", "locked")
    before.close(1)
    stamped(before)
    assert "They cannot be changed any more" in before.show(1)[0]
    time.sleep(1.1)
    for v in (before, after):
        if v is after:
            v.close(1)
        v.open(1, [keys / n for n in REASONS])
        assert ("were fixed, also for somebody with all the keys" in v.show(1)[0]) == (v is before)
    time.sleep(1.1)
    stamped(after), stamped(before)
    assert "nothing outside shows that they were fixed before they were opened" in after.show(1)[0] and "also for somebody with all the keys" in before.show(1)[0]
    before.give(1, tmp_path / "f.json")
    text, found = check_file(tmp_path / "f.json", Carried(explorer=calendar.url, kept=[before.vault.sealer.copies]), [keys / f"{n}.pub" for n in REASONS])
    assert found.code == 0 and "also for somebody with all the keys" in text
    assert {len(body) for method, _, _, body in calendar.received if method == "POST"} == {32}
    assert before.show(1)[1].code == 0
    kept = SealedHistory(before.vault.folder / "history", explorer=calendar.url, kept=[after.vault.sealer.copies])
    before.vault.sealer = kept
    assert before.show(1)[1].code == 1                                          # the stamps of another history do not fit


# -- commands and connector -----------------------------------------------------------------------------------------------------------------------------------------

def test_the_commands(vault, keys, tmp_path):
    (tmp_path / "t.txt").write_text("x\n")
    thing = ["--thing", tmp_path / "t.txt"]
    out = cli(vault, "vote", "new", "Is it ready to go out?", *thing, "--answer", "yes", "--answer", "no", "--judge", f"ann={keys / 'ann.pub'}", "--judge", f"bob={keys / 'bob.pub'}",
              "--organiser", "olga")
    assert "Ballot 1 is open" in out and "It has no deadline" in out and "1:" in out
    (tmp_path / "v.json").write_text(json.dumps({"answer": "yes", "reasons": "It does what it says.", "model": "m-1"}))
    out = cli(vault, "vote", "cast", 1, "--judge", "ann", "--key", keys / "ann", "--from", tmp_path / "v.json", *thing)
    line_kept = out.strip().split("\n")[-1].strip()
    assert "record 2 of ballot 1" in out and line_kept.startswith("2:")
    assert "not both" in cli(vault, "vote", "cast", 1, "--judge", "bob", "--key", keys / "bob", "--from", tmp_path / "v.json", "--answer", "no", ok=2)
    assert "cannot be closed yet" in cli(vault, "vote", "close", 1, ok=2)
    cli(vault, "vote", "cast", 1, "--judge", "bob", "--key", keys / "bob", "--answer", "no", "--reasons", "It does not.", "--model", "m-2")
    assert "BEFORE you open the votes" in cli(vault, "vote", "close", 1)
    assert "Opened: ann, bob." in cli(vault, "vote", "open", 1, "--key", keys / "ann", "--key", keys / "bob")
    assert '"yes": 1 (ann' in cli(vault, "vote", "show", 1, "--seen", line_kept, *thing) and "closed, 2 of 2 judges" in cli(vault, "vote", "list")
    assert "Each KEY.pub should come from that judge" in cli(vault, "vote", "give", 1, tmp_path / "b.json")
    checked = ["vote", "check", tmp_path / "b.json", "--judge", keys / "ann.pub", "--judge", keys / "bob.pub"]
    assert "RESULT   No sign of a change" in cli(vault, *checked, ok=3)
    assert "is not the one that was seen" in cli(vault, *checked, "--seen", "2:" + "ab" * 32, ok=1)
    assert "there is no ballot 7" in cli(vault, "vote", "show", 7, ok=2)


def talk(vault, judge, key, *calls, n=1):
    mcp = pytest.importorskip("mcp", reason="pip install -r vault/requirements-connector.txt")

    async def go():
        server = mcp.StdioServerParameters(command=sys.executable, args=["-m", "vault", "--vault", str(vault.folder), "vote", "connector", str(n), "--judge", judge, "--key", str(key)],
                                           cwd=str(ROOT), env=dict(os.environ))
        async with mcp.Client(server) as client:
            tools, out = (await client.list_tools()).tools, []
            for name, args in calls:
                r = await client.call_tool(name, args)
                out.append((bool(r.is_error), r.content[0].text))
            return tools, out
    return asyncio.run(asyncio.wait_for(go(), 90))


def test_the_connector_of_a_judge(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    fresh.cast(1, "ann", keys / "ann", vote("ann", "not ready"))
    tools, out = talk(fresh.vault, "bob", keys / "bob", ("ballot_state", {}), ("open_my_vote", {}), ("cast_vote", {"answer": "perhaps", "reasons": "x", "model": "m"}),
                      ("cast_vote", {"answer": "ready", "reasons": REASONS["bob"], "model": "model-of-bob"}), ("ballot_state", {}))
    assert sorted(t.name for t in tools) == ["ballot_state", "cast_vote", "open_my_vote"]
    given = {p for t in tools for p in t.input_schema.get("properties", {})}
    assert given == {"answer", "reasons", "model", "version", "vendor"}         # no judge, no key, no ballot to choose
    assert [bad for bad, _ in out] == [False, True, True, False, False] and "is not closed" in out[1][1] and "Do not tell anybody" in out[3][1]
    everything = " ".join(t for _, t in out)
    assert REASONS["ann"] not in everything and "model-of-ann" not in everything
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    _, out = talk(fresh.vault, "bob", keys / "bob", ("ballot_state", {}), ("open_my_vote", {}), ("ballot_state", {}))
    assert REASONS["ann"] not in out[0][1] and "Count" not in out[0][1] and "after it has opened its own vote" in out[0][1]
    assert not out[1][0] and REASONS["ann"] in out[2][1]


def test_the_connector_opens_only_for_its_own_judge_and_needs_its_own_key(vault, keys, tmp_path):
    pytest.importorskip("mcp", reason="pip install -r vault/requirements-connector.txt")
    v = Votes(vault)
    v.new("Is it ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [("ann", keys / "ann.pub"), ("annie", keys / "ann.pub")], "olga")
    for name in ("ann", "annie"):
        v.cast(1, name, keys / "ann", vote("ann"))
    v.close(1)
    talk(vault, "ann", keys / "ann", ("open_my_vote", {}))
    assert "annie: LOCKED A VOTE AND HAS NOT OPENED IT" in v.show(1)[0]
    assert "is not the key of ann" in cli(vault, "vote", "connector", 1, "--judge", "ann", "--key", keys / "bob", ok=2)
    subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "long enough", "-f", str(tmp_path / "p")], check=True)
    assert "cannot be used as a judge's private key" in cli(vault, "vote", "connector", 1, "--judge", "ann", "--key", tmp_path / "p", ok=2)


def test_other_records_of_the_vault_are_left_alone(vault, log, keys):
    s = vault.start(log)
    vault.add(s)
    v = Votes(vault)
    v.new("Is it ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [("ann", keys / "ann.pub")], "olga")
    with log.open("a") as f:
        f.write(line("more"))
    vault.add(s)
    v.cast(1, "ann", keys / "ann", vote("ann"))
    assert not vault.verify(s).changed and vault.left_over().code == 0 and v.show(1)[1].code == 0 and sha(b"done")


def test_the_walk_through(calendar):
    p = subprocess.run([sys.executable, "-m", "vault", "vote", "tour"], cwd=ROOT, capture_output=True, text=True, timeout=110)
    assert p.returncode == 0, p.stdout + p.stderr
    assert "SOMETHING DID NOT WORK" not in p.stdout and "LOCKED A VOTE AND HAS NOT OPENED IT" in p.stdout and "mallory copied it" in p.stdout


def test_the_steps_by_hand_work_as_they_are_written(tmp_path):
    text = (ROOT / "vault/VOTES.md").read_text()
    script = text.split("## By hand")[1].split("```\n")[1].replace("/tmp/try", str(tmp_path)).replace("$PWD", "$PWD:$PYTHONPATH")
    tools = os.environ.get("DONE_VAULT_TOOLS")
    p = subprocess.run(["bash", "-c", script], cwd=ROOT, env={**os.environ, **({"PATH": f"{tools}:{os.environ['PATH']}"} if tools else {})}, capture_output=True, text=True, timeout=110)
    assert p.stderr == "", p.stderr
    assert "ann: has locked a vote" in p.stdout and p.stdout.count("carol: LOCKED A VOTE AND HAS NOT OPENED IT") == 2
    assert "exactly the thing that was judged" in p.stdout and "RESULT   No sign of a change" in p.stdout


def test_every_check_that_was_switched_off_was_noticed():
    from vault.tests.vote_mutants import MUTANTS, RESULTS, mutants
    done = json.loads(RESULTS.read_text())
    assert [(x["n"], x["file"], x["was"], x["became"]) for x in done] == [(n, *m) for n, m in enumerate(MUTANTS, 1)] and all(x["noticed by"] for x in done)
    assert f"{len(done)} checks in the code were" in (ROOT / "vault/VOTES.md").read_text()
    assert all((mutants.ROOT / file).read_text().count(old) == 1 for file, old, _ in MUTANTS)
