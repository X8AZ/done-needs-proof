"""The sealed history: what is written, what goes out, and what each checker says. The stamping service is a stand-in
(fake_calendar.py) that the real opentimestamps library talks to. app/tests/cheats.py tries the cheats at every place."""

import io
import json
import os
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import pytest

from app import history, stamp, verify
from app.history import Seal, make_row, read_row, sha
from app.rules import BadConfig, read_config
from app.settings import Settings
from app.store import Store
from app.tests.site import ROOT, Site

pytest.importorskip("opentimestamps", reason=stamp.WHERE)
from app.tests.fake_calendar import FakeCalendar  # noqa: E402

BASE = {"work.py": "def f():\n    return 4\n", "show.py": "import work\nprint(work.f())\n", "claims.json": json.dumps(
    {"claims": [{"id": "A", "claim": "f is 4", "cmd": "python show.py", "expect": "4",
                 "control": {"file": "work.py", "find": "4", "replace": "5"}}]})}
needs_root = pytest.mark.skipif(os.geteuid() != 0, reason="the local back end needs root to set limits")
# examples/hello-world.txt.ots of github.com/opentimestamps/opentimestamps-client: a real proof, in a real block.
REAL_PROOF = (
    "AE9wZW5UaW1lc3RhbXBzAABQcm9vZgC/ieLohOiSlAEIA7ogTlDRJuRnTABeBNguhMITZngK8fQ71Uo3gWtqs0AD8cgBAQAAAAHkgvnTLsw7pl"
    "e2nYmAEIV7VEV6kEl5gv9W+XxOxY5vmAEAAABrSDBFAiEAslOt0dHPkIRDOKR1oE/xP8nnvSQrB3Yt6gf1YIst42cCIACyaMqcM0KzdpzdBiiR"
    "MXzc74eqwxC2hV6dk4mOu+jsASECDY5NEH0rM5sAUO/dS0oJJFqgVgSPElOWN06moqsHCcb/////AmUz5gUAAAAAGXapFAvwV9QPu6Z0SGJRX1"
    "tVojEN5XcviKyghgEAAAAAABl2qRTwBoisAAAAAAgI8SCph/cWxTORPDFMeONdNYhMrJQ/pCysSdKyxp9AA/hfiAgI8SDexVs0h+Hj9yKkm1Wn"
    "eDIVhieF9KOss5KEYBn3HcZKnQgI8SCyyhj0heCAR44CXas9RktBbA4ey2Ypya786MghTQQkMggI8CARsOkGYRlv9LCBPD7aFBurXpFgSDe996"
    "DJ3zfbDjoRmAgI8CDDS8GkoQk//RSMAWseZkdCkU6Tnvq+TT01ZRWRSybZ4ggI8CDD5ufDjGn2ryTCvjTrrEglft5h7AohuVNeREMne+MGRggI"
    "8SAHmL+GBuAAJOXV1UvwyWD2Kd+52taRV0VbbyZSwOjegQgI8CA/mtptYLqiRABrsKrVFEitL6+51LZIegmZz/JrkfD1NggI8SDHAwGelZqN0/"
    "rvdIm7MoukhVdHWOcJHwFGTrZYcsl1yAgI8CDL/v/1E/+EuRXj/tb515lnZjD4Nk6ipsdVf62UpbXXiAgI8SAL4jcJhZkTur1EYLvd+O0hPnyH"
    "c6Sx+s4w+Kz98JO3BQgIAAWIlg1z1xkBA/fvFQ==")
# The first Bitcoin block's header, as every Bitcoin program has it built in.
GENESIS = bytes.fromhex("01000000" + "00" * 32 + "3ba3edfd7a7b12b27ac72c3e67768f617fc81bc3888a51323a9fb8aa4b1e5e4a29ab5f49ffff001d1dac2b7c")


@pytest.fixture
def calendar():
    c = FakeCalendar()
    yield c
    c.http.shutdown()


@pytest.fixture
def easy(monkeypatch):
    """The stand-in's blocks have next to no work in them."""
    monkeypatch.setattr(stamp, "LEAST_WORK", 0)


