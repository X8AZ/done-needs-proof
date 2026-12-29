"""Sealed blind votes: what a judge, an organiser and a reader can do, and what is said about each way of cheating."""
import asyncio
import base64
import dataclasses
import json
import os
import shutil
import subprocess
import sys
import threading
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
from vault.votes import ABSTAINED, UNCOUNTED, UNREACHED, VOTED, Votes, check_file, near, out_of_envelope, commitment, thing_of

ROOT = Path(__file__).parents[2]
SOON = "2099-01-01T00:00:00Z"
NONCE = "0123456789abcdef" * 4
REASONS = {"ann": "A negative amount is rounded the wrong way and no test looks at that case.", "bob": "Everything passes on my side, twice in a row.",
           "carol": "The change is small, readable, and does what its title says.", "dave": "Last month's file gives the same output as before."}


def thing(ballot):
    return V.hash_of(ballot.body["thing"])


def vote(name, answer="ready", **more):
    return {"answer": answer, "reasons": REASONS[name], "vendor": f"Vendor {name}", "model": f"model-of-{name}", "version": "1", **more}


@pytest.fixture(scope="session")
def first_keys(tmp_path_factory):
    folder = tmp_path_factory.mktemp("keys")
    for name in [*REASONS, "eve"]:
        subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-C", name, "-f", str(folder / name)], check=True)
    return folder


@pytest.fixture
def keys(first_keys, tmp_path):
    """The same keys for every test, each time without what the judges' tools remembered in another test."""
    shutil.copytree(first_keys, tmp_path / "keys", ignore=shutil.ignore_patterns("*.json"))
    return tmp_path / "keys"


@pytest.fixture(scope="session")
def made(tmp_path_factory, first_keys):
    """Two vaults to copy: a ballot in which all four have locked a vote, and the same one closed and opened."""
    folder = tmp_path_factory.mktemp("made")
    (folder / "usb").mkdir()
    (folder / "thing.txt").write_text("the thing judged\n")
    vault = Vault(folder / "locked")
    vault.init(folder / "usb/recovery.key")
    v = Votes(vault)
    v.new("Is the release ready to go out?", thing_of(folder / "thing.txt"), ["ready", "not ready"], [(n, first_keys / f"{n}.pub") for n in REASONS], "olga", SOON)
    for name in REASONS:
        v.cast(1, name, first_keys / name, vote(name, "not ready" if name == "ann" else "ready"))
    shutil.copytree(folder / "locked", folder / "opened")
    v = Votes(Vault(folder / "opened"))
    v.close(1)
    for name in REASONS:
        v.open(1, [first_keys / name])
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
    assert '"ready": 3 (bob, carol and dave)' in text and '"not ready": 1 (ann)' in text and '"ready" 3, "not ready" 1, SPLIT 0, abstained 0' in text
    assert all(r in text for r in REASONS.values()) and "Sealing proves votes were fixed before reveal. It does not prove independence of judgment or correctness." in text and "on the organiser's clock, and no outside stamp" in text and text.startswith("DRILL ONLY, NOT FOR A REAL DECISION")
    assert "Signs to look at" not in text and "each judge's own word" in text and "that different keys are different people" in text
    assert not any(w in text.replace(V.NO_PROOF, "").lower() for w in ("majority", "winner", "correct", "verdict", "consensus"))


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
    assert "has locked a vote" in text and "VOTED" not in text and "FAMILY" not in text and "DRILL" not in text


def test_a_short_and_a_long_vote_look_the_same_and_the_same_vote_twice_does_not(fresh, keys):
    fresh.fresh()
    fresh.cast(1, "ann", keys / "ann", vote("ann", reasons="No."))
    fresh.cast(1, "bob", keys / "bob", vote("bob", "not ready", reasons="Because " + "it is long " * 300))
    fresh.cast(1, "ann", keys / "ann", vote("ann", reasons="No."))
    fresh.cast(1, "carol", keys / "carol", vote("carol", reasons="\U0001f600" * 4000))          # every alphabet has the same 4,000 characters
    a, b, again, _ = [x.record.body for x in fresh.look(1)[2].locks]
    assert len(a["envelope"]) == len(b["envelope"]) and a["commitment"] != again["commitment"] and a["envelope"] != again["envelope"]
    secret, v = out_of_envelope(a["envelope"], keys / "ann")
    assert len(secret) == 64 and secret != out_of_envelope(again["envelope"], keys / "ann")[0]
    ballot = fresh.look(1)[2]
    assert commitment(secret, ballot.record.mark, thing(ballot), ballot.judge("ann"), v) == a["commitment"] != commitment(secret, "ab" * 32, thing(ballot), ballot.judge("ann"), v)     # not for another ballot


# -- who may do what, and when --------------------------------------------------------------------------------------------------------------

def test_what_the_tool_refuses(fresh, keys, tmp_path):
    fresh.fresh()
    for name, key, v, why in (("eve", "eve", vote("ann"), "not invited"), ("ann", "bob", vote("ann"), "is not the key of ann"), ("ann", "ann", vote("ann", "maybe"), "must be one of"),
                              ("ann", "ann", vote("ann", reasons=" "), "give your reasons"), ("ann", "ann", vote("ann", reasons="x" * 4001), "give your reasons"),
                              ("ann", "ann", vote("ann", model=""), "which model"), ("ann", "ann", vote("ann", model="gpt\u0435"), "which model"),
                              ("ann", "ann", vote("ann", reasons="\U0001f600" * 4001), "give your reasons")):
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
    assert "bob: NO COUNTED VOTE IN THIS COPY: no opening in this copy: it locked a vote" in text and "carol: NOT REACHED: NOT CONFIRMED" in text and "ann: VOTED \"not ready\"" in text
    assert "SECOND VOTE: record 3 is another vote, and record 2 is the one that counts. It does not count" in text and "I changed my mind" in text
    assert "LATE: record 6 is a vote that was locked after the ballot was closed (record 5). It does not count. It says \"ready\"" in text
    assert '"ready": 0\n' in text and '"ready" 0, "not ready" 1' in text and "  NO COUNTED VOTE IN THIS COPY: bob\n" in text and "  NOT REACHED: carol\n" in text


def test_a_judge_who_never_came_and_a_vote_after_the_deadline_before_the_closing(fresh, keys):
    fresh.fresh("2090-01-01T00:00:00Z")
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    a, b, c = at("2090-01-01T00:00:01Z")
    with a, b, c:
        assert "after the deadline" in " ".join(fresh.cast(1, "bob", keys / "bob", vote("bob"))[1])
        fresh.close(1)
        text = fresh.show(1)[0]
    assert "No vote is opened yet, so who refuses to open is not known" in text and "ann: has locked a vote" in text and "carol: NOT REACHED" in text and "LATE" in text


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
    assert fresh.open(1, [keys / "ann"]) == (["ann"], [])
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

def test_a_copied_lock_is_void_and_could_not_be_opened(fresh, keys):
    fresh.fresh()
    r, _ = fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "lock", {**r.body, "judge": "bob"}, keys / "bob")
    assert code(fresh)[0] == 3 and any("incident has no record of its own yet" in x for x in fresh.show(1)[1].open)
    fresh.cast(1, "carol", keys / "carol", vote("carol"))                       # any command that writes writes the incident first
    chain, records, ballot, found = fresh.look(1)
    assert found.code == 0 and records[3].kind == "incident" and records[3].body == {"ballot": ballot.record.mark, "judge": "bob", "about": 3, "why": "copied"}
    secret, v = out_of_envelope(r.body["envelope"], keys / "ann")
    assert commitment(secret, ballot.record.mark, thing(ballot), ballot.judge("bob"), v) != r.body["commitment"]
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    with pytest.raises(VaultError, match="nothing left to open"):
        fresh.open(1, [keys / "bob"])
    text = fresh.show(1)[0]
    assert "bob: NO COUNTED VOTE IN THIS COPY: void: its vote (record 3) is VOID, because it repeats a vote that another record had locked before. Incident: record 4" in text


