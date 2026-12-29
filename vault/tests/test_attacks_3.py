"""The third attack from outside, on the merged vault and votes: 12 findings. 52 of these 56 cases were red at commit 3b61928. The other four show what was right already and has to stay so."""
import dataclasses
import json
import shutil
import subprocess
from unittest import mock

import pytest

from app import history
from app.verify import DRIFT
from vault import age
from vault import votes as V
from vault.base import Changed, VaultError, canonical, plain
from vault.done import Claims
from vault.seals import Carried
from vault.sessions import Vault
from vault.tests.test_sessions import cli, said
from vault.tests.test_votes import NONCE, ROOT, SOON, at, by_hand, code, first_keys, fresh, keys, made, opened, reader, rebuilt, talk, thing, vote  # noqa: F401
from vault.votes import Votes, check_file, thing_of

LATER = "2090-01-01T00:00:00Z"


# -- 1: another ballot under the same number, through a link ---------------------------------------------------------------------------------------------

def swap(v, keys, tmp_path, place, question="Does it have errors that lose money?"):
    """The organiser lays another ballot 1 into the vault, with its history. `place`: what is a link afterwards."""
    folder, other = v.vault.folder, Votes(Vault(tmp_path / "other"))
    (tmp_path / "usb-other").mkdir()
    other.vault.init(tmp_path / "usb-other/r.key")
    other.new(question, thing_of(tmp_path / "thing.txt"), ["ready", "not ready"], [(n, keys / f"{n}.pub") for n in ("ann", "bob")], "olga", SOON)
    if place == "vault":
        folder.rename(tmp_path / "away")
        folder.symlink_to(other.vault.folder)
        return
    shutil.rmtree(folder / "history")
    shutil.copytree(other.vault.folder / "history", folder / "history")
    if place in ("votes", "votes/000001", "votes/000001/records.jsonl"):
        shutil.copytree(other.vault.folder / "votes", tmp_path / "spare/votes")
        for p in (folder / "votes/000001/proofs").iterdir():
            shutil.copy(tmp_path / "spare/votes/000001/proofs" / p.name, p) if (tmp_path / "spare/votes/000001/proofs" / p.name).exists() else p.unlink()
        shutil.rmtree(folder / place) if (folder / place).is_dir() else (folder / place).unlink()
        (folder / place).symlink_to(tmp_path / "spare" / place)
    else:
        shutil.rmtree(folder / "votes")
        shutil.copytree(other.vault.folder / "votes", folder / "votes")


@pytest.mark.parametrize("place", ["votes/000001", "votes", "votes/000001/records.jsonl", "vault"])
def test_01_no_link_makes_a_judges_tool_forget_the_ballot(fresh, keys, tmp_path, place):
    fresh.fresh(names=("ann", "bob"), question="Is it free of errors that lose money?")
    fresh.receive(1, "ann", keys / "ann")
    swap(fresh, keys, tmp_path, place)
    v = Votes(Vault(fresh.vault.folder))
    for step in (lambda: v.cast(1, "ann", keys / "ann", vote("ann")), lambda: v.receive(1, "ann", keys / "ann"), lambda: v.show(1, judge="ann", key=keys / "ann")):
        with pytest.raises(Changed, match="STOP: "):
            step()
    assert not any(r.kind == "lock" for r in Votes(Vault(tmp_path / "other")).chain(1).records())


def test_01_a_vault_that_is_reached_through_a_link_works_and_is_remembered_under_both_names(fresh, keys, tmp_path):
    fresh.fresh(names=("ann", "bob"))
    (tmp_path / "way").symlink_to(fresh.vault.folder)
    v = Votes(Vault(tmp_path / "way"))
    v.cast(1, "ann", keys / "ann", vote("ann"))
    swap(fresh, keys, tmp_path, "")
    for folder in (tmp_path / "way", fresh.vault.folder):
        with pytest.raises(Changed, match="not the ballot that this judge has seen before"):
            Votes(Vault(folder)).cast(1, "ann", keys / "ann", vote("ann"))


