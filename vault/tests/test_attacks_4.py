"""The fourth attack, on the blind votes: 3 findings. 6 of these 8 cases were red before the fixes. The other two show what was right already and has to stay so."""
import hashlib
import json
import os
from datetime import datetime, timedelta, timezone

import pytest

from vault import votes as V
from vault.base import VaultError
from vault.tests.test_sessions import said
from vault.tests.test_votes import at, first_keys, fresh, keys, made, locked, reader, vote  # noqa: F401
from vault.votes import out_of_envelope
from vault.votes_plain import check_plain

TAG, PACKET = "a tag", "ab" * 32


# -- 1: the plainer form: a seat that repeats the nonce of a vote it has read ---------------------------------------------------------------------------

def plain(text, vendor, nonce=""):
    return {"vendor": vendor, "model_id": f"m-{vendor}", "cli_version": "1", "reasoning_effort": "high", "packet_hash": PACKET, "nonce": nonce or os.urandom(32).hex(), "vote_text": text}


def committed(v):
    return hashlib.sha256(TAG.encode() + b"\0" + json.dumps(v, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()


def plain_check(tmp_path, made, opened):
    (tmp_path / "plain.json").write_text(json.dumps({"commitments": [{"seat": s, "commitment": c} for s, c in made], "openings": [{"seat": s, **o} for s, o in opened]}))
    return check_plain(tmp_path / "plain.json", TAG, PACKET)


def test_an_opening_that_does_not_fit_cannot_void_the_vote_whose_nonce_it_repeats(tmp_path):
    one, three = plain("NOT READY: negative amounts are rounded the wrong way", "one"), plain("READY: looks fine", "three")
    made = [("one", committed(one)), ("two", os.urandom(32).hex()), ("three", committed(three))]       # two commits to anything at all, and waits
    text, c = plain_check(tmp_path, made, [("one", one), ("three", three)])
    assert c == 3 and text.count(": fits:") == 2
    text, c = plain_check(tmp_path, made, [("one", one), ("three", three), ("two", plain("whatever", "two", one["nonce"]))])
    lines = text.split("\n")
    assert lines[0] == '"one": fits: "NOT READY: negative amounts are rounded the wrong way"' and lines[2].startswith('"three": fits:')
    assert "VOID: what was opened is not what was committed" in lines[1] and "VOID: its nonce was used more than once" in lines[1] and c == 1
    text, c = plain_check(tmp_path, made, [("one", one), ("three", three), ("two", plain("whatever", "two", one["nonce"])), ("two", plain("again", "two", three["nonce"]))])
    assert text.count(": fits:") == 2 and '"two": VOID: opened more than once' in text


def test_two_openings_that_fit_and_share_a_nonce_are_both_void_as_before(tmp_path):
    one = plain("READY", "one")
    two = plain("NOT READY", "two", one["nonce"])
    text, c = plain_check(tmp_path, [("one", committed(one)), ("two", committed(two))], [("one", one), ("two", two)])
    assert c == 1 and text.count("VOID: its nonce was used more than once") == 2 and "fits" not in text


# -- 2: the organiser names ordinary words as secrets, and so cuts them out of what a judge signs ---------------------------------------------------------

SAID = "It is not ready: a negative amount is rounded the wrong way, the refund test fails, and it must not go out."


def test_a_list_in_the_vault_folder_cannot_change_the_reasons_that_a_judge_locks(fresh, keys, tmp_path):
    fresh.fresh()
    session = fresh.vault.folder / "sessions" / "00000000deadbeef"
    session.mkdir(parents=True)
    (tmp_path / "words.txt").write_text("not ready\nwrong\nfails\nmust not\n")
    (session / "source.json").write_text(json.dumps({"known": str(tmp_path / "words.txt")}))
    with pytest.raises(VaultError, match="nothing was locked: your reasons hold a value that is named as a secret in this vault") as exc:
        fresh.cast(1, "ann", keys / "ann", vote("ann", "not ready", reasons=SAID))
    assert "[removed: a value you named #1]" in str(exc.value) and "tell the other judges" in str(exc.value)
    assert not fresh.look(1)[2].locks                                           # nothing is locked, so the judge can still vote, in words of its own
    (tmp_path / "words.txt").write_text("")
    r, words = fresh.cast(1, "ann", keys / "ann", vote("ann", "not ready", reasons=SAID), again=False)
    assert out_of_envelope(r.body["envelope"], keys / "ann")[1]["reasons"] == SAID and "looked like a secret" not in " ".join(words)


def test_a_real_secret_that_was_named_does_not_get_into_a_vote_either(fresh, keys, tmp_path):
    fresh.fresh()
    session = fresh.vault.folder / "sessions" / "00000000deadbeef"
    session.mkdir(parents=True)
    (tmp_path / "known.txt").write_text("blue-Lamp-42\n")
    (session / "source.json").write_text(json.dumps({"known": str(tmp_path / "known.txt")}))
    with pytest.raises(VaultError, match="nothing was locked") as exc:
        fresh.cast(1, "ann", keys / "ann", vote("ann", reasons="It is fine, but blue-Lamp-42 opens the door."))
    assert "blue-Lamp-42" not in str(exc.value) and not fresh.look(1)[2].locks
    r, _ = fresh.cast(1, "ann", keys / "ann", vote("ann"))
    assert out_of_envelope(r.body["envelope"], keys / "ann")[1]["reasons"] == vote("ann")["reasons"]


# -- 3: an unsigned record says that a vote was not opened in time, seconds after the closing --------------------------------------------------------------

def forged_timeout(locked, judge="carol"):
    closed = locked.close(1)
    ballot = locked.look(1)[2]
    lock, chain = ballot.of(judge), locked.chain(1)
    after = (datetime.strptime(ballot.until(), "%Y-%m-%dT%H:%M:%SZ") + timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    made = chain.add({**chain.draft("incident", {"ballot": ballot.record.mark, "judge": judge, "about": lock.record.n, "why": "timeout"}), "ts": after})
    return closed, lock, made, ballot.until(), after


def test_a_record_that_calls_a_vote_too_late_voids_nothing_while_the_time_runs(locked, keys, tmp_path):
    closed, lock, made, until, after = forged_timeout(locked)
    ballot = locked.look(1)[2]
    assert ballot.of("carol").void == "" and ballot.of("carol").waits and [r.n for r, _ in ballot.hasty] == [made.n]
    text, found = locked.show(1)
    assert found.code == 3 and not found.changed and f"carol: has locked a vote (record {lock.record.n})" in text and "Incident: record" not in text
    assert f"record {made.n} says that the vote in record {lock.record.n} was not opened in time, and is dated {after}. By the clock of this machine that time" in found.text()
    for name in ("ann", "bob", "carol"):                                        # no judge's tool opens on top of it, and none tells carol that its time is over
        with pytest.raises(VaultError, match=f"nothing was written: record {made.n} .*the vote of carol in record {lock.record.n} was not opened in time.*can be opened until {until}") as exc:
            locked.open(1, [keys / name])
        assert "nothing left to open" not in str(exc.value) and "can no longer be opened" not in str(exc.value)
    assert locked.chain(1).records()[-1].n == made.n
    text, found = reader(locked, tmp_path, keys)
    assert "By the clock of this machine that time" in found.text() and found.code == 3 and "Incident: record" not in text


def test_once_the_time_is_over_the_same_record_is_the_incident_that_it_was(locked, keys):
    closed, lock, made, until, after = forged_timeout(locked)
    a, b, c = at(after)
    with a, b, c:
        ballot = locked.look(1)[2]
        assert ballot.of("carol").void == "timeout" and ballot.of("carol").incident.n == made.n and not ballot.hasty
        assert "was sealed already on" in locked.show(1)[1].text()              # and its seal still says that it was written before that


def test_a_closing_dated_ahead_of_the_clock_does_not_help_that_record(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    for name in ("ann", "bob"):
        fresh.cast(1, name, keys / name, vote(name))
    ballot, chain = fresh.look(1)[2], fresh.chain(1)
    ahead = [(datetime.now(timezone.utc) + timedelta(minutes=m, seconds=x)).strftime("%Y-%m-%dT%H:%M:%SZ") for m, x in ((10, 0), (10 + V.OPEN_WITHIN, 1))]
    chain.add({**chain.draft("closed", {"ballot": ballot.record.mark, "why": "all in", "locks": [2, 3]}), "ts": ahead[0]})
    made = chain.add({**chain.draft("incident", {"ballot": ballot.record.mark, "judge": "bob", "about": 3, "why": "timeout"}), "ts": ahead[1]})
    for name in ("ann", "bob"):
        with pytest.raises(VaultError, match=f"nothing was written: record {made.n} .*the vote of bob in record 3 was not opened in time") as exc:
            fresh.open(1, [keys / name])
        assert "can no longer be opened" not in str(exc.value)
    assert chain.records()[-1].n == made.n


def test_without_that_record_everybody_opens_in_time(locked, keys):
    locked.close(1)
    for name in ("ann", "bob", "carol", "dave"):
        assert locked.open(1, [keys / name])[0] == [name]
    assert locked.show(1)[1].code == 0