def job(store, pr=1, repo="o/r") -> dict:
    store.accept(os.urandom(8).hex(), os.urandom(8), [(1, repo, pr)])
    return store.take()


def a_run(store, pr=1, public=True, repo="o/r", **more):
    j = job(store, pr, repo)
    store.started(j, public, head="h", base="main")
    row = store.verdict(j, more.pop("evidence", b"e"), more.pop("logs", []), conclusion="success", **more)
    store.done(j)
    return row


def kinds(store, book="shared") -> list[str]:
    return [read_row(r)["kind"] for r in store.rows(book)]


def says(store, *args, capsys) -> tuple[int, str]:
    code = verify.main(["history", "--data", str(store.path.parent), *args])
    return code, "".join(capsys.readouterr())


# -- the arithmetic ------------------------------------------------------------------------------------------------------------

def test_every_row_of_every_size_of_batch_leads_to_the_root_and_only_from_its_own_place():
    for n in range(1, 34):
        leaves = [sha(bytes([i])) for i in range(n)]
        top = history.root(leaves)
        for i in range(n):
            way = history.path(leaves, i)
            assert history.root_from(leaves[i], i, n, way) == top
            for j in range(n):
                if j != i:
                    try:
                        assert history.root_from(leaves[i], j, n, way) != top
                    except ValueError:
                        pass
    assert history.root([sha(b"a"), sha(b"b"), sha(b"b")]) != history.root([sha(b"a"), sha(b"b")])


def test_the_tree_is_the_published_one():
    """The first three roots of RFC 6962's reference implementation, whose leaves are hashed data: sha256(0, data)."""
    leaves = [sha(b"\0" + d) for d in (b"", b"\0", b"\x10", b"\x20\x21")]
    assert [history.root(leaves[:n]).hex() for n in (1, 2, 3)] == [
        "6e340b9cffb37a989ca544e6bb780a2c78901d3fb33738768511a30617afa01d",
        "fac54203e7cc696cf0dfcb42c92a1d9dbaf70ad9e621f4bd8d98662f00e3c125",
        "aeb6bcfe274b70a14fb067a5e5578264db0fa9b51af5e0ba159158f329e06e77"]


def test_a_row_has_one_spelling_and_a_seal_has_four_fields():
    raw = make_row(None, "shared", "started", {"repo": "o/r"})
    assert read_row(raw)["seq"] == 1 and read_row(raw)["prev"] == history.FIRST
    for bad in (raw + b"\n", raw.replace(b'"seq":1', b'"seq":1.0'), raw.replace(b'"v":1', b'"v":2'), b"[]", b"", b"[" * 100000,
                raw.replace(b'"seq":1', b'"seq":1,"seq":1')):
        with pytest.raises(ValueError):
            read_row(bad)
    good = history.seal([raw])
    assert set(json.loads(good.written())) == {"seq", "ts", "root", "leaf_count"} and Seal.read(good.written()) == good
    for bad in ({"repo": "o/r"}, {"leaf_count": 2}, {"root": "x" * 64}, {"seq": "1"}, {"ts": "o/r"}):
        with pytest.raises(ValueError):
            Seal.read(history.canonical({**json.loads(good.written()), **bad}))


# -- what is written, and when -----------------------------------------------------------------------------------------------------

def test_no_way_out_of_the_queue_leaves_a_started_run_without_an_ending(tmp_path):
    s = Store(tmp_path)
    a_run(s)
    j = job(s)
    s.started(j, True, head="h", base="main")
    s.retry(j, 0, "GitHubError")                    # trouble: the next try is a run of its own
    j = s.take()
    s.started(j, True, head="h", base="main")
    s = Store(tmp_path)
    s.recover()                                     # killed in the middle, and a second time before anything was written
    s.recover()
    j = s.take()
    s.started(j, True, head="h", base="main")
    s.done(j)                                       # given up without a verdict
    s.done(j)
    assert kinds(s) == ["started", "verdict", "started", "failed try", "started", "interrupted", "started", "failed try"]
    rows = [read_row(r) for r in s.rows("shared")]
    assert [r["body"]["run"] for r in rows[1::2]] == [1, 3, 5, 7] and [r["body"]["try"] for r in rows[::2]] == [1, 1, 2, 3]
    assert rows[3]["body"]["why"] == "GitHubError"
    assert verify.check_history({"shared": s.rows("shared")}, [], stamp.Headers()).changed == []