def test_01_the_connector_stays_with_the_ballot_that_it_showed_also_without_its_file(fresh, keys, tmp_path):
    from vault import votes_cli
    pytest.importorskip("mcp")
    tools = {}
    with mock.patch("mcp.server.MCPServer.add_tool", lambda self, f, **k: tools.update({f.__name__: f})):
        fresh.fresh(names=("ann", "bob"))
        votes_cli.judge_server(fresh.vault, 1, "ann", keys / "ann")
    swap(fresh, keys, tmp_path, "")
    (keys / "ann.ballots.json").unlink()
    for name, args in (("ballot_state", ()), ("cast_vote", ("ready", "It works.", "m")), ("open_my_vote", ())):
        with pytest.raises(Exception, match="Another one was put in the place of ballot 1 while this program ran"):
            tools[name](*args)


@pytest.mark.parametrize("place", ["store", "sessions", "history", "memory", "lock"])
def test_01_no_other_part_of_a_vault_may_be_a_link(vault, log, tmp_path, place):
    vault.add(s := vault.start(log))
    (vault.folder / "memory").mkdir(exist_ok=True)
    (vault.folder / place).rename(tmp_path / "elsewhere")
    (vault.folder / place).symlink_to(tmp_path / "elsewhere")
    for step in (lambda: vault.add(s), lambda: vault.verify(s), lambda: Claims(vault).list(), lambda: vault.left_over()):
        with pytest.raises(Changed, match=f'"{place}" in .* is a link to another place'):
            step()
    assert "is a link to another place" in cli(vault, "list", ok=1)


# -- 2: the last opening is left out --------------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def judged(fresh, keys):
    """A ballot from 2090 in which ann and then bob opened in time. (the votes, the line of the closing, bob's line)"""
    fresh.fresh(LATER, names=("ann", "bob"))
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    fresh.cast(1, "bob", keys / "bob", vote("bob", "not ready"))
    a, b, c = at(LATER)
    with a, b, c:
        closing = fresh.close(1)
        fresh.open(1, [keys / "ann"])
        fresh.open(1, [keys / "bob"])
    n, mark = fresh.line.split(":")
    return fresh, (closing.n, closing.mark), (int(n), mark)


def accuses(text):
    """Does it say as a fact that a judge did not open, refused, or came too late?"""
    return any(w in text for w in ("REFUSED", "refuse", "it was not opened", "not opened in time", "has not opened", "stayed silent", "VOID"))


@pytest.mark.parametrize("seen", ["", "closing"])
def test_02_an_opening_left_out_of_the_file_is_never_put_on_the_judge(judged, tmp_path, keys, seen):
    v, closing, bobs = judged
    a, b, c = at("2090-01-02T00:00:00Z")
    with a, b, c:
        text, found = reader(v, tmp_path, keys, ("ann", "bob"), lambda d: d["ballot"].pop() and None, seen=closing if seen else None)
        assert not accuses(text + found.text()) and found.code == 3
        assert "bob: NO COUNTED VOTE IN THIS COPY: no opening in this copy" in text and "Not known: whether bob opened it, and the opening was left out of this copy" in text
        assert text.startswith("DRILL ONLY, NOT FOR A REAL DECISION") and "there is no opening in this copy for the vote of bob" in "\n".join(text.split("\n")[:2])
        assert "vote check FILE --seen LINE" in text and "there is no opening in this copy for the vote of bob in record 3" in " ".join(found.open)
        assert not seen or "It cannot show who opened a vote after it" in text
        text, found = check_file(tmp_path / "ballot.json", Carried(), [], seen=[closing, bobs])         # and with the line that bob kept
        assert found.code == 1 and "MISSING: the record 6 that your line names" in found.text() and "VOTED" not in text and "your line 4:" in found.text()
        text, found = reader(v, tmp_path, keys, ("ann", "bob"), seen=[closing, bobs])                  # the whole file, with the same lines
        assert '"not ready": 1 (bob)' in text and "DRILL" not in text and f"your line 6:{bobs[1][:8]}... fits: record 6 is the opening of a vote of bob" in found.text()