def test_a_commitment_copied_with_an_envelope_of_ones_own_is_void_too(fresh, keys):
    fresh.fresh()
    r, _ = fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "lock", {**r.body, "judge": "bob", "envelope": "A" * V.ENVELOPE}, keys / "bob")
    by_hand(fresh, "lock", {**r.body, "judge": "carol", "commitment": "ab" * 32}, keys / "carol")
    assert [x.void for x in fresh.look(1)[2].locks] == ["", "copied", "copied"]


def odd_ballot(fresh, keys, name, v, nonce, shown=None, locked_nonce=None):
    """ann votes as she should; `name` locks `v` with its own program and opens `shown`."""
    fresh.fresh(names=("ann", "bob"))
    ballot = fresh.look(1)[2]
    mark, envelope = ballot.record.mark, V.into_envelope(ballot.judge(name)["key"], nonce, shown or v)
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "lock", {"ballot": mark, "judge": name, "commitment": commitment(nonce, mark, thing(ballot), ballot.judge(name), v), "envelope": envelope, "compared": False}, keys / name)
    fresh.close(1)


@pytest.mark.parametrize("nonce, v, shown, why", [
    ("cd12ef34a5" * 6, "ready", "not ready", "no match"), ("ab12" * 7, "ready", "", "weak nonce"), ("ab" * 32, "ready", "", "weak nonce"), ("0123456789abcdef" * 4, "perhaps", "", "answer")])
def test_an_opening_that_is_wrong_makes_the_vote_void_and_leaves_a_sealed_incident(fresh, keys, tmp_path, nonce, v, shown, why):
    odd_ballot(fresh, keys, "bob", vote("bob", v), nonce, vote("bob", shown) if shown else None)
    who, said_so = fresh.open(1, [keys / "ann", keys / "bob"])
    assert who == ["ann", "bob"] and "is VOID" in " ".join(said_so)
    chain, records, ballot, found = fresh.look(1)
    incident = records[-1]
    assert found.code == 0 and incident.kind == "incident" and incident.body["why"] == why and chain.proof(incident.n)
    text, seen = reader(fresh, tmp_path, keys, ("ann", "bob"))
    assert not seen.changed and f"bob: NO COUNTED VOTE IN THIS COPY: void: its vote (record 3) is VOID, because {V.VOID[why]}. Incident: record {incident.n}" in text
    assert '"ready": 1 (ann)' in text and '"not ready": 0' in text and ballot.ending("ann")[0] == VOTED
    with pytest.raises(VaultError, match="nothing left"):
        fresh.open(1, [keys / "bob"])