def test_a_run_that_was_started_and_forgotten_is_pointed_out(tmp_path):
    s = Store(tmp_path)
    s.started(job(s, 1), True, head="h", base="main")
    found = verify.check_history({"shared": s.rows("shared")}, [], stamp.Headers())
    assert found.changed == [] and "has no ending" in found.notes[0]
    raws = [make_row(None, "shared", "started", {"repo": "o/r", "pr": 1}, "2027-01-01T00:00:00Z")]
    raws.append(make_row(raws[0], "shared", "started", {"repo": "o/r", "pr": 2}, "2027-01-03T00:00:00Z"))
    raws.append(make_row(raws[1], "shared", "verdict", {"run": 2, "repo": "o/r", "pr": 2}, "2027-01-03T00:00:00Z"))
    assert "o/r#1 and has no ending, though" in verify.check_history({"shared": raws}, [], stamp.Headers()).changed[0]
    raws[2] = make_row(raws[1], "shared", "verdict", {"run": 1, "repo": "o/r", "pr": 2}, "2027-01-03T00:00:00Z")
    assert "is about something else" in verify.check_history({"shared": raws}, [], stamp.Headers()).changed[0]


def test_private_repositories_are_kept_out_of_the_stamped_history_until_they_ask(tmp_path):
    s = Store(tmp_path)
    a_run(s, public=False)
    a_run(s, public=True, repo="o/open")
    s.wish("o/r", True)
    a_run(s, public=False)
    s.wish("o/open", False)
    a_run(s, public=True, repo="o/open")
    assert len(s.rows("private")) == 4 and len(s.rows("shared")) == 4
    assert read_config(b'{"stamp_history": true}')["stamp_history"] is True and read_config(None)["stamp_history"] is None
    with pytest.raises(BadConfig):
        read_config(b'{"stamp_history": "yes"}')


# -- what goes out ---------------------------------------------------------------------------------------------------------------------

def test_stamping_is_off_unless_named_exactly():
    for value in ("", "off", "on", "1", "true", "OpenTimestamps", "opentimestamps "):
        assert Settings.from_env({"DONE_CHECK_STAMP": value, "DONE_CHECK_STAMP_CALENDARS": "http://127.0.0.1:1"}).stamper() is None
    assert Settings.from_env({"DONE_CHECK_STAMP": "opentimestamps"}).stamper().calendars[0].startswith("https://")


def test_only_the_fingerprint_of_the_four_fields_leaves(tmp_path, calendar):
    s = Store(tmp_path)
    a_run(s, repo="secret-owner/secret-repo")
    a_run(s, repo="secret-owner/hidden", public=False)
    stamper = stamp.OpenTimestamps([calendar.url])
    assert stamp.stamp_round(s, stamper, tmp_path / "stamps") == []
    calendar.mine()
    assert stamp.stamp_round(s, stamper, tmp_path / "stamps") == []
    (seal, _), = s.stamps()
    assert (seal.seq, seal.leaf_count) == (2, 2)                          # the private book is not in it
    posts = [r for r in calendar.received if r[0] == "POST"]
    assert [p[3] for p in posts] == [sha(seal.written())]
    assert "secret" not in repr(calendar.received) and "hidden" not in repr(calendar.received)
    assert {k.lower() for k in posts[0][2]} <= {"accept", "accept-encoding", "user-agent", "content-type", "content-length", "host", "connection"}
    assert all("secret" not in f.read_bytes().decode("latin-1") for f in (tmp_path / "stamps").iterdir())
    for other in ({"repo": "x"}, b"row", seal.written()):
        with pytest.raises(TypeError):
            stamper.stamp(other)