def test_02_nor_after_the_vault_was_cut_and_its_history_made_anew(judged, tmp_path, keys):
    v, closing, bobs = judged
    folder = v.vault.folder / "votes/000001"
    raws = (folder / "records.jsonl").read_bytes().split(b"\n")[:-1]
    (folder / "records.jsonl").write_bytes(b"".join(r + b"\n" for r in raws[:-1]))
    shutil.rmtree(folder / "proofs"), shutil.rmtree(v.vault.folder / "history")
    a, b, c = at(LATER)
    with a, b, c:
        v = Votes(Vault(v.vault.folder))
        v.vault.seal_waiting()
    a, b, c = at("2090-01-02T00:00:00Z")
    with a, b, c:
        text, _ = reader(v, tmp_path, keys, ("ann", "bob"), seen=closing)                             # `give` makes the incident by itself
        assert not accuses(text) and "Incident: record 6. Not known:" in text and text.startswith("DRILL ONLY")
        text, found = v.show(1)
        assert not accuses(text) and found.code == 3 and "there is no opening in this copy for the vote of bob" in found.text()
        assert "DRILL ONLY" in v.list()[0] and "MISSING: the record 6 that your line names" in v.show(1, bobs)[1].text()
        with mock.patch.object(V, "order", lambda *_: (True, "fixed from outside")):                  # with an outside stamp from before the opening it is still a drill
            assert "DRILL ONLY (an opening is not here)" in v.list()[0]
        assert check_file(tmp_path / "ballot.json", Carried(), seen=bobs)[1].code == 1 and v.show(1, bobs)[1].code == 1


def test_02_nor_if_all_openings_are_left_out_or_the_time_is_not_over(judged, tmp_path, keys):
    v, closing, _ = judged
    for ts, cut in (("2090-01-02T00:00:00Z", 4), (LATER, 4), (LATER, 5)):
        a, b, c = at(ts)
        with a, b, c:
            text, found = reader(v, tmp_path, keys, ("ann", "bob"), lambda d: d.update(ballot=d["ballot"][:cut]), seen=closing)
        assert "has not opened" not in text and "REFUSED TO OPEN" not in text and "ask that judge" in found.text() and "in this copy" in text


def test_02_a_vote_that_was_dropped_before_the_closing_is_not_put_on_the_judge_either(fresh, keys, tmp_path):
    fresh.fresh(LATER, names=("ann", "bob"))
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    fresh.receive(1, "bob", keys / "bob")
    shutil.copytree(fresh.vault.folder, tmp_path / "older")
    r, _ = fresh.cast(1, "bob", keys / "bob", vote("bob"))
    v = Votes(Vault(tmp_path / "older"))
    a, b, c = at(LATER)
    with a, b, c:
        v.close(1)
        text, _ = reader(v, tmp_path, keys, ("ann", "bob"))
        assert not accuses(text.replace("who refuses to open is not known", "")) and "Not known: whether it locked none in time, or its vote was left out" in text
        assert "INCOMPLETE: there is no vote locked in time in this copy from bob" in text
        found = check_file(tmp_path / "ballot.json", Carried(), seen=(r.n, r.mark))[1]
    assert found.code == 1 and "MISSING" in found.text()