def test_a_nonce_used_twice_voids_the_later_one(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    ballot, nonce = fresh.look(1)[2], "0123456789abcdef" * 4
    fresh.cast(1, "ann", keys / "ann", vote("ann"), nonce=nonce)
    fresh.cast(1, "bob", keys / "bob", vote("bob"), nonce=nonce)                # nobody can know that yet: it is hidden
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    assert "used before" in " ".join(fresh.open(1, [keys / "bob"])[1])
    assert [x.void for x in fresh.look(1)[2].locks] == ["", "reused nonce"] and ballot


def test_a_short_or_used_nonce_is_refused_when_casting(fresh, keys):
    fresh.fresh()
    fine = "0123456789abcdef" * 2
    for bad in ("0123456789abcdef" * 2)[:-2], "ab" * 32, "xyz" * 20, "0123456789abcdef" * 2 + "0":
        with pytest.raises(VaultError, match="at least 32 random digits"):
            fresh.cast(1, "ann", keys / "ann", vote("ann"), nonce=bad)
    fresh.cast(1, "ann", keys / "ann", vote("ann"), nonce=fine)
    with pytest.raises(VaultError, match="used before"):
        fresh.cast(1, "ann", keys / "ann", vote("ann"), nonce=fine)             # its own, still locked
    fresh.fresh(names=("bob",), question="Something else to be judged")
    fresh.cast(2, "bob", keys / "bob", vote("bob"), nonce=fine + "00")
    fresh.close(2)
    fresh.open(2, [keys / "bob"])
    with pytest.raises(VaultError, match="used before"):
        fresh.cast(1, "ann", keys / "ann", vote("ann"), nonce=fine + "00")      # opened in another ballot


def test_a_false_incident_is_a_change(locked, keys):
    by_hand(locked, "incident", {"ballot": locked.look(1)[2].record.mark, "judge": "ann", "about": 2, "why": "copied"})
    assert "tells of an incident that the records before it do not show" in code(locked)[2]


def test_a_vote_is_opened_once(fresh, keys):
    fresh.fresh(names=("ann",))
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    by_hand(fresh, "opening", fresh.look(1)[1][-1].body, keys / "ann")
    assert "record 5 opens a vote that ann has not locked, or that was opened or void already" in code(fresh)[2]


def test_an_envelope_with_rubbish_does_not_keep_the_others_from_opening(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    by_hand(fresh, "lock", {"ballot": fresh.look(1)[2].record.mark, "judge": "bob", "commitment": "ab" * 32, "envelope": "A" * V.ENVELOPE, "compared": False}, keys / "bob")
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    fresh.close(1)
    who, wrong = fresh.open(1, [keys / "bob", keys / "ann"])
    assert who == ["ann"] and "The vote of bob in record 2 stays locked" in wrong[0] and fresh.look(1)[2].ending("bob")[0] == UNCOUNTED


def test_the_example_in_the_readme_is_computed_as_it_says():
    """With nothing but the standard library, as somebody else would do it."""
    import hashlib
    text = (ROOT / "vault/VOTES.md").read_text().split("### A worked example")[1]
    given, want = text.split("```json\n")[1].split("```")[0], text.split("SHA-256: `")[1].split("`")[0]
    fields = json.loads(given)
    assert hashlib.sha256(json.dumps(fields, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest() == want
    assert commitment(fields["nonce"], fields["ballot"], fields["thing"], {"name": fields["judge"], "key": fields["key"]}, fields["vote"]) == want
    assert fields["domain"] == V.DOMAIN


# -- the four endings --------------------------------------------------------------------------------------------------------------------------------

def test_each_judge_has_one_of_four_endings(vault, keys, tmp_path):
    v, names = Votes(vault), ("ann", "bob", "carol", "dave", "eve")
    v.new("Is it ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [(n, keys / f"{n}.pub") for n in names], "olga", "2090-01-01T00:00:00Z")
    v.cast(1, "ann", keys / "ann", vote("ann"))
    r, _ = v.cast(1, "bob", keys / "bob", vote("bob", "abstain", reasons="I wrote this code myself."))
    assert out_of_envelope(r.body["envelope"], keys / "bob")[1]["answer"] == "" and "abstain" not in v.show(1)[0].split("State:")[1]
    assert v.receive(1, "carol", keys / "carol", True) and v.receive(1, "carol", keys / "carol") is None
    assert "carol: was shown the ballot (record 4), no vote yet" in v.show(1)[0] and "dave: no receipt and no vote yet" in v.show(1)[0]
    with pytest.raises(VaultError, match="is not closed"):
        v.missed(1, "dave", keys / "dave")
    a, b, c = at("2090-01-01T00:00:01Z")
    with a, b, c:
        v.close(1)
        assert v.receive(1, "eve", keys / "eve") is None
        v.open(1, [keys / "ann", keys / "bob"])
        text = v.show(1)[0]
        assert "INCOMPLETE: nothing with the key of dave and eve says" in text.split("\n")[1]
        v.missed(1, "dave", keys / "dave")
        for name in ("ann", "carol", "dave"):
            with pytest.raises(VaultError, match="the records say otherwise"):
                v.missed(1, name, keys / name)
        text, _ = v.show(1)
        ballot = v.look(1)[2]
        assert [ballot.ending(n)[0] for n in names] == [VOTED, ABSTAINED, UNCOUNTED, UNREACHED, UNREACHED] and ballot.unconfirmed() == ["eve"]
        assert "carol: NO COUNTED VOTE IN THIS COPY: no vote locked in time in this copy: it was shown the ballot (its own signed receipt, record 4" in text
        assert "dave: NOT REACHED: a fault in the delivery, not a choice. The judge itself signed" in text and "eve: NOT REACHED: NOT CONFIRMED" in text
        assert "bob: ABSTAINED (abstains)" in text and '"ready" 1, "not ready" 0, SPLIT 0, abstained 1' in text
        by_hand(v, "missed", {"ballot": ballot.record.mark, "judge": "carol"}, keys / "carol")
        assert "says that carol was never shown the ballot, and the records before it say otherwise" in code(v)[2]


def test_a_receipt_is_signed_by_the_judge_and_comes_once(fresh, keys):
    fresh.fresh()
    mark = fresh.look(1)[2]
    body = {"ballot": mark.record.mark, "judge": "ann", "thing": thing(mark), "delivered": True}
    by_hand(fresh, "shown", body, keys / "eve")                                 # the organiser cannot make one up
    by_hand(fresh, "shown", body, keys / "ann")
    by_hand(fresh, "shown", body, keys / "ann")
    by_hand(fresh, "shown", {**body, "judge": "bob", "thing": "ab" * 32}, keys / "bob")
    why = code(fresh)[2]
    assert "record 2 is not signed with the key of ann" in why and "record 4 is a second receipt" in why and "record 5 is not a record" in why


def test_a_receipt_from_after_the_deadline_does_not_make_a_judge_silent(fresh, keys):
    fresh.fresh("2090-01-01T00:00:00Z")
    a, b, c = at("2090-01-01T00:00:01Z")
    with a, b, c:
        fresh.receive(1, "ann", keys / "ann")
        fresh.close(1)
        assert fresh.look(1)[2].ending("ann")[0] == UNREACHED
    a, b, c = at("2090-01-01T00:00:00Z")                                        # nor one that is dated to the deadline itself and stands after the closing
    with a, b, c:
        fresh.fresh("2090-01-01T00:00:01Z", question="Is it ready now?")
        ballot = fresh.look(2)[2]
        closing = fresh.chain(2)
        closing.add({**closing.draft("closed", {"ballot": ballot.record.mark, "why": "deadline", "locks": []}), "ts": "2090-01-01T00:00:01Z"})
        by_hand(fresh, "shown", {"ballot": ballot.record.mark, "judge": "ann", "thing": thing(ballot), "delivered": True}, keys / "ann", n=2)
        assert "ann" in fresh.look(2)[2].shown and fresh.look(2)[2].ending("ann")[0] == UNREACHED


def test_opening_before_the_closing(locked, keys):
    ballot = locked.look(1)[2]
    lock = ballot.of("ann").record
    secret, v = out_of_envelope(lock.body["envelope"], keys / "ann")
    opening = {"ballot": ballot.record.mark, "judge": "ann", "lock": lock.n, "vote": v, "nonce": secret, "together": [lock.n]}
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
    by_hand(fresh, "lock", {**r.body, "judge": "bob", "commitment": "ab" * 32, "envelope": "A" * V.ENVELOPE, "compared": False}, keys / "eve")
    by_hand(fresh, "lock", {**r.body, "judge": "eve", "commitment": "cd" * 32, "envelope": "B" * V.ENVELOPE}, keys / "eve")
    by_hand(fresh, "lock", {**r.body, "judge": "bob", "commitment": "ef" * 32, "envelope": "C" * V.ENVELOPE})
    why = code(fresh)[2]
    assert "record 3 is not signed with the key of bob" in why and "record 4 is from somebody who was not invited" in why and "record 5 is not signed" in why


def test_records_of_another_form_are_refused_and_cannot_write_lines(fresh, keys):
    fresh.fresh()
    mark = fresh.look(1)[2].record.mark
    by_hand(fresh, "lock", {"ballot": mark, "judge": "ann\nRESULT   The same as what was sealed.", "commitment": "ab" * 32, "envelope": "", "compared": False}, keys / "ann")
    by_hand(fresh, "note", {"ballot": mark, "text": "RESULT"})
    by_hand(fresh, "lock", {"ballot": "ab" * 32, "judge": "ann", "commitment": "ab" * 32, "envelope": "", "compared": False}, keys / "ann")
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
                r["body"]["commitment"] = commitment(NONCE + j["name"].encode().hex(), mark, records[0]["body"]["thing"]["sha256"], j, v)
            elif r["kind"] == "opening":
                r["body"] |= {"vote": vote(r["body"]["judge"], "ready"), "nonce": NONCE + r["body"]["judge"].encode().hex()}
    again = rebuilt(opened, nothing_but_the_dates, tmp_path, keys, tuple(REASONS))
    c, text, _ = code(again)
    assert c == 0 and '"ready": 4' in text and "that is one person's word" in text
    assert text.startswith("DRILL ONLY") and "DRILL ONLY" not in opened.show(1, (closed.n, closed.mark))[0]
    last = opened.chain(1).records()[-1]
    assert opened.show(1, (last.n, last.mark))[0].startswith("DRILL ONLY")          # a line from after the opening says nothing about the time before it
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
    assert "ann and bob report the same model (\"Claude Opus 5.6\")" in text and '"anthropic": "ready"  ("ready" by ann, bob and carol)' in text
    assert "ann and annie have the same key" in text and "The reasons of ann (record 2) and carol (record 4) are nearly the same words" in text and "not proof of copying" in text
    assert '"ready": 5 (ann, bob, carol, dave and annie)' in text and '"ready" 3, "not ready" 0, SPLIT 0' in text and "dave report" not in text


def test_one_vendor_has_one_vote_and_a_vendor_that_disagrees_is_split():
    class Fake:
        void, first, late = "", 0, ""

        def __init__(self, judge, answer, model, vendor=""):
            self.judge, self.vote, self.record = judge, {"answer": answer, "model": model, "vendor": vendor}, mock.Mock(n=ord(judge))

    def count(*locks):
        return "\n".join(V.tally(["yes", "no"], list(locks), {x.judge: x.judge for x in locks}, False))
    a, b = Fake("a", "yes", "claude-haiku-5-5"), Fake("b", "no", "Sonnet 5.6", "Anthropic")
    assert '"anthropic": SPLIT  ("yes" by a; "no" by b)' in count(a, b) and '"yes" 0, "no" 0, SPLIT 1, abstained 0' in count(a, b)
    assert "All of these judges are of one vendor" in count(a, b)
    text = count(a, b, Fake("c", "no", "x-1", "Xco"), Fake("d", "no", "y-1", "Xco"), Fake("e", "", "z-1", "Zco"), Fake("f", "yes", "q"), Fake("g", "yes", "r"))
    assert '"yes" 1, "no" 1, SPLIT 1, abstained 1' in text and '"vendor not said": "yes"  ("yes" by f and g)' in text and "All of these" not in text
    # two names for one vendor, or one model under two vendors, do not make two families, nor does the order matter
    three = [a, Fake("c", "yes", "claude-haiku-5-5", "Xco"), Fake("d", "yes", "w-1", "Xco")]
    assert len(V.families(three)) == len(V.families([three[0], three[2], three[1]])) == 1
    assert len(V.families([a, Fake("c", "yes", "x-1", "Xco"), Fake("d", "yes", "X 1", "Anthropic")])) == 1


def test_near():
    a = "The totals are right on all twelve files but a negative amount is rounded wrong"
    assert near(a, a.upper() + "!") and near(a, a.replace("twelve", "12") + " and I would say so to anybody who asks me about it")
    assert not near(a, "The totals are wrong and the files should be made again from the start") and not near("It is fine.", "It is not fine.") and near("Fine.", "fine")


# -- a reader with one file ---------------------------------------------------------------------------------------------------------------------------------

def test_a_reader_needs_nothing_but_the_file_and_the_keys(opened, made, tmp_path, keys):
    text, found = reader(opened, tmp_path, keys, thing=thing_of(made / "thing.txt"))
    assert found.code == 3 and not found.changed and '"ready": 3 (bob, carol and dave)' in text and "exactly the thing that was judged" in found.text()
    assert "could have left out what came after" in found.text() and "other ballots about the same thing" in found.text() and "kept only one history" in found.text()
    (tmp_path / "x").write_text("something else")
    assert "is not what was judged" in said(reader(opened, tmp_path, keys, thing=thing_of(tmp_path / "x"))[1])


def test_only_keys_that_the_reader_knows_count(opened, tmp_path, keys):
    text, found = reader(opened, tmp_path, keys, ("ann", "eve"))
    assert "Each judge's own vote under keys that you named" in text and '"ready": 0' in text and "bob, carol and dave, who voted with a key that you do not know" in text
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
    assert '"ready" 0, "not ready" 0' in reader(v, tmp_path, keys, ("bob", "eve"))[0]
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
    assert not found.changed and "dave: NO COUNTED VOTE IN THIS COPY" in text and "this file ends with record 9" in found.text() and "ask that judge" in found.text()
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
    def stamped(v):
        stamper = stamp.OpenTimestamps([calendar.url])
        v.vault.sealer.prepare()
        v.vault.sealer.send(stamper)
        calendar.mine(time.time() - V.DRIFT)            # a block's date can be so far off, so only one that is older than that says something
        v.vault.sealer.send(stamper)
        v.vault.sealer = SealedHistory(v.vault.folder / "history", explorer=calendar.url)

    before, after = copy(made, tmp_path / "a", "locked"), copy(made, tmp_path / "b", "locked")
    shutil.copytree(keys, tmp_path / "keys of after")           # two histories of one ballot: no judge's tool would have a part in both
    hers = {id(before): keys, id(after): tmp_path / "keys of after"}
    before.close(1)
    stamped(before)
    assert "They cannot be changed any more" in before.show(1)[0]
    time.sleep(1.1)
    for v in (before, after):
        if v is after:
            v.close(1)
        v.open(1, [hers[id(v)] / n for n in REASONS])
        assert ("were fixed, also for somebody with all the keys" in v.show(1)[0]) == (v is before) == (not v.show(1)[0].startswith("DRILL ONLY"))
        assert ("DRILL ONLY" in v.list()[0]) == (v is after)
    time.sleep(1.1)
    stamped(after), stamped(before)
    assert "nothing outside shows that they were fixed before they were opened" in after.show(1)[0].split("\n")[0] and "also for somebody with all the keys" in before.show(1)[0]
    before.give(1, tmp_path / "f.json")
    text, found = check_file(tmp_path / "f.json", Carried(explorer=calendar.url, kept=[before.vault.sealer.copies]), [keys / f"{n}.pub" for n in REASONS])
    assert found.code == 0 and "also for somebody with all the keys" in text
    assert {len(body) for method, _, _, body in calendar.received if method == "POST"} == {32}
    assert before.show(1)[1].code == 0
    assert "Every counted opening was in a Bitcoin block before the end of the time for opening" in before.show(1)[0]                          # what is stamped in time is confirmed from outside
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
    out = cli(vault, "vote", "close", 1)
    holder = next(x for x in out.split("\n") if "--seen" in x).split("python3 -m vault ")[1].split()
    assert "BEFORE you open the votes" in out and holder[:3] == ["vote", "check", "ballot-1.json"]
    assert "Opened: ann, bob." in cli(vault, "vote", "open", 1, "--key", keys / "ann", "--key", keys / "bob")
    assert '"yes": 1 (ann' in cli(vault, "vote", "show", 1, "--seen", line_kept, *thing) and "closed, DRILL ONLY (no outside stamp from before the opening), 2 of 2 judges" in cli(vault, "vote", "list")
    assert cli(vault, "vote", "show", 1, "--seen", line_kept, *thing).startswith("DRILL ONLY")          # a line from before the closing does not fix the votes after it
    assert "Each KEY.pub should come from that judge" in cli(vault, "vote", "give", 1, tmp_path / "b.json")
    cli(vault, "vote", "give", 1, tmp_path / "ballot-1.json")
    text = cli(vault, "vote", "check", tmp_path / "ballot-1.json", *holder[3:], ok=3)           # what the outside holder types
    assert "DRILL ONLY" not in text and "The line that you gave" in text
    assert cli(vault, "vote", "check", tmp_path / "ballot-1.json", ok=3).startswith("DRILL ONLY")
    checked = ["vote", "check", tmp_path / "b.json", "--judge", keys / "ann.pub", "--judge", keys / "bob.pub"]
    assert "RESULT   No sign of a change" in cli(vault, *checked, ok=3)
    assert "is not the one that was seen" in cli(vault, *checked, "--seen", "2:" + "ab" * 32, ok=1)
    cli(vault, "vote", "new", "Is it ready to go out?", *thing, "--answer", "yes", "--answer", "no", "--judge", f"ann={keys / 'ann.pub'}", "--organiser", "olga", "--deadline", "1h")
    out = cli(vault, "vote", "packet", 2, "--judge", "ann", "--key", keys / "ann", *thing)
    assert "Your signed receipt is record 2" in out and "\nx\n" in out and "is not closed" in cli(vault, "vote", "missed", 2, "--judge", "ann", "--key", keys / "ann", ok=2)
    assert "there is no ballot 7" in cli(vault, "vote", "show", 7, ok=2)


def talk(vault, judge, key, *calls, n=1, more=()):
    mcp = pytest.importorskip("mcp", reason="pip install -r vault/requirements-connector.txt")

    ended = vault.folder.parent / "connector"            # .code and .err: how the connector ended (128 and more: by a signal) and what it said, for whoever has to find out why it went away

    async def go():
        server = mcp.StdioServerParameters(command="sh", args=["-c", '"$@" 2>"$0.err"; echo $? >"$0.code"', str(ended), sys.executable, "-m", "vault", "--vault", str(vault.folder), "vote",
                                                               "connector", str(n), "--judge", judge, "--key", str(key), *more], cwd=str(ROOT), env=dict(os.environ))
        async with mcp.Client(server) as client:
            tools, out = (await client.list_tools()).tools, []
            for name, args in calls:
                r = await client.call_tool(name, args)
                out.append((bool(r.is_error), r.content[0].text))
            return tools, out
    for f in (".code", ".err"):
        Path(f"{ended}{f}").unlink(missing_ok=True)
    try:
        return asyncio.run(asyncio.wait_for(go(), 90))
    except BaseException as exc:
        code, err = (f.read_text().strip() if (f := Path(f"{ended}{x}")).exists() else "" for x in (".code", ".err"))
        raise AssertionError(f"the connector went away: exit code {code or 'none, it was still running or its shell was ended too'}; stderr: {err or 'empty'}") from exc


def test_the_connector_of_a_judge(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    fresh.cast(1, "ann", keys / "ann", vote("ann", "not ready"))
    tools, out = talk(fresh.vault, "bob", keys / "bob", ("ballot_state", {}), ("open_my_vote", {}), ("cast_vote", {"answer": "perhaps", "reasons": "x", "model": "m"}),
                      ("cast_vote", {"answer": "ready", "reasons": REASONS["bob"], "model": "model-of-bob"}), ("ballot_state", {}))
    assert sorted(t.name for t in tools) == ["abstain", "ballot_state", "cast_vote", "open_my_vote", "read_packet"]
    given = {p for t in tools for p in t.input_schema.get("properties", {})}
    assert given == {"answer", "reasons", "model", "version", "vendor"}         # no judge, no key, no ballot to choose
    assert [bad for bad, _ in out] == [False, True, True, False, False] and "is not closed" in out[1][1] and "Do not tell anybody" in out[3][1]
    everything = " ".join(t for _, t in out)
    assert REASONS["ann"] not in everything and "model-of-ann" not in everything
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    _, out = talk(fresh.vault, "bob", keys / "bob", ("ballot_state", {}), ("open_my_vote", {}), ("ballot_state", {}))
    assert REASONS["ann"] not in out[0][1] and "FAMILY" not in out[0][1] and "after it has opened its own vote" in out[0][1]
    assert not out[1][0] and REASONS["ann"] in out[2][1]


def test_the_connector_shows_the_thing_after_it_has_written_the_receipt(fresh, keys, tmp_path):
    (tmp_path / "thing.txt").write_text("the thing judged\n")
    fresh.fresh(names=("ann", "bob"))
    (tmp_path / "other.txt").write_text("another thing\n")
    _, out = talk(fresh.vault, "ann", keys / "ann", ("read_packet", {}), more=("--thing", str(tmp_path / "other.txt")))
    assert out[0][0] and "nothing was shown" in out[0][1] and not fresh.look(1)[2].shown
    _, out = talk(fresh.vault, "ann", keys / "ann", ("read_packet", {}), ("abstain", {"reasons": "I know the author.", "model": "m"}), more=("--thing", str(tmp_path / "thing.txt")))
    assert "\nthe thing judged\n" in out[0][1] and "ann: was shown the ballot (record 2)" in out[0][1] and not out[1][0]
    assert fresh.look(1)[2].shown["ann"].body["delivered"] is True
    fresh.cast(1, "bob", keys / "bob", vote("bob"))
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    assert fresh.look(1)[2].ending("ann")[0] == ABSTAINED
    with mock.patch.object(Votes, "add", side_effect=VaultError("no")), pytest.raises(VaultError):
        fresh.fresh(names=("ann",), question="Another question altogether")
        from vault.votes_cli import packet
        packet(fresh, 2, "ann", keys / "ann", str(tmp_path / "thing.txt"))      # no receipt, no packet


def test_the_connector_opens_only_for_its_own_judge_and_needs_its_own_key(vault, keys, tmp_path):
    pytest.importorskip("mcp", reason="pip install -r vault/requirements-connector.txt")
    v = Votes(vault)
    v.new("Is it ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [("ann", keys / "ann.pub"), ("annie", keys / "ann.pub")], "olga")
    for name in ("ann", "annie"):
        v.cast(1, name, keys / "ann", vote("ann"))
    v.close(1)
    talk(vault, "ann", keys / "ann", ("open_my_vote", {}))
    assert "annie: NO COUNTED VOTE IN THIS COPY" in v.show(1)[0]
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
    assert "SOMETHING DID NOT WORK" not in p.stdout and "bob: NO COUNTED VOTE IN THIS COPY" in p.stdout and "'why': 'copied'" in p.stdout


def test_the_steps_by_hand_work_as_they_are_written(tmp_path):
    text = (ROOT / "vault/VOTES.md").read_text()
    script = text.split("## By hand")[1].split("```\n")[1].replace("/tmp/try", str(tmp_path)).replace("$PWD", "$PWD:$PYTHONPATH")
    tools = os.environ.get("DONE_VAULT_TOOLS")
    p = subprocess.run(["bash", "-c", script], cwd=ROOT, env={**os.environ, **({"PATH": f"{tools}:{os.environ['PATH']}"} if tools else {})}, capture_output=True, text=True, timeout=110)
    assert p.stderr == "", p.stderr
    assert "ann: has locked a vote" in p.stdout and p.stdout.count("carol: NO COUNTED VOTE IN THIS COPY") == 2
    assert "exactly the thing that was judged" in p.stdout and "RESULT   No sign of a change" in p.stdout


def test_every_check_that_was_switched_off_was_noticed():
    from vault.tests.vote_mutants import MUTANTS, RESULTS, mutants
    done = json.loads(RESULTS.read_text())
    assert [(x["n"], x["file"], x["was"], x["became"]) for x in done] == [(n, *m) for n, m in enumerate(MUTANTS, 1)] and all(x["noticed by"] for x in done)
    assert f"{len(done)} checks in the code were" in (ROOT / "vault/VOTES.md").read_text()
    assert all((mutants.ROOT / file).read_text().count(old) == 1 for file, old, _ in MUTANTS)


def test_an_envelope_of_another_size_is_not_written(fresh, keys):
    fresh.fresh()
    with mock.patch.object(V, "ENVELOPE", V.ENVELOPE + 4), pytest.raises(VaultError, match="has not the size of all others"):
        fresh.cast(1, "ann", keys / "ann", vote("ann"))
    assert len(fresh.chain(1).raws()) == 1


# -- the time for opening, and how many vendors ---------------------------------------------------------------------------------------------------------

def test_a_vote_that_is_not_opened_in_time_is_void(fresh, keys, tmp_path):
    fresh.fresh("2090-01-01T00:00:00Z", names=("ann", "bob"), open_within="2h")
    for name in ("ann", "bob"):
        fresh.cast(1, name, keys / name, vote(name))
    a, b, c = at("2090-01-01T00:00:00Z")
    with a, b, c:
        fresh.close(1)
        fresh.open(1, [keys / "ann"])
        assert "bob: NO COUNTED VOTE IN THIS COPY: no opening in this copy: it locked" in fresh.show(1)[0] and "It can be opened until 2090-01-01T02:00:00Z" in fresh.show(1)[0]
    a, b, c = at("2090-01-01T02:00:01Z")
    with a, b, c:
        text, found = fresh.show(1)
        assert "bob: NO COUNTED VOTE IN THIS COPY: no opening in this copy" in text and "the opening was left out of this copy" in text and "has no record of its own yet" in text and found.code == 3
        with pytest.raises(VaultError, match="nothing left to open.*\n.*not opened in the time"):
            fresh.open(1, [keys / "bob"])
        incident = fresh.chain(1).records()[-1]
        assert (incident.kind, incident.body["why"], incident.body["about"]) == ("incident", "timeout", 3)
    text, found = reader(fresh, tmp_path, keys, ("ann", "bob"))                 # the reader's own clock is not needed any more: the incident says it
    assert "nothing here opens it. The time for that ended 2090-01-01T02:00:00Z" in text and f"Incident: record {incident.n}. Not known:" in text
    assert '"ready": 1 (ann)' in text and not found.changed


def test_a_late_opening_by_hand_is_void_too(fresh, keys):
    fresh.fresh("2090-01-01T00:00:00Z", names=("ann",))
    fresh.cast(1, "ann", keys / "ann", vote("ann"), nonce=NONCE)
    a, b, c = at("2090-01-01T00:00:00Z")
    with a, b, c:
        fresh.close(1)
    a, b, c = at("2090-01-01T01:00:01Z")
    with a, b, c:
        by_hand(fresh, "opening", {"ballot": fresh.look(1)[2].record.mark, "judge": "ann", "lock": 2, "vote": vote("ann"), "nonce": NONCE, "together": [2]}, keys / "ann")
        ballot = fresh.look(1)[2]
        assert ballot.of("ann").void == "timeout" and ballot.of("ann").vote is None and "ann: NO COUNTED VOTE IN THIS COPY: void: its vote (record 2) is VOID, because it was opened after the time" in fresh.show(1)[0]


def test_an_organiser_cannot_call_a_vote_too_late_before_it_is(locked, keys):
    closed = locked.close(1)
    body = {"ballot": locked.look(1)[2].record.mark, "judge": "ann", "about": 2, "why": "timeout"}
    chain = locked.chain(1)
    chain.add({**chain.draft("incident", body), "ts": V.when("61m")})
    text, found = locked.show(1)
    assert "says that the vote in record 2 was not opened in time, but was sealed already on" in found.text() and found.code == 3
    chain.add({**chain.draft("incident", {**body, "judge": "bob", "about": 3}), "ts": closed.ts})
    assert "tells of an incident that the records before it do not show" in code(locked)[2]


def test_an_opening_dated_back_into_its_time_is_named(fresh, keys):
    fresh.fresh("", names=("ann",), open_within="1m")
    fresh.cast(1, "ann", keys / "ann", vote("ann"), nonce=NONCE)
    closed = fresh.close(1)
    by_hand(fresh, "opening", {"ballot": fresh.look(1)[2].record.mark, "judge": "ann", "lock": 2, "vote": vote("ann"), "nonce": NONCE, "together": [2]}, keys / "ann")
    real = SealedHistory.check

    def later(self, fingerprint, proof):                                      # as if it had been sealed two minutes after the closing
        s = real(self, fingerprint, proof)
        return dataclasses.replace(s, row=s.row + 120 * (fingerprint == fresh.chain(1).records()[-1].fingerprint))
    with mock.patch.object(SealedHistory, "check", later):
        assert "in time to open a vote, but was sealed only after that time was over" in fresh.show(1)[1].text()
    assert closed and "in time to open" not in fresh.show(1)[1].text()


def test_too_few_vendors_have_no_result(fresh, keys):
    fresh.fresh(vendors=3)
    for name, more in (("ann", {}), ("bob", {"vendor": "Vendor ann"}), ("carol", {"vendor": ""})):         # who names no vendor is no vendor
        fresh.cast(1, name, keys / name, vote(name, **more))
    fresh.close(1)
    fresh.open(1, [keys / "ann", keys / "bob", keys / "carol"])
    assert "TOO FEW VENDORS: this ballot asks for votes from at least 3 different vendors, and has them from 1. By its own rule it has no result" in fresh.show(1)[0].split("\n")[1]
    fresh.fresh(vendors=2, question="Is it ready now?")
    fresh.cast(2, "ann", keys / "ann", vote("ann"))
    fresh.cast(2, "bob", keys / "bob", vote("bob"))
    fresh.cast(2, "carol", keys / "carol", vote("carol", "abstain"))
    fresh.close(2)
    fresh.open(2, [keys / "ann", keys / "carol"])
    assert "so far has them from 1" in fresh.show(2)[0]                          # an abstention is no vote
    fresh.open(2, [keys / "bob"])
    assert "TOO FEW" not in fresh.show(2)[0] and "votes from at least 2 different vendors" in fresh.show(2)[0]
    with pytest.raises(VaultError, match="cannot come from 3 judges"):
        fresh.fresh(vendors=4)
    with pytest.raises(VaultError, match="at most a year"):
        fresh.fresh(open_within="0m")


# -- commitments of a plainer form ----------------------------------------------------------------------------------------------------------------------

def test_a_copied_commitment_opened_with_the_same_words_is_caught(fresh, keys, tmp_path):
    """Whoever copies a commitment that does not say whose it is can open it as soon as the other has. Here it is void, and also does not fit."""
    fresh.fresh(names=("ann", "bob"))
    mine, _ = fresh.cast(1, "ann", keys / "ann", vote("ann"), nonce=NONCE)
    ballot = fresh.look(1)[2]
    own = V.into_envelope(ballot.judge("bob")["key"], NONCE, vote("ann"))
    by_hand(fresh, "lock", {**mine.body, "judge": "bob", "envelope": own}, keys / "bob")
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    with pytest.raises(VaultError, match="nothing left to open"):
        fresh.open(1, [keys / "bob"])
    text, found = reader(fresh, tmp_path, keys, ("ann", "bob"))
    assert "bob: NO COUNTED VOTE IN THIS COPY: void" in text and '"ready": 1 (ann)' in text and not found.changed
    assert commitment(NONCE, ballot.record.mark, thing(ballot), ballot.judge("bob"), vote("ann")) != mine.body["commitment"]
    assert commitment(NONCE, "ab" * 32, thing(ballot), ballot.judge("ann"), vote("ann")) != mine.body["commitment"]


def test_every_ballot_is_another_one_also_about_the_same_thing(fresh, keys):
    fresh.fresh(names=("ann",))
    fresh.fresh(names=("ann",))
    one, two = (fresh.look(n)[2].record for n in (1, 2))
    assert (one.chain, two.chain) == ("ballot-1", "ballot-2") and one.mark != two.mark and one.body["question"] == two.body["question"]
    mine, _ = fresh.cast(1, "ann", keys / "ann", vote("ann"))
    by_hand(fresh, "lock", mine.body, keys / "ann", n=2)                        # a vote for the first, handed in at the second
    text, found = fresh.show(2)
    assert "record 2 belongs to another ballot" in said(found) and found.code == 1
    with pytest.raises(Changed):
        fresh.cast(2, "ann", keys / "ann", vote("ann"))


def plain_file(path, tag="a tag", change=lambda f: None):
    import hashlib
    votes = [{"seat": s, "vendor": f"v-{s}", "model_id": f"m-{s}", "cli_version": "1.0", "reasoning_effort": None, "packet_hash": "ab" * 32, "nonce": f"{i}0123456789abcdef" * 2,
              "vote_text": f"PASS\nIt works, says \u017c{s}."} for i, s in enumerate(("one", "two"), 1)]
    made = [{"seat": v["seat"], "commitment": hashlib.sha256(tag.encode() + b"\0" + json.dumps({k: x for k, x in v.items() if k != "seat"}, sort_keys=True, separators=(",", ":"),
                                                                                             ensure_ascii=False).encode()).hexdigest()} for v in votes]
    f = {"commitments": made, "openings": votes}
    change(f)
    path.write_text(json.dumps(f))
    return path


def test_the_plainer_form(tmp_path):
    from vault.votes_plain import check_plain
    text, c = check_plain(plain_file(tmp_path / "a"), "a tag", "ab" * 32)
    assert c == 0 and text.count(": fits:") == 2 and "holds neither the seat nor the ballot" in text

    def copy_of_one(f):                                                         # seat three hands in a copy of one's commitment and later opens it with one's words
        f["commitments"].append({**f["commitments"][0], "seat": "three"})
        f["openings"].append({**f["openings"][0], "seat": "three"})
    text, c = check_plain(plain_file(tmp_path / "b", change=copy_of_one), "a tag")
    assert c == 1 and text.count("COPY: the same commitment stands under") == 2 and text.count(": fits:") == 1
    for i, (tag, packet, change, why, want) in enumerate((
            ("another", "", lambda f: None, "is not what was committed", 1), ("a tag", "cd" * 32, lambda f: None, "about something else", 1),
            ("a tag", "", lambda f: f["openings"][0].update(vote_text="PASS\r\n"), "line ends other than LF", 1), ("a tag", "", lambda f: f["openings"].pop(), "NOT OPENED", 3),
            ("a tag", "", lambda f: f["openings"].append(f["openings"][0]), "opened more than once", 1), ("a tag", "", lambda f: f["commitments"].pop(), "never committed", 1),
            ("a tag", "", lambda f: f["commitments"].append({**f["commitments"][1], "commitment": "ab" * 32}), "more than one commitment", 1),
            ("a tag", "", lambda f: f["openings"][0].update(nonce="12ab"), "not at least 128 random bits", 1),
            ("a tag", "", lambda f: f["openings"][0].update(nonce=f["openings"][1]["nonce"]), "used more than once", 1))):
        text, c = check_plain(plain_file(tmp_path / f"c{i}", change=change), tag, packet)
        assert c == want and why in text, (why, text)
    for change in (lambda f: f.update(more=1), lambda f: f["openings"][0].update(vendor=1), lambda f: f["commitments"][0].update(commitment="x")):
        with pytest.raises(VaultError, match="is not a list of commitments"):
            check_plain(plain_file(tmp_path / "d", change=change), "a tag")
    with pytest.raises(VaultError, match="tag is missing"):
        check_plain(tmp_path / "a", "")
    assert "fits" in cli(mock.Mock(folder=tmp_path / "none"), "vote", "check-plain", tmp_path / "a", "--tag", "a tag")


# -- the first attack from outside: each of these was red at commit 8cf6b03 -----------------------------------------------------------------------------

def put_back(votes, copy_of):
    shutil.rmtree(votes.vault.folder)
    shutil.copytree(copy_of, votes.vault.folder)
    return Votes(Vault(votes.vault.folder))


def test_the_question_cannot_be_swapped_between_reading_and_voting(fresh, keys, tmp_path):
    fresh.fresh(names=("ann", "bob"), question="Is it free of errors that lose money?")
    line_read = fresh.look(1)[2].record
    fresh.receive(1, "ann", keys / "ann")
    shutil.rmtree(fresh.vault.folder / "votes"), shutil.rmtree(fresh.vault.folder / "history")
    v = Votes(Vault(fresh.vault.folder))
    v.new("Does it have errors that lose money?", thing_of(tmp_path / "thing.txt"), ["ready", "not ready"], [(n, keys / f"{n}.pub") for n in ("ann", "bob")], "olga", SOON)
    for step in (lambda: v.cast(1, "ann", keys / "ann", vote("ann")), lambda: v.receive(1, "ann", keys / "ann"), lambda: v.show(1, judge="ann", key=keys / "ann")):
        with pytest.raises(Changed, match="not the ballot that this judge has seen before"):
            step()
    with pytest.raises(Changed, match="is not the one in your line"):                       # a judge without that memory can bring the line itself
        v.cast(1, "bob", keys / "bob", vote("bob"), seen=(1, line_read.mark))
    said_so = " ".join(v.cast(1, "bob", keys / "bob", vote("bob"))[1])
    assert 'The question was "Does it have errors that lose money?" and your answer is "ready"' in said_so


def test_the_connector_knows_the_ballot_from_its_start(fresh, keys):
    from vault.votes_cli import judge_server
    fresh.fresh(names=("ann", "bob"))
    pytest.importorskip("mcp")
    judge_server(fresh.vault, 1, "ann", keys / "ann")
    assert json.loads((keys / "ann.ballots.json").read_text()) and len(fresh.chain(1).raws()) == 1          # remembered, and no receipt for a look that nobody took


def test_a_ballot_that_was_moved_is_still_known_by_its_first_record(locked, keys, tmp_path):
    shutil.copytree(locked.vault.folder, tmp_path / "older")
    locked.cast(1, "ann", keys / "ann", vote("ann"))
    older = Votes(Vault(tmp_path / "older"))
    with pytest.raises(Changed, match="not the ballot that this judge has seen before"):
        older.close(1), older.open(1, [keys / "ann"])


def test_a_vote_cannot_be_dropped_after_all_were_read(fresh, keys, tmp_path):
    dl = "2090-01-01T00:00:00Z"
    fresh.fresh(dl)
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    fresh.cast(1, "bob", keys / "bob", vote("bob"))
    shutil.copytree(fresh.vault.folder, tmp_path / "two")
    fresh.cast(1, "carol", keys / "carol", vote("carol", "not ready"))
    fresh.close(1)
    fresh.open(1, [keys / "ann", keys / "bob", keys / "carol"])
    last = fresh.chain(1).records()[-1]
    assert fresh.line == f"{last.n}:{last.mark}"
    v = put_back(fresh, tmp_path / "two")
    a, b, c = at("2090-01-01T00:00:01Z")
    with a, b, c:
        v.close(1)
        for name in ("ann", "bob"):
            with pytest.raises(Changed, match="an older copy was put back"):
                v.open(1, [keys / name])


def test_a_judges_tool_that_cannot_remember_does_nothing(fresh, keys):
    fresh.fresh()
    (keys / "ann.ballots.json").write_text("{}x")
    with pytest.raises(VaultError, match="is damaged"):
        fresh.cast(1, "ann", keys / "ann", vote("ann"))
    with mock.patch("vault.votes.write", side_effect=OSError("read-only")), pytest.raises(VaultError, match="without that nothing goes on"):
        fresh.cast(1, "bob", keys / "bob", vote("bob"))
    assert len(fresh.chain(1).raws()) == 1


def closing_by_hand(fresh, dl, locks):
    chain = fresh.chain(1)
    return chain.add({**chain.draft("closed", {"ballot": fresh.look(1)[2].record.mark, "why": "deadline", "locks": locks}), "ts": dl})


def test_no_vote_is_opened_while_the_deadline_is_still_to_come(fresh, keys):
    dl = V.when("2h")
    fresh.fresh(dl)
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    closing_by_hand(fresh, dl, [2])
    with pytest.raises(VaultError, match="by this machine's clock that is still to come"):
        fresh.open(1, [keys / "ann"])


def test_a_closing_minutes_before_the_deadline_is_named_first(fresh, keys, tmp_path):
    dl = V.when("9m")
    fresh.fresh(dl, open_within="365d")
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    closing_by_hand(fresh, dl, [2])
    assert "WARNING: this ballot is closed although" in " ".join(fresh.cast(1, "bob", keys / "bob", vote("bob"))[1])
    a, b, c = at(V.when("1d"))                                              # later, when the clock says nothing any more
    with a, b, c:
        fresh.open(1, [keys / "ann"])
        for text, found in (fresh.show(1), reader(fresh, tmp_path, keys)):
            assert "CLOSED TOO EARLY, AS IT LOOKS" in "\n".join(text.split("\n")[:3]) and found.code == 3
            assert "was sealed already on" in text and "record 4 comes after the closing and is dated" in text and "still to come" not in text


def test_what_stands_in_a_key_file_names_nobody(fresh, keys, tmp_path):
    """ann's key says inside that it is bob's, and the organiser invites it as bob. The reader has all the true keys."""
    kind, key, _ = (keys / "ann.pub").read_text().split()
    (keys / "ann.pub").write_text(f"{kind} {key} bob@laptop\n")
    fresh.new("Is it ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [("bob", keys / "ann.pub")], "olga")
    fresh.cast(1, "bob", keys / "ann", vote("bob"))
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    text, _ = reader(fresh, tmp_path, keys, ("ann", "bob"))
    assert "the key of bob here is NOT the one that you have under that name" in text and '"ready": 0' in text
    assert "bob (you call this key ann)" in reader(fresh, tmp_path, keys, ("ann",))[0]


def test_nobody_is_called_a_cheat_for_a_record_that_came_while_somebody_looked(fresh, keys):
    fresh.fresh()
    chain, real, added = fresh.chain(1), Chain.raws, []

    def raws(self):
        out = real(self)
        if not added:                                                       # right after the records were read, another judge votes
            added.append(1)
            fresh.cast(1, "ann", keys / "ann", vote("ann"))
        return out
    with mock.patch.object(Chain, "raws", raws):
        assert not chain.check()[1].changed
    assert added


def test_votes_and_sessions_wait_for_each_other(vault, keys, log):
    """There is one lock for a vault. Whoever holds it for one part keeps every step of the others out, readers too."""
    v = Votes(vault)
    v.new("Is it ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [("ann", keys / "ann.pub")], "olga")
    other = Vault(vault.folder)
    steps = [lambda: Votes(other).cast(1, "ann", keys / "ann", vote("ann")), lambda: Votes(other).show(1), lambda: Votes(other).list(), other.left_over,
             lambda: Votes(other).new("Another question then?", {"commit": "cd" * 20}, ["ready", "not ready"], [("ann", keys / "ann.pub")], "olga"),
             lambda: other.ballots()[0].append("note", {})]                                              # the last one spoils the ballot: it is about the lock alone
    for step in steps:
        done = threading.Event()
        t = threading.Thread(target=lambda: (step(), done.set()))
        with vault.lock():
            t.start()
            assert not done.wait(0.7), "it did not wait"
        t.join(30)
        assert done.is_set()
    with Votes(vault).turn(2):                                                  # and the other way round
        t = threading.Thread(target=lambda: other.start(log))
        t.start()
        t.join(0.7)
        assert t.is_alive() and not vault.sessions()
    t.join(30)
    assert len(vault.sessions()) == 1
    assert not list(vault.folder.glob("votes/**/lock"))                          # and there is no second lock that somebody could hold instead


def test_nobody_writes_while_a_ballot_is_shown(fresh, keys):
    """What a report reads first and last has to be of one moment."""
    fresh.fresh()
    done, real = threading.Event(), V.weights
    t = threading.Thread(target=lambda: (Votes(Vault(fresh.vault.folder)).cast(1, "ann", keys / "ann", vote("ann")), done.set()))

    def halfway(*args):
        t.start()
        assert not done.wait(1.5), "a vote was locked in the middle of the report"
        return real(*args)
    with mock.patch.object(V, "weights", halfway):
        fresh.show(1)
    t.join(30)
    assert done.is_set()


def test_votes_sessions_and_readers_at_once_see_no_loss(vault, keys, log):
    names, stop, bad = ("ann", "bob", "carol", "dave"), threading.Event(), []

    def voting():
        try:
            for i in range(3):
                v = Votes(Vault(vault.folder))
                v.new(f"Is it ready to go out, number {i}?", {"commit": f"{i:040x}"}, ["ready", "not ready"], [(n, keys / f"{n}.pub") for n in names], "olga")
                for n in names:
                    v.cast(i + 1, n, keys / n, vote(n))
                v.close(i + 1)
                v.open(i + 1, [keys / n for n in names])
        except Exception as exc:
            bad.append(repr(exc))

    def locking():
        try:
            s = vault.start(log)
            while not stop.is_set():
                with log.open("a") as f:
                    f.write(line("one more step"))
                Vault(vault.folder).add(s)
        except Exception as exc:
            bad.append(repr(exc))

    def looking():
        looks = 0
        while not stop.is_set() or not looks:
            looks += 1
            v = Votes(Vault(vault.folder))
            bad.extend(said(f) for f in (v.vault.left_over(), v.list()[1], *(v.show(int(c.folder.name))[1] for c in v.vault.ballots()), *map(v.vault.verify, v.vault.sessions())) if f.changed)
    threads = [threading.Thread(target=f) for f in (locking, looking)]
    writer = threading.Thread(target=voting)
    for t in [writer, *threads]:
        t.start()
    writer.join(90)
    stop.set()
    for t in threads:
        t.join(30)
    assert not bad and not writer.is_alive() and len(vault.ballots()) == 3


def test_a_judge_who_floods_a_ballot_is_named(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    mark = fresh.look(1)[2].record.mark
    for i in range(6):
        by_hand(fresh, "lock", {"ballot": mark, "judge": "bob", "commitment": f"{i:064x}", "envelope": f"{i:0{V.ENVELOPE}}", "compared": False}, keys / "bob")
    by_hand(fresh, "lock", {"ballot": mark, "judge": "bob", "commitment": "ab" * 32, "envelope": "x" * 1_000_000, "compared": False}, keys / "bob")
    by_hand(fresh, "lock", {"ballot": mark, "judge": "bob", "print": "x"}, keys / "bob")
    by_hand(fresh, "lock", {"ballot": mark, "judge": "ann", "print": "x"}, keys / "bob")               # and nobody can put it on somebody else
    why = code(fresh)[2]
    assert "record 9 is not a record of a ballot as this tool writes it: bob wrote it" in why and "record 10 is not a record of a ballot as this tool writes it\n" in why + "\n"
    assert "record 7 is one more vote of bob than the 5" in why and "record 8 has an envelope that this tool does not make: bob wrote it" in why
    with pytest.raises(Changed, match="one more vote of bob"):
        fresh.give(1, "never")


def test_a_signature_as_long_as_a_book_is_not_looked_at(fresh, keys):
    fresh.fresh()
    chain = fresh.chain(1)
    draft = Memory(fresh.vault.folder, None).sign(chain.draft("shown", {"ballot": fresh.look(1)[2].record.mark, "judge": "ann", "thing": thing(fresh.look(1)[2]), "delivered": True}), keys / "ann")
    chain.add({**draft, "sig": draft["sig"] + "\n" * 5000})
    assert "record 2 is not signed" in code(fresh)[2]


def test_a_judge_cannot_say_that_somebody_else_opened_with_it(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    ballot = fresh.look(1)[2]
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    fresh.cast(1, "bob", keys / "bob", vote("bob"), nonce=NONCE)
    fresh.close(1)
    fresh.open(1, [keys / "ann"])
    by_hand(fresh, "opening", {"ballot": ballot.record.mark, "judge": "bob", "lock": 3, "vote": vote("bob"), "nonce": NONCE, "together": [2, 3]}, keys / "bob")
    assert code(fresh)[0] == 0 and "opened by one command" not in fresh.show(1)[0]


def test_judges_cannot_signal_by_voting_twice(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    ballot = vote("ann", "not ready")
    _, out = talk(fresh.vault, "ann", keys / "ann", *[("cast_vote", {k: ballot[k] for k in ("answer", "reasons", "model")})] * 2)
    assert not out[0][0] and out[1][0] and "only the first counts" in out[1][1] and len(fresh.chain(1).raws()) == 2
    fresh.cast(1, "ann", keys / "ann", ballot)                                  # with a shell it can be done, and nobody is told before the closing
    assert "SECOND VOTE" not in fresh.show(1, judge="bob", key=keys / "bob")[0]
    fresh.cast(1, "bob", keys / "bob", vote("bob"))
    fresh.close(1)
    assert "SECOND VOTE" in fresh.show(1)[0] and "by voting once or twice" in fresh.show(1)[0]


def test_the_report_says_whose_program_compared_the_thing(fresh, keys, tmp_path):
    fresh.fresh(names=("ann", "bob"))
    fresh.cast(1, "ann", keys / "ann", vote("ann"), thing_of(tmp_path / "thing.txt"))
    fresh.cast(1, "bob", keys / "bob", vote("bob"))
    fresh.close(1)
    fresh.open(1, [keys / "ann", keys / "bob"])
    assert "that bob judged this very thing: no program compared what they were given" in fresh.show(1)[0]


def test_signs_that_show_as_nothing_and_answers_that_look_the_same(vault, keys):
    from vault.base import one_line
    assert one_line("ready?" + "\u2800" * 60 + "RESULT\u3164\u115f\u1160\uffa0fine", 100) == "ready? RESULT fine"
    v = Votes(vault)
    good = {"question": "Is it ready to go out?", "thing": {"commit": "ab" * 20}, "judges": [("ann", keys / "ann.pub")], "organiser": "olga"}
    for bad in (["ready", "not ready", "not r\u0435ady"], ["yes", "\uff39ES"], ["ea", "\u0435\u0430"], ["ready", "abstain"]):
        with pytest.raises(VaultError):
            v.new(answers=bad, **good)
    r = v.new(answers=["\u0434\u0430", "\u043d\u0435\u0442"], **good)               # one alphabet, whichever
    for odd in (["ready", "not re\u200bady", "not ready"], ["ready", "r\u0435ady"]):
        chain = Chain(vault.folder / "votes/000009", "ballot-9", vault.sealer)
        chain.append("ballot", {**r.body, "answers": odd})
        assert "is not a ballot as this tool writes it" in said(v.show(9)[1])
        shutil.rmtree(chain.folder)


def test_asked_before_cannot_be_left_out_and_a_secret_in_the_question_is_named(vault, keys):
    v = Votes(vault)
    good = {"thing": {"commit": "ab" * 20}, "answers": ["yes", "no"], "judges": [("ann", keys / "ann.pub")], "organiser": "olga"}
    r = v.new("Is DB_PASSWORD=blue-Lamp-42 still used?", **good)
    assert "blue-Lamp-42" not in r.body["question"] and "looked like a secret" in v.said[0]
    v.new("Is it ready to go out?", **{**good, "thing": {"commit": "cd" * 20}})
    assert not v.said
    Chain(vault.folder / "votes/000003", "ballot-3", vault.sealer).append("ballot", {**r.body, "earlier": []})
    text, found = v.show(3)
    assert "ASKED BEFORE" in text and found.code == 3 and "so it was left out" in found.open[0]