def test_a_calendar_cannot_send_us_to_another_address(calendar):
    elsewhere = FakeCalendar()
    lib = stamp.library()
    promise = lib[4].Timestamp(sha(b"x"))
    promise.attestations.add(lib[1].PendingAttestation(elsewhere.url))
    assert stamp.OpenTimestamps([calendar.url]).upgrade(stamp.write(promise)) is None and elsewhere.received == []


def test_when_no_calendar_answers_nothing_is_lost_or_claimed(tmp_path, calendar):
    s = Store(tmp_path)
    a_run(s)
    calendar.down = True
    stamper = stamp.OpenTimestamps([calendar.url, "http://127.0.0.1:1"])
    assert "2 rows are still without a stamp" in stamp.stamp_round(s, stamper, tmp_path / "stamps")[0] and s.stamps() == []
    calendar.down = False
    a_run(s)
    assert stamp.stamp_round(s, stamper, tmp_path / "stamps") == [] and s.stamps()[0][0].leaf_count == 4


# -- what the checkers say ---------------------------------------------------------------------------------------------------------------

def test_history_from_pending_to_final_to_changed(tmp_path, calendar, easy, capsys):
    s, see = Store(tmp_path), ["--explorer", calendar.url]
    a_run(s)
    a_run(s)
    code, text = says(s, *see, capsys=capsys)
    assert code == 3 and "rows 1 to 4 have no final stamp yet" in text
    stamper = stamp.OpenTimestamps([calendar.url])
    stamp.stamp_round(s, stamper, tmp_path / "stamps")
    code, text = says(s, *see, capsys=capsys)
    assert code == 3 and "pending, only promised so far" in text and "HOLDS" not in text
    calendar.mine()
    stamp.stamp_round(s, stamper, tmp_path / "stamps")
    code, text = says(s, capsys=capsys)             # nobody looked at the block
    assert code == 3 and "unchecked, it names Bitcoin block 0, whose Merkle root must be" in text
    code, text = says(s, *see, capsys=capsys)
    assert code == 0 and "HOLDS" in text and "never shows that the row was true" in text
    (tmp_path / "headers").write_text(calendar.headers[0].hex() + "\n")
    assert says(s, "--headers", str(tmp_path / "headers"), capsys=capsys)[0] == 0
    a_run(s)
    code, text = says(s, *see, capsys=capsys)
    assert code == 3 and "rows 5 to 6 have no final stamp yet" in text

    row = read_row(s.rows("shared", 2, 2)[0])
    mark = f"shared:2:{sha(s.rows('shared', 2, 2)[0]).hex()}"
    assert says(s, *see, "--seen", mark, capsys=capsys)[0] == 3
    row["body"]["conclusion"] = "failure"
    with sqlite3.connect(s.path) as db:
        db.execute("update history set row = ? where seq = 2", (history.canonical(row),))
    code, text = says(s, *see, "--seen", mark, capsys=capsys)
    assert code == 1 and "shared row 3: does not follow" in text and "not the rows that were stamped" in text and "that was seen" in text


def test_an_old_database_put_back_is_noticed_by_the_app_and_by_the_checker(tmp_path, calendar, easy, capsys):
    s, stamper = Store(tmp_path / "data"), stamp.OpenTimestamps([calendar.url])
    a_run(s)
    old = s.path.read_bytes()
    a_run(s)
    stamp.stamp_round(s, stamper, tmp_path / "data/stamps")
    s.path.write_bytes(old)
    code, text = says(s, capsys=capsys)
    assert code == 1 and "the history ends at row 2" in text
    a_run(s)
    assert "has an old database been put back?" in stamp.stamp_round(s, stamper, tmp_path / "data/stamps")[0]
    code, text = says(s, capsys=capsys)
    assert code == 1 and "these are not the rows that were stamped" in text