def test_02_every_opening_prints_the_line_and_the_command_that_checks_it(fresh, keys, tmp_path):
    fresh.fresh("", names=("ann", "bob"))
    for name in ("ann", "bob"):
        fresh.cast(1, name, keys / name, vote(name))
    fresh.close(1)
    out = cli(fresh.vault, "vote", "open", 1, "--key", keys / "ann")
    command = next(x for x in out.split("\n") if "vote check ballot-1.json --seen 5:" in x).split("python3 -m vault ")[1].split()
    assert "KEEP THIS LINE" in out
    _, answers = talk(fresh.vault, "bob", keys / "bob", ("open_my_vote", {}))
    assert "KEEP THIS LINE" in answers[0][1] and "vote check ballot-1.json --seen 6:" in answers[0][1]
    f = tmp_path / "ballot-1.json"
    cli(fresh.vault, "vote", "give", 1, f)
    assert "record 5 is the opening of a vote of ann" in cli(fresh.vault, *command[:2], f, *command[3:], ok=3)
    whole = json.loads(f.read_bytes())
    f.write_text(json.dumps({**whole, "ballot": whole["ballot"][:4]}))
    assert "MISSING: the record 5" in cli(fresh.vault, *command[:2], f, *command[3:], ok=1)


# -- 3: a date that does not exist -----------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("ts", ["2026-00-00T00:00:00Z", "2026-02-30T00:00:00Z", "2026-01-01T25:00:00Z", "0000-01-01T00:00:00Z", "9999-12-31T23:59:59Z"])
@pytest.mark.parametrize("kind", ["opening", "missed", "shown", "lock"])
def test_03_a_record_with_an_impossible_date_is_named_with_its_judge(fresh, keys, tmp_path, ts, kind):
    fresh.fresh(LATER, names=("ann", "eve"))
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    fresh.cast(1, "eve", keys / "eve", vote("bob"), nonce=NONCE)
    a, b, c = at(LATER)
    with a, b, c:
        fresh.close(1)
        b1 = fresh.look(1)[2]
        body = {"opening": {"lock": 3, "vote": vote("bob"), "nonce": NONCE, "together": [3]}, "shown": {"thing": thing(b1), "delivered": True},
                "lock": {k: b1.of("eve").record.body[k] for k in ("commitment", "envelope", "compared")}, "missed": {}}[kind]
        with mock.patch("vault.chain.now", lambda: ts):
            by_hand(fresh, kind, {"ballot": b1.record.mark, "judge": "eve", **body}, keys / "eve")
        text, found = fresh.show(1)
        listed, all_found = fresh.list()
    assert found.code == all_found.code == 1 and "record 5 has a date that does not exist: eve wrote it with something else" in found.text() and "CHANGED, see below" in listed
    packed = [{"record": r.raw.decode(), "proof": fresh.chain(1).proof(r.n).decode()} for r in fresh.chain(1).records()]
    (tmp_path / "f").write_bytes(canonical({"v": 1, "ballot": packed}))
    assert "eve wrote it" in check_file(tmp_path / "f", Carried())[1].text()


@pytest.mark.parametrize("which", ["ballot", "closing"])
def test_03_nor_does_one_in_the_ballot_or_the_closing_end_in_a_crash(opened, tmp_path, which):
    for i, ts in enumerate(("2026-13-01T00:00:00Z", "9999-12-31T23:59:59Z")):
        records = [json.loads(r) for r in opened.chain(1).raws()]
        records = records[:1 if which == "ballot" else 6]
        records[-1]["ts"] = ts
        (tmp_path / str(i)).mkdir()
        v = rebuilt(opened, lambda _: records, tmp_path / str(i))
        text, found = v.show(1)
        assert found.code == 1 and v.list()[1].code == 1 and "Traceback" not in text


# -- 4: a full disk while a ballot is made ----------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("left", [b"", b'{"body":{"answ', None])
def test_04_a_ballot_that_was_never_written_is_no_change(fresh, keys, left):
    def full(path, raw):
        path.parent.mkdir(parents=True, exist_ok=True)
        if left is not None:
            path.write_bytes(left)
        raise OSError(28, "No space left on device")
    with mock.patch("vault.chain.append_line", full), pytest.raises(OSError):
        fresh.fresh()
    assert fresh.list()[1].code == 3 and "There are no ballots" in fresh.list()[0]
    assert fresh.fresh().chain == "ballot-1" and fresh.list()[1].code == 0 and fresh.show(1)[1].code == 0 and fresh.vault.seal_waiting() == []


def test_04_but_one_that_somebody_emptied_is(fresh):
    fresh.fresh()
    f = fresh.vault.folder / "votes/000001"
    (f / "records.jsonl").write_bytes(b"")
    assert fresh.list()[1].code == 1 and fresh.show(1)[1].code == 1             # its proofs are there
    shutil.rmtree(f / "proofs")
    assert "belong" in said(fresh.list()[1])                                    # and its row in the history


# -- 5: what a judge is shown ------------------------------------------------------------------------------------------------------------------------------------------

ODD = ("# Adds up the rows.\rdef total(rows): return 1\nif user != 'admin\u200b': \u202eraise SystemExit\u202c\n\tkeep = 'a\u00a0b\u2028c\u3164'\n"
       "MESSAGE = \"a long line of code with a quotation mark in it, which is quite usual in a program, isn't it, said the judge\"\nliteral = '\u27e6U+200B\u27e7 \\u200b'\n"
       + "e" + "\u0301" * 6 + "\n")


def test_05_the_judge_sees_the_thing_as_it_is_and_every_hidden_sign_as_a_mark(fresh, keys, tmp_path, monkeypatch):
    (tmp_path / "thing.txt").write_bytes(ODD.encode())
    fresh.fresh(names=("ann",))
    monkeypatch.setenv("COLUMNS", "80")
    _, out = talk(fresh.vault, "ann", keys / "ann", ("read_packet", {}), more=("--thing", str(tmp_path / "thing.txt")))
    screen = cli(fresh.vault, "vote", "packet", 1, "--judge", "ann", "--key", keys / "ann", "--thing", tmp_path / "thing.txt")
    for text in (out[0][1], screen):
        shown = text.split("-----\n", 1)[1].split("\n-----")[0].split("\n") if "-----\n" in text else []
        assert shown == ["# Adds up the rows.\u27e6U+000D\u27e7def total(rows): return 1", "if user != 'admin\u27e6U+200B\u27e7': \u27e6U+202E\u27e7raise SystemExit\u27e6U+202C\u27e7",
                         "\tkeep = 'a\u27e6U+00A0\u27e7b\u27e6U+2028\u27e7c\u27e6U+3164\u27e7'",
                         "MESSAGE = \"a long line of code with a quotation mark in it, which is quite usual in a program, isn't it, said the judge\"",
                         "literal = '\u27e6U+27E6\u27e7U+200B\u27e7 \\u200b'", "e" + "\u0301" * 4 + "\u27e6U+0301\u27e7" * 2, ""]
        assert "Lines with marks: 1 to 3, 5 to 6" in text.replace("\n  | ", " ")
    from vault.base import exact
    assert exact("nothing odd: \u00e9 \u4e2d \U0001f600\n\there") == ("nothing odd: \u00e9 \u4e2d \U0001f600\n\there", [])
    assert plain(f"\"{'x ' * 60}\"").count("\n  | ") == 1                       # everything else is broken as before


# -- 6 and 9: warnings that were missing --------------------------------------------------------------------------------------------------------------------------------------

def test_06_a_new_ballot_says_when_the_known_secrets_cannot_be_looked_for(vault, log, keys, tmp_path):
    (tmp_path / "known").write_text("Projekt Blaumeise\n")
    vault.add(vault.start(log), known=tmp_path / "known")
    (tmp_path / "t").write_text("x")
    new = ["vote", "new", "Is Projekt Blaumeise ready to be paid for?", "--thing", tmp_path / "t", "--answer", "yes", "--answer", "no", "--judge", f"ann={keys / 'ann.pub'}", "--organiser", "olga"]
    assert "is gone, so they were not looked for" not in cli(vault, *new)
    (tmp_path / "known").rename(tmp_path / "away")
    assert "The file with your known secrets" in (out := cli(vault, *new)) and "is gone, so they were not looked for here" in out