def test_a_late_stamp_and_a_false_date_are_told_apart():
    now = history.moment("2027-01-10T00:00:00Z")
    row = make_row(None, "shared", "started", {"repo": "o/r", "pr": 1}, "2027-01-01T00:00:00Z")
    row2 = make_row(row, "shared", "verdict", {"run": 1, "repo": "o/r", "pr": 1}, "2027-01-01T00:00:00Z")

    def look(sealed, block):
        c = FakeCalendar()
        seal = history.seal([row, row2], sealed)
        stamper = stamp.OpenTimestamps([c.url])
        proof = stamper.stamp(seal)
        c.mine(history.moment(block))
        return verify.check_history({"shared": [row, row2]}, [("x", seal, stamper.upgrade(proof))], stamp.Headers(explorer=c.url),
                                    now=now, least_work=0)
    assert look("2027-01-01T01:00:00Z", "2027-01-01T05:00:00Z").code() == 0
    late = look("2027-01-01T01:00:00Z", "2027-01-09T05:00:00Z")
    assert late.code() == 4 and "in no block within 2 days" in late.late[0]
    assert "the date is false" in look("2027-01-05T01:00:00Z", "2027-01-01T05:00:00Z").changed[0]
    nothing = verify.check_history({"shared": [row, row2]}, [], stamp.Headers(), now=now)
    assert nothing.code() == 4 and "could have rewritten them" in nothing.late[0]


def test_typed_in_proofs_protect_nothing(tmp_path, calendar, easy):
    s = Store(tmp_path)
    a_run(s)
    calendar.mine(), calendar.mine()
    raws, lib = s.rows("shared"), stamp.library()
    seal, headers = history.seal(raws), stamp.Headers(explorer=calendar.url)
    for attestation, code, words in ((lib[1].PendingAttestation("https://alice.btc.calendar.opentimestamps.org"), 3, "pending"),
                                     (lib[1].BitcoinBlockHeaderAttestation(1), 1, "does not match that Bitcoin block"),
                                     (lib[1].BitcoinBlockHeaderAttestation(99), 3, "the explorer did not answer")):
        made_up = lib[4].Timestamp(sha(seal.written()))
        made_up.attestations.add(attestation)
        found = verify.check_history({"shared": raws}, [("x", seal, stamp.write(made_up))], headers)
        assert found.code() == code and words in found.text()
    # Two different things can be made to share a SHA-1, so a proof may not lead through one.
    weak = lib[4].Timestamp(sha(seal.written()))
    weak.ops.add(lib[2].OpSHA1()).attestations.add(lib[1].BitcoinBlockHeaderAttestation(1))
    assert stamp.standing(weak, headers).kind == "pending"


def test_real_bitcoin_data_is_read():
    """Real proof and real header, but not of the same block: this machine cannot reach a block explorer."""
    import base64
    s = stamp.standing(stamp.read(base64.b64decode(REAL_PROOF), b"Hello World!\n"), stamp.Headers())
    assert s.kind == "unchecked" and "block 358391, whose Merkle root must be 8a1b66ecb7cbd07d8139a7e7d7f2c41aab1f5009b8364aaf61d03ad245e47e00" in s.says
    assert stamp.header_time(GENESIS, GENESIS[36:68], 1) == 1231006505
    with pytest.raises(ValueError, match="lacks the work"):             # real, but far too easy for today
        stamp.header_time(GENESIS, GENESIS[36:68], stamp.LEAST_WORK)
    with pytest.raises(ValueError, match="lacks the work"):
        stamp.header_time(GENESIS[:-1] + b"\0", GENESIS[36:68], 0)