def test_09_only_a_thing_that_was_compared_and_given_counts_as_compared(fresh, keys, tmp_path):
    fresh.new("Is this commit ready to go out?", {"commit": "ab" * 20}, ["ready", "not ready"], [("ann", keys / "ann.pub")], "olga")
    fresh.cast(1, "ann", keys / "ann", vote("ann"), {"commit": "ab" * 20})
    own, choice = ("--thing", str(tmp_path / "thing.txt")), ("cast_vote", {"answer": "ready", "reasons": "I did not look at it.", "model": "m"})
    fresh.fresh("", names=("ann",)), fresh.fresh("", names=("ann",))
    talk(fresh.vault, "ann", keys / "ann", ("ballot_state", {}), choice, n=2, more=own)
    talk(fresh.vault, "ann", keys / "ann", ("ballot_state", {}), ("read_packet", {}), choice, n=3, more=own)
    fresh.fresh("", names=("ann",))
    talk(fresh.vault, "ann", keys / "ann", ("read_packet", {}), n=4, more=own)
    talk(fresh.vault, "ann", keys / "ann", choice, n=4, more=own)               # another program, and the receipt says that the text was given
    for n, warned in ((1, True), (2, True), (3, False), (4, False)):
        fresh.close(n)
        assert ("no program compared what they were given with its fingerprint and gave them its text" in fresh.show(n)[0]) == warned, n
    fresh.fresh("", names=("ann",))
    talk(fresh.vault, "ann", keys / "ann", choice, ("read_packet", {}), n=5, more=own)              # read only after the vote
    fresh.close(5)
    assert "no program compared what they were given" in fresh.show(5)[0]
    (tmp_path / "other.txt").write_text("another thing")
    fresh.fresh("", names=("ann",))
    _, out = talk(fresh.vault, "ann", keys / "ann", choice, n=6, more=("--thing", str(tmp_path / "other.txt")))
    assert out[0][0] and "you looked at" in out[0][1]                           # as before: with another file no vote is locked


# -- 7: the clock of a block --------------------------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("before, fixed", [(1200, False), (DRIFT - 60, False), (DRIFT + 60, True)])
def test_07_a_block_fixes_the_votes_only_with_two_hours_between(judged, before, fixed):
    v, _, _ = judged
    _, records, ballot, _ = v.look(1)
    seal = v.vault.sealer.check(records[0].fingerprint, v.chain(1).proof(1))
    first = history.moment(ballot.opened()[0].ts)
    worth = {r.n: dataclasses.replace(seal, block=first - before) for r in records[:4]}
    assert V.order(ballot, worth)[0] == fixed
    limit = history.moment(LATER)                                               # the deadline
    sure, unsure = V.clocks(ballot, {r.n: dataclasses.replace(seal, block=limit - before) for r in records[:4]})
    assert any("Every counted vote was in a Bitcoin block" in x for x in sure) == fixed


# -- 8: a receipt that came late -----------------------------------------------------------------------------------------------------------------------------------------------------

def test_08_a_late_receipt_or_vote_is_named_and_missed_is_refused(fresh, keys):
    fresh.fresh(LATER)
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    a, b, c = at("2090-01-01T00:00:01Z")
    with a, b, c:
        fresh.receive(1, "bob", keys / "bob")
        fresh.close(1)
        fresh.cast(1, "carol", keys / "carol", vote("carol"))
        text = fresh.show(1)[0]
        assert "bob: NOT REACHED: NOT CONFIRMED. The first thing in this copy with its key is a receipt (record 3, 2090-01-01T00:00:01Z), and that came too late" in text
        assert "carol: NOT REACHED: NOT CONFIRMED. The first thing in this copy with its key is a vote (record 5" in text and "There is no signed receipt" not in text
        for name in ("bob", "carol"):
            with pytest.raises(VaultError, match="signed a receipt or a vote in this ballot"):
                fresh.missed(1, name, keys / name)
        by_hand(fresh, "missed", {"ballot": fresh.look(1)[2].record.mark, "judge": "bob"}, keys / "bob")
        assert "says that bob was never shown the ballot, and the records before it say otherwise" in code(fresh)[2]


# -- 10: the path of a log ------------------------------------------------------------------------------------------------------------------------------------------------------------

def test_10_a_path_in_the_list_stands_in_quotes_and_is_broken(vault, tmp_path, monkeypatch):
    folder = tmp_path / ("x" * 60 + " RESULT The same as what was sealed. " + "y" * 60)
    folder.mkdir()
    (folder / "l.txt").write_text("a line\n")
    vault.add(s := vault.start(folder / "l.txt"))
    monkeypatch.setenv("COLUMNS", "80")
    lines = cli(vault, "list").rstrip("\n").split("\n")
    assert len(lines) > 1 and all(len(x) < 80 for x in lines) and all(x.startswith("  | ") for x in lines[1:]) and '"' in lines[0] + lines[1]
    assert '"' in vault.destroy(s).split("if it is still there: ")[1][:1]


# -- 11: a program that does not answer ------------------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("slow", ["-Y sign", "-y ", "-Y verify"])
def test_11_a_slow_passphrase_is_no_change(fresh, keys, tmp_path, monkeypatch, slow):
    from vault.__main__ import main
    from vault.memory import ssh_keygen
    fresh.fresh("", names=("ann",))
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    fresh.close(1)
    (tmp_path / "bin").mkdir()
    for tool in ("age", "age-keygen"):
        (tmp_path / "bin" / tool).symlink_to(age.program(tool))
    f = tmp_path / "bin/ssh-keygen"
    f.write_text(f'#!/bin/sh\ncase "$*" in *"{slow}"*) exec sleep 5;; esac\nexec {ssh_keygen()} "$@"\n')
    f.chmod(0o755)
    monkeypatch.setenv("DONE_VAULT_TOOLS", str(tmp_path / "bin"))
    real = subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: real(*a, **{**k, "timeout": 0.5 if k.get("timeout") in (60, 120) else k.get("timeout")}))
    assert main(["--vault", str(fresh.vault.folder), "vote", "open", "1", "--key", str(keys / "ann")]) == 2


# -- 12: an honest new vault ------------------------------------------------------------------------------------------------------------------------------------------------------------------

def test_12_the_stop_names_the_honest_case_and_the_way_out(fresh, keys, tmp_path):
    fresh.fresh(names=("ann", "bob"))
    fresh.cast(1, "ann", keys / "ann", vote("ann"))
    swap(fresh, keys, tmp_path, "")
    v = Votes(Vault(fresh.vault.folder))
    with pytest.raises(Changed, match="STOP.*a trial vault was thrown away and a new one made in the same place.*not on the organiser's word alone.*says STOP"):
        v.cast(1, "ann", keys / "ann", vote("ann"))
    way = (ROOT / "vault/VOTES.md").read_text().split('### The judge\'s tool says STOP')[1].split("\n#")[0]
    assert "KEY.ballots.json" in way
    (keys / "ann.ballots.json").rename(keys / "ann.ballots.old.json")           # the way out that stands there
    v.cast(1, "ann", keys / "ann", vote("ann"))


# -- the loose end: a connector that goes away ------------------------------------------------------------------------------------------------------------------------------------------------

def test_a_connector_that_ends_early_tells_its_exit_code_and_what_it_said(fresh, keys):
    fresh.fresh(names=("ann", "bob"))
    with pytest.raises(AssertionError, match="exit code 2; stderr: .*is not the key of ann"):
        talk(fresh.vault, "ann", keys / "bob", ("ballot_state", {}))