def test_a_row_can_be_checked_without_the_app(tmp_path, calendar, easy, capsys):
    s, log = Store(tmp_path / "data"), tmp_path / "session.jsonl"
    log.write_text('{"said": "secret"}\n')
    assert verify.main(["fingerprint", str(log)]) == 0
    line, told = capsys.readouterr()
    salt = told.split()[-1]
    a_run(s)
    a_run(s, 2, logs=[line.split()[1]])
    a_run(s, 3)
    stamper, out = stamp.OpenTimestamps([calendar.url]), tmp_path / "out"
    stamp.stamp_round(s, stamper, tmp_path / "data/stamps")
    calendar.mine()
    stamp.stamp_round(s, stamper, tmp_path / "data/stamps")
    env = {**os.environ, "DONE_CHECK_DATA_DIR": str(tmp_path / "data")}
    p = subprocess.run([sys.executable, "-m", "app", "receipt", str(out), "1", "4", "6"], cwd=ROOT, env=env, capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    (tmp_path / "data").rename(tmp_path / "gone")

    def look(*args):
        code = verify.main(["row", *map(str, args), "--explorer", calendar.url])
        return code, "".join(capsys.readouterr())
    file = out / "shared-row-4.json"
    for n in (1, 4, 6):
        code, text = look(out / f"shared-row-{n}.json")
        assert code == 0 and f"row {n} is one of the 6 rows" in text
    assert look(file, "--log", log, "--log-salt", salt)[0] == 0
    assert look(file, "--log", log, "--log-salt", "0" * 64)[0] == 1
    assert look(out / "shared-row-1.json", "--log", log, "--log-salt", salt)[0] == 1
    assert look(file, "--seen", f"shared:4:{sha(file.read_bytes()).hex()}")[0] == 0
    assert look(file, "--seen", "shared:4:" + "0" * 64)[0] == 1
    assert look(file, "--seen", "nonsense")[0] == 2
    assert look(file, "--proof", out / "shared-row-6.json.ots")[0] == 1                 # another row's proof
    changed = tmp_path / "changed.json"
    changed.write_bytes(file.read_bytes().replace(b'"success"', b'"failure"'))
    code, text = look(changed, "--proof", f"{file}.ots")
    assert code == 1 and "about something else" in text
    assert look(changed)[0] == 3                                                        # no proof is not a proof
    # The proof is an ordinary .ots file about the row's own bytes: the published library reads it to the same block.
    lib = stamp.library()
    plain = lib[4].DetachedTimestampFile.deserialize(lib[3].StreamDeserializationContext(io.BytesIO(Path(f"{file}.ots").read_bytes())))
    assert plain.file_digest == sha(file.read_bytes())
    assert (calendar.headers[0][36:68], lib[1].BitcoinBlockHeaderAttestation(0)) in list(plain.timestamp.all_attestations())


def test_a_proof_must_show_the_row_at_its_own_number(tmp_path, calendar):
    """Two different rows with the number 2 in one batch: only the one at place 2 can be proven."""
    one = make_row(None, "shared", "started", {"repo": "o/r"})
    two, other = (make_row(one, "shared", "verdict", {"run": 1, "conclusion": c}) for c in ("failure", "success"))
    leaves = [history.leaf(r) for r in (one, two, other)]
    seal = Seal(3, history.now(), history.root(leaves).hex(), 3)
    proof = stamp.OpenTimestamps([calendar.url]).stamp(seal)
    good = stamp.row_proof(two, history.path(leaves, 1), seal, proof, 2)
    assert stamp.read_row_proof(two, 2, good)[0] == seal
    third = stamp.row_proof(other, history.path(leaves, 2), seal, proof, 3)
    with pytest.raises(ValueError):
        stamp.read_row_proof(other, 2, third)


def test_the_readmes_table_is_the_measured_one():
    from app.tests.cheats import table
    result = json.loads((ROOT / "app/results/history_cheats.json").read_text())
    assert table(result) in (ROOT / "app/README.md").read_text()
    for name, counted in result["summary"].items():                    # and can be counted again from the single trials
        trials = [t for t in result["trials"] if t["cheat"] == name]
        assert len(trials) == counted["places"]
        for who in ("plain", "copy", "nothing", "line"):
            assert {w: sum(t[who] == w for t in trials) for w in {t[who] for t in trials}} == counted[who]
    # with a copy of the stamps, only what was never stamped can still be changed unseen
    last = result["honest_history"]["stamped_up_to_row"]
    assert all(n >= last or name == "restore an old database" for name, at in result["copy_not_shown_at"].items() for n in at)


# -- the whole app, in its own process --------------------------------------------------------------------------------------------------------

def until(true, seconds=60):
    end = time.time() + seconds
    while not true():
        assert time.time() < end, "waited too long"
        time.sleep(0.1)


@needs_root
def test_from_a_pull_request_to_a_proof_in_a_teams_hands(tmp_path, calendar, easy, capsys):
    log = tmp_path / "session.jsonl"
    log.write_text("everything the agent did\n")
    verify.main(["fingerprint", str(log)])
    line, told = capsys.readouterr()
    site = Site(tmp_path, stamp="opentimestamps", stamp_calendars=calendar.url, stamp_hours=0.0003)
    try:
        c = site.try_pull(BASE, {"n.txt": "n\n"}, message=f"change\n\nSession-Log: {line.split()[1]}\nSession-Log: rubbish")
        store = Store(tmp_path / "data")
        until(lambda: calendar.waiting and store.stamps() and store.stamps()[-1][0].seq == 2)
        calendar.mine()
        until(lambda: stamp.blocks(stamp.read(store.stamps()[-1][1])))
        until(lambda: (tmp_path / "data/stamps").is_dir())
    finally:
        site.stop()
    assert c["conclusion"] == "success"
    summary = c["output"]["summary"]
    assert "Session logs: 1 fingerprint(s)" in summary and "1 more were not usable" in summary and "It is not stamped yet" in summary
    seen = summary.rpartition("fingerprint `")[2].split("`")[0]
    assert seen.startswith("shared:2:") and "everything the agent did" not in site.log.read_text() + repr(site.github.checks)
    row = read_row(store.rows("shared", 2, 2)[0])
    assert (row["body"]["repo"], row["body"]["run"], row["body"]["conclusion"], len(row["body"]["logs"])) == ("owner/repo1", 1, "success", 1)
    code, text = says(store, "--explorer", calendar.url, "--seen", seen, capsys=capsys)
    assert code == 0, text

    env = {**os.environ, "DONE_CHECK_DATA_DIR": str(tmp_path / "data")}
    subprocess.run([sys.executable, "-m", "app", "receipt", str(tmp_path / "out"), "2"], cwd=ROOT, env=env, check=True)
    (tmp_path / "check.json").write_text(json.dumps(c))
    args = ["row", str(tmp_path / "out/shared-row-2.json"), "--explorer", calendar.url, "--seen", seen, "--log", str(log),
            "--log-salt", told.split()[-1], "--check"]
    assert verify.main([*args, str(tmp_path / "check.json")]) == 0, capsys.readouterr()
    c["output"]["summary"] = c["output"]["summary"].replace("f is 4", "f is 5")
    (tmp_path / "check.json").write_text(json.dumps(c))
    assert verify.main([*args, str(tmp_path / "check.json")]) == 1


@needs_root
def test_a_killed_run_and_a_failed_try_stay_in_the_history_and_nothing_goes_out_by_default(tmp_path, calendar):
    site = Site(tmp_path, stamp_calendars=calendar.url)                    # an address, but not switched on
    try:
        g, repo = site.github, "owner/killed"
        n = g.pull(repo, {**BASE, "show.py": "import time; time.sleep(3)\n" + BASE["show.py"]}, {"n.txt": "n\n"})
        g.fail += [(r"killed\.git/", 500)]
        site.deliver("pull_request", g.payload(repo, n))
        store = Store(tmp_path / "data")
        until(lambda: len(store.rows("shared")) == 3)                      # the second try has begun
        assert "row 1 (started) of the app's shared history" in g.checks[0]["output"]["summary"]
        site.stop(signal.SIGKILL)
        site.start()
        c = site.result(repo, g.pulls[repo, n]["head"]["sha"])
    finally:
        site.stop()
    assert c["conclusion"] == "success" and "row 6 (success; started in row 5)" in c["output"]["summary"]
    assert "no outside stamp" in c["output"]["summary"]
    assert kinds(store) == ["started", "failed try", "started", "interrupted", "started", "verdict"]
    assert calendar.received == [] and store.stamps() == [] and "outside stamps off" in site.log.read_text()
