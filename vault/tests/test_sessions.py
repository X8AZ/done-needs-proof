import json
import lzma
import os
import re
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

import pytest

from vault import age, storage
from vault.base import VaultError, canonical, sha
from vault.seals import Carried, SealError, SealedHistory, Standing
from vault.sessions import Shared, Vault, pack, salted, unpack
from vault.tests.conftest import line

ROOT = Path(__file__).parents[2]
VECTOR = "605b208d59966d2710f18c34b036bcb7c644ed6da9856cf727133e181e71f452"
WORD = "Tango" + "-77-foxtrot"           # a made-up password


def cli(vault, *args, ok=0):
    p = subprocess.run([sys.executable, "-m", "vault", "--vault", str(vault.folder), *map(str, args)], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert p.returncode == ok, p.stdout + p.stderr
    return p.stdout + p.stderr


def said(found):
    return " | ".join(w for _, w in found.changed)


# -- locking ---------------------------------------------------------------------------------------------------------------

def test_the_lock_is_the_published_post_quantum_one(vault, three):
    for f in [*(vault.folder / "store" / three).iterdir(), *(vault.folder / "keys").iterdir()]:
        head = f.read_bytes().split(b"\n---")[0]
        assert head.startswith(b"age-encryption.org/v1\n") and b"-> mlkem768x25519 " in head and b"X25519 " not in head.replace(b"mlkem768x25519", b"")
    classic = "age1" + "q" * 58
    with pytest.raises(VaultError):
        age.lock(b"x", classic)


def test_pieces_are_locked_while_the_session_runs(vault, log):
    s = vault.start(log)
    assert vault.add(s).pieces == 1 and vault.add(s).pieces == 0
    with log.open("a") as f:
        f.write(line("more") + '{"half a li')
    assert vault.add(s).pieces == 1
    assert vault.read(s).endswith(line("more").encode())                        # the unfinished line waits
    with log.open("a") as f:
        f.write('ne": 1}')
    vault.close(s)
    assert vault.read(s) == log.read_bytes()
    with pytest.raises(VaultError, match="closed"):
        vault.add(s)


def test_large_logs_are_split_and_odd_bytes_survive(vault, tmp_path):
    f = tmp_path / "terminal.txt"
    f.write_bytes(b"\xff\xfe odd \r\n" + b"".join(b"line %d of the terminal\n" % i for i in range(3000)) + "é\u2028x".encode())
    s = vault.start(f)
    added = vault.add(s, last=True, piece=20_000)
    assert added.pieces > 3 and vault.read(s) == f.read_bytes()


def test_secrets_go_before_locking_and_the_list_shows_none(vault, log):
    s = vault.start(log)
    with log.open("a") as f:
        f.write(line(f"DB_PASSWORD={WORD}") + line(f"I used {WORD} again"))
    added = vault.add(s)
    assert WORD.encode() not in vault.read(s) and "2 times" in added.text() and "log line 6, 7" in added.text()
    kept = b"".join(p.read_bytes() for p in vault.folder.rglob("*") if p.is_file())
    assert WORD.encode() not in kept
    fresh = Vault(vault.folder)                                                  # another process, later
    with log.open("a") as f:
        f.write(line(f"and {WORD} once more"))
    assert len(fresh.add(s).removed) == 1 and WORD.encode() not in fresh.read(s)


def test_a_secret_recognised_too_late_is_reported(vault, log):
    s = vault.start(log)
    with log.open("a") as f:
        f.write(line(f"trying {WORD} now"))
    vault.add(s)
    with log.open("a") as f:
        f.write(line(f"the password is {WORD}"))
    assert "WARNING" in vault.add(s).text()


def test_a_log_changed_behind_the_lock_is_refused(vault, log):
    s = vault.start(log)
    vault.add(s)
    log.write_text(log.read_text().replace("step 1", "step 9") + line("x"))
    with pytest.raises(VaultError, match="changed in a part that is locked"):
        vault.add(s)
    log.write_text(line("short"))
    with pytest.raises(VaultError, match="changed in a part that is locked"):
        vault.add(s)


def test_power_cut_between_two_writes(vault, log, monkeypatch):
    s = vault.start(log)
    vault.add(s)
    with log.open("a") as f:
        f.write(line("after"))
    monkeypatch.setattr("vault.chain.Chain.append", lambda *a: (_ for _ in ()).throw(KeyboardInterrupt))
    with pytest.raises(KeyboardInterrupt):
        vault.add(s)                                                            # the piece is stored, its record is not
    monkeypatch.undo()
    records = vault.folder / "sessions" / s / "records.jsonl"
    with records.open("ab") as f:
        f.write(b'{"body":{"locked')                                            # and a record that was only half written
    again = Vault(vault.folder)
    again.close(s)
    assert again.read(s) == log.read_bytes() and again.verify(s).code == 0


def test_watch_survives_a_kill(vault, log):
    args = [sys.executable, "-u", "-m", "vault", "--vault", str(vault.folder), "watch", str(log), "--every", "0.2"]

    def run(sign, text):
        p = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, text=True,
                             preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))       # a run in the background ignores Ctrl-C
        with log.open("a") as f:
            f.write(line(text))
        deadline = time.time() + 40
        while time.time() < deadline and not (vault.sessions() and log.stat().st_size == max([x["to"] for x in vault.notes(vault.sessions()[0])["pieces"].values()] or [0])):
            time.sleep(0.1)
        p.send_signal(sign)
        return p.communicate(timeout=40)[0]
    run(signal.SIGKILL, "first")
    assert "still open" in run(signal.SIGINT, "second")
    assert len(vault.sessions()) == 1 and vault.read(vault.sessions()[0]) == log.read_bytes()


# -- checking ----------------------------------------------------------------------------------------------------------------

def test_unchanged(vault, three):
    found = vault.verify(three)
    assert found.code == 0 and "The same as what was sealed" in found.text()
    assert vault.verify(three, locked_only=True).code == 0


def piece(vault, s, n):
    return vault.folder / "store" / s / f"{n:06}.age"


def test_names_the_piece_that_was_changed(vault, three):
    f = piece(vault, three, 2)
    good = f.read_bytes()
    f.write_bytes(good[:-1] + bytes([good[-1] ^ 1]))
    assert said(vault.verify(three)) == "piece 2 was changed" == said(vault.verify(three, locked_only=True))
    f.write_bytes(piece(vault, three, 1).read_bytes())
    assert said(vault.verify(three)) == "piece 2 was changed: in its place stands piece 1"
    f.unlink()
    assert said(vault.verify(three)) == "piece 2 is missing"
    with pytest.raises(VaultError):
        vault.read(three)


def rewrite(folder, change):
    """What somebody can do who knows how this works: change the records and link them up again."""
    f, before = folder / "records.jsonl", "0" * 64
    rows = [json.loads(r) for r in f.read_bytes().splitlines()]
    rows = change(rows) or rows
    out = b""
    for n, r in enumerate(rows, 1):
        r |= {"n": n, "prev": before}
        out += canonical(r) + b"\n"
        before = sha(canonical(r)).hex()
    f.write_bytes(out)


def test_a_careful_forger_is_caught_by_the_seal(vault, three):
    packed, unlocked = pack(three, 2, line("a nicer story"))
    locked = age.lock(packed, (vault.folder / "sessions" / three / "key.pub").read_text().strip())
    piece(vault, three, 2).write_bytes(locked)
    rewrite(vault.folder / "sessions" / three, lambda rows: rows[1]["body"].update(locked=sha(locked).hex(), unlocked=unlocked))
    found = vault.verify(three)
    assert found.code == 1 and "record 2 is not the one that was sealed" in said(found) and "record 1 " not in said(found)


def test_cut_off_tail(vault, three):
    folder = vault.folder / "sessions" / three
    seen = vault.head(three)
    rewrite(folder, lambda rows: rows[:2])
    assert "the last records are gone" in said(vault.verify(three))
    for n in (3, 4):
        (folder / "proofs" / f"{n:06}").unlink()
    found = vault.verify(three)                                                  # the history knows that there were more
    assert found.code == 1 and "the last records are gone: 2 more were sealed" in said(found) and "piece 3" in said(found)
    vault.sealer.sealed = lambda history: None                                   # a sealer that cannot tell
    found = vault.verify(three)
    assert found.code == 3 and "never closed" in found.text()                    # all that can be said without an earlier look
    assert "was seen before and is gone" in said(vault.verify(three, seen=(seen.n, seen.mark)))


def test_a_rewritten_history_is_caught_with_an_older_copy(vault, three, tmp_path):
    vault.share(three, out := tmp_path / "out")
    shutil.copy(out / "history.jsonl", tmp_path / "mine.jsonl")
    rewrite(out, lambda rows: rows[0].update(ts="2020-01-01T00:00:00Z"))
    forged = SealedHistory(tmp_path / "forged")
    for n, raw in enumerate((out / "records.jsonl").read_bytes().splitlines(), 1):
        first = first if n > 1 else sha(raw)
        (out / "proofs" / f"{n:06}").write_bytes(forged.seal(sha(raw), first))
    (out / "history.jsonl").write_bytes(b"".join(r + b"\n" for r in forged.rows))
    found = Shared(out, out / "key.txt").verify()                                # the sender's own history shows nothing against the sender, and that is said
    assert found.code == 3 and not found.changed and "no outside stamp" in found.text() and "2020" in " ".join(found.dates)
    assert Shared(out, out / "key.txt", Carried(tmp_path / "mine.jsonl")).verify().code == 1
    assert "not in the copy of the history" in cli(vault, "verify", out, "--key", out / "key.txt", "--history", tmp_path / "mine.jsonl", ok=1)


def test_a_readable_copy_is_compared_piece_by_piece(vault, three):
    text = vault.read(three)
    assert vault.verify(three, text=text).code == 0
    assert "in piece 2" in said(vault.verify(three, text=text.replace(b"later part 0", b"later part 7")))
    assert "not in the sealed session" in said(vault.verify(three, text=text + b"added"))


def test_a_trap_inside_a_lock():
    head = canonical({"v": 1, "session": "a", "n": 1, "salt": "00" * 32})
    for bad in (b"junk", lzma.compress(b"no head"), lzma.compress(head + b"\nx") + b"tail", lzma.compress(b"[]\nx")):
        with pytest.raises(VaultError):
            unpack(bad)


def test_formula_is_the_one_of_the_sealed_history():
    """This value came out of `log_fingerprint` in app/history.py of the branch claude/job6-app."""
    assert salted("07" * 32, b"one log\n") == VECTOR


# -- sharing, destroying, recovering --------------------------------------------------------------------------------------------

def test_share_one_session_and_no_other(vault, three, tmp_path):
    other = tmp_path / "other.jsonl"
    other.write_text(line("private"))
    s2 = vault.start(other)
    vault.add(s2)
    out = tmp_path / "out"
    assert "NOT locked" in vault.share(three, out)
    reader = Shared(out, out / "key.txt")
    assert reader.verify().code == 3 and reader.read() == vault.read(three)       # nothing was changed, but it is only the sender's word:
    assert not reader.verify().changed and all("no outside stamp" in x for x in reader.verify().open)
    assert s2 not in (out / "history.jsonl").read_text() and len((out / "history.jsonl").read_bytes().splitlines()) == 4        # only this session's rows
    assert str(tmp_path) not in "".join(p.read_text("latin-1") for p in out.rglob("*") if p.is_file())      # no paths of this machine
    with pytest.raises(VaultError):
        age.unlock(piece(vault, s2, 1).read_bytes(), age.read_secret(out / "key.txt"))
    plain = subprocess.run(f"{age.program('age')} -d -i key.txt pieces/000001.age | xz -d", shell=True, cwd=out, capture_output=True, check=True).stdout
    assert plain.split(b"\n", 1)[1] in reader.read()
    (out / "pieces/000003.age").write_bytes(b"x")
    assert said(Shared(out, out / "key.txt").verify()) == said(Shared(out).verify()) == "piece 3 was changed"


def test_share_with_one_reader(vault, three, tmp_path):
    key = age.new_key()
    (tmp_path / "me").write_text(key.secret + "\n")
    vault.share(three, tmp_path / "out", key.public)
    assert not (tmp_path / "out/key.txt").exists()
    assert Shared(tmp_path / "out", tmp_path / "me").read() == vault.read(three)
    with pytest.raises(VaultError):
        Shared(tmp_path / "out", vault.folder / "owner.key")
    with pytest.raises(VaultError):
        vault.share(three, tmp_path / "out2", "age1" + "q" * 58)


def test_destroy_one_session_alone(vault, three, log, tmp_path):
    other = tmp_path / "other.jsonl"
    other.write_text(line("stays"))
    s2 = vault.start(other)
    vault.add(s2)
    secret = vault.open_key(three)
    told = vault.destroy(three)
    assert str(log) in told and "it IS there" in told and "backups" in told
    for key in ("vault/owner.key", "usb/recovery.key"):
        with pytest.raises(VaultError, match="gone"):
            vault.open_key(three, tmp_path / key)
        with pytest.raises(VaultError):
            age.unlock(piece(vault, three, 1).read_bytes(), age.read_secret(tmp_path / key))
    assert secret not in "".join(p.read_text("latin-1") for p in vault.folder.rglob("*") if p.is_file())
    assert vault.read(s2) == other.read_bytes() and vault.verify(three).code == 3
    assert not vault.is_open(three)


def test_owner_key_lost(vault, three, tmp_path):
    before = vault.read(three)
    old = shutil.copy(vault.folder / "owner.key", tmp_path / "old-owner")
    (vault.folder / "owner.key").unlink()
    with pytest.raises(VaultError, match="recover"):
        vault.read(three)
    assert "it opened all 1" in vault.drill(tmp_path / "usb/recovery.key")
    vault.recover(tmp_path / "usb/recovery.key", tmp_path / "usb/recovery2.key")
    assert vault.read(three) == before and "all 1" in vault.drill(tmp_path / "usb/recovery2.key")
    for gone in (old, tmp_path / "usb/recovery.key"):
        with pytest.raises(VaultError):
            vault.open_key(three, gone)


def test_whole_machine_lost_but_a_copy_of_the_vault_and_the_recovery_key_are_left(vault, three, tmp_path):
    before = vault.read(three)
    shutil.copytree(vault.folder, tmp_path / "new machine", ignore=shutil.ignore_patterns("owner.key"))
    shutil.rmtree(vault.folder)
    new = Vault(tmp_path / "new machine")
    new.recover(tmp_path / "usb/recovery.key", tmp_path / "usb/r2.key")
    assert new.read(three) == before and new.verify(three).code == 0


def test_recovery_key_lost(vault, three, tmp_path):
    (tmp_path / "usb/recovery.key").unlink()
    vault.recover(vault.folder / "owner.key", tmp_path / "usb/r2.key")
    assert "all 1" in vault.drill(tmp_path / "usb/r2.key") and vault.read(three)


def test_a_failed_recovery_changes_nothing(vault, three, tmp_path, monkeypatch):
    calls = []

    def lock(*a):
        calls.append(a)
        raise age.AgeError("stop")
    before = {p: p.read_bytes() for p in vault.folder.rglob("*") if p.is_file() and p.name != "lock"}
    monkeypatch.setattr(age, "lock", lock)
    with pytest.raises(VaultError):
        vault.recover(tmp_path / "usb/recovery.key", tmp_path / "usb/r2.key")
    assert calls and before == {p: p.read_bytes() for p in vault.folder.rglob("*") if p.is_file() and p.name != "lock"}
    other = age.new_key()
    (tmp_path / "wrong").write_text(other.secret + "\n")
    with pytest.raises(VaultError):
        vault.drill(tmp_path / "wrong")


def test_where_the_recovery_key_may_be(tmp_path):
    v = Vault(tmp_path / "v")
    with pytest.raises(VaultError, match="inside the vault"):
        v.init(tmp_path / "v" / "recovery.key")
    told = v.init(tmp_path / "r.key")
    assert "Lose BOTH" in told and "gone for good" in told
    for f in (tmp_path / "r.key", v.folder / "owner.key"):
        assert f.stat().st_mode & 0o77 == 0
    assert v.folder.stat().st_mode & 0o77 == 0
    with pytest.raises(VaultError, match="already"):
        v.init(tmp_path / "r2.key")


# -- the agreement with a sealer, and storage ----------------------------------------------------------------------------------

class Slow:
    """A sealer like an outside stamp: first it fails, then it promises, then it is final."""
    name = "slow sealer"

    def __init__(self):
        self.mood, self.given = "down", []

    def seal(self, fingerprint, history):
        if self.mood == "down":
            raise SealError("nobody answers")
        self.given += [fingerprint, history]
        return b"promise"

    def check(self, fingerprint, proof):
        return Standing("waiting", "only promised so far") if proof == b"promise" else Standing("sealed", "ok") if proof == b"final" else Standing("wrong", "?")

    def newer(self, fingerprint, proof):
        return b"final" if self.mood == "final" else None

    def sealed(self, history):
        return None


def test_a_sealer_that_fails_or_takes_its_time(vault, log):
    slow = Slow()
    v = Vault(vault.folder, slow)
    s = v.start(log)
    assert "NOT YET SEALED" in v.add(s).text() and "has no seal" in v.verify(s).text()
    slow.mood = "promising"
    v.add(s)
    assert v.verify(s).code == 3 and "only promised" in v.verify(s).text()
    slow.mood = "final"
    v.close(s)
    v.chain(s).seal()
    assert v.verify(s).code == 0
    assert all(type(f) is bytes and len(f) == 32 for f in slow.given)           # fingerprints are all that is ever handed over


def test_the_history_takes_fingerprints_only_and_notices_edits(tmp_path):
    h = SealedHistory(tmp_path / "h")
    for bad in ((b"the text itself", sha(b"h")), (sha(b"a"), b"the name of it")):
        with pytest.raises(TypeError):
            h.seal(*bad)
    a, b = h.seal(sha(b"a"), sha(b"h")), h.seal(sha(b"b"), sha(b"h"))
    assert h.seal(sha(b"a"), sha(b"h")) == a and len(h.load()) == 2 and h.sealed(sha(b"h")) == [sha(b"a").hex(), sha(b"b").hex()]
    assert SealedHistory(tmp_path / "h").load() == h.rows                        # what was kept in mind while writing is what is on the disk
    assert h.check(sha(b"a"), a).kind == "sealed" and h.check(sha(b"b"), a).kind == "wrong"
    row = json.loads(json.loads(a)["row"])
    for bad in (b"", b"[]", b"{}", a[:-3], a.replace(b'"stamp":""', b'"stamp":"%"'), canonical({"row": canonical({**row, "seq": 99}).decode(), "stamp": ""}),
                canonical({"row": canonical({**row, "seq": 0}).decode(), "stamp": ""}), canonical({"row": canonical({**row, "body": {}}).decode(), "stamp": ""})):
        assert h.check(sha(b"a"), bad).kind == "wrong", bad
    db = sqlite3.connect(h.file)
    with db:
        db.execute("update history set row = replace(cast(row as text), ?, ?) where seq = 1", (sha(b"a").hex(), sha(b"c").hex()))
    db.close()
    with pytest.raises(SealError, match="does not follow from the row before"):
        h.check(sha(b"b"), b)
    with pytest.raises(SealError, match="was changed or damaged"):               # never a silent "cannot tell"
        h.sealed(sha(b"h"))


def test_a_history_cut_off_by_a_power_cut_goes_on(tmp_path):
    """Killed while the tables were made, or in the middle of a row: that is no change, and the next record gets its seal."""
    for made in ("", "create table seen (mark text primary key)", "create table history (book text, seq int, row blob, primary key (book, seq)) without rowid"):
        shutil.rmtree(tmp_path / "h", ignore_errors=True), (tmp_path / "h").mkdir()
        db = sqlite3.connect(tmp_path / "h/done-check.sqlite3")
        db.execute(made or "select 1")
        db.commit(), db.close()
        h = SealedHistory(tmp_path / "h")
        assert h.sealed(sha(b"h")) == [] and h.check(sha(b"a"), h.seal(sha(b"a"), sha(b"h"))).kind == "sealed"
    for i in range(300):
        h.seal(sha(b"%d" % i), sha(b"h"))
    subprocess.run([sys.executable, "-c", "import os, sqlite3, sys; db = sqlite3.connect(sys.argv[1], isolation_level=None); db.execute('pragma cache_size=2'); "
                    "db.execute('begin immediate'); db.execute('update history set row = zeroblob(400)'); os.kill(os.getpid(), 9)", str(h.file)])
    assert Path(f"{h.file}-journal").exists()                                   # SQLite was cut off with half of it written
    assert SealedHistory(tmp_path / "h").load() == h.rows


def test_planned_storage_is_off(three, vault):
    for place in storage.PLANNED:
        assert place.built is False
        for call in (lambda: place.put("a.age", b"x"), lambda: place.get("a"), lambda: place.delete("a")):
            with pytest.raises(storage.NotBuilt, match="not built"):
                call()
    text = storage.prices(1_953_792)                                            # the coordinator session of the research file
    assert text.count("[NOT BUILT]") == 3
    zcash, arweave, walrus = (next(p for p in storage.PLANNED if p.name == n).estimate(1_953_792) for n in ("Zcash", "Arweave", "Walrus"))
    assert "3,816 notes" in zcash.why and round(zcash.high) == 153 and round(zcash.low) == 31
    assert 0.10 < arweave.low < 0.115 and 0.16 < arweave.high < 0.175 and 0.0015 < walrus.high < 0.0025
    outside = subprocess.run(["grep", "-rnE", r"^\s*(import|from) (socket|urllib\.request|http|requests|httpx|aiohttp|ssl|ftplib|smtplib)", "vault", "--include=*.py",
                              "--exclude-dir=tests"], cwd=ROOT, capture_output=True, text=True).stdout
    assert outside == ""


def test_local_storage_takes_locked_files_only_and_stays_in_its_folder(tmp_path):
    s = storage.LocalFolder(tmp_path / "s")
    with pytest.raises(VaultError):
        s.put("a.age", b"readable")
    for bad in ("../a.age", "/etc/a.age", "a/../../b.age", "a.txt"):
        with pytest.raises(VaultError):
            s.get(bad)


def test_old_age_is_refused(tmp_path, monkeypatch):
    old = tmp_path / "age"
    old.write_text("#!/bin/sh\necho 1.1.1\n")
    old.chmod(0o755)
    monkeypatch.setenv("DONE_VAULT_TOOLS", str(tmp_path))
    age.program.cache_clear()
    try:
        with pytest.raises(VaultError, match="1.1.1"):
            age.program("age")
    finally:
        monkeypatch.undo()
        age.program.cache_clear()


def test_command_line(vault, log, tmp_path):
    with log.open("a") as f:
        f.write(line(f"password: {WORD}"))
    assert WORD not in cli(vault, "scan", log) and WORD in cli(vault, "scan", log, "--reveal")
    s = cli(vault, "add", log).split()[1]
    (tmp_path / "known").write_text("# mine\nX=special\n")
    with log.open("a") as f:
        f.write(line("a special word") + "\n")
    cli(vault, "close", s, "--known", tmp_path / "known")
    assert "closed, 2 pieces" in cli(vault, "list") and "1 different value" in cli(vault, "removed", s)
    assert WORD not in cli(vault, "read", s)
    cli(vault, "verify", s)
    cli(vault, "share", s, tmp_path / "o")
    cli(vault, "verify", tmp_path / "o", "--key", tmp_path / "o/key.txt", ok=3)
    assert "[NOT BUILT]" in cli(vault, "prices", s)
    assert "Session-Log: " in cli(vault, "log-line", s)
    cli(vault, "drill", "--recovery", tmp_path / "usb/recovery.key")
    cli(vault, "destroy", s, ok=2)
    cli(vault, "destroy", s, "--yes")
    cli(vault, "verify", s, ok=3)
    cli(vault, "verify", "nosuch", ok=2)
    os.remove(vault.folder / "owner.pub")
    assert "there is no vault" in cli(vault, "list", ok=2)


# -- found by independent attackers: each of these failed before it was fixed ------------------------------------------------------------

def everything(vault):
    return b"".join(p.read_bytes() for p in vault.folder.rglob("*") if p.is_file())


@pytest.fixture
def many(vault, tmp_path):
    out = []
    for i in range(8):
        f = tmp_path / f"many{i}.txt"
        f.write_text(f"private text {i}\n")
        out.append(vault.start(f))
        vault.add(out[-1])
    return out


def test_a_key_destroyed_while_recover_runs_stays_destroyed(vault, many, tmp_path, monkeypatch):
    """`recover` stops half way through its work; `destroy`, started now, has to wait for it."""
    told, lock, calls = [], age.lock, []

    def slow(*a):
        calls.append(a)
        if len(calls) == 4:
            told.append(subprocess.Popen([sys.executable, "-m", "vault", "--vault", str(vault.folder), "destroy", many[-1], "--yes"], cwd=ROOT,
                                         stdout=subprocess.PIPE, text=True))
            time.sleep(1.5)
        return lock(*a)
    monkeypatch.setattr(age, "lock", slow)
    vault.recover(vault.folder / "owner.key", tmp_path / "usb/r2.key")
    assert "is destroyed" in told[0].communicate(timeout=60)[0]
    assert not vault.key_file(many[-1]).exists() and "KEY DESTROYED" in cli(vault, "list")
    with pytest.raises(VaultError, match="gone"):
        vault.read(many[-1])
    assert all(vault.read(s) for s in many[:-1])


def test_a_session_started_while_recover_runs_gets_the_new_keys(vault, many, tmp_path, monkeypatch):
    lock, told = age.lock, []
    (tmp_path / "new.txt").write_text("started in the middle\n")

    def slow(*a):
        if not told:
            told.append(subprocess.Popen([sys.executable, "-m", "vault", "--vault", str(vault.folder), "add", str(tmp_path / "new.txt")], cwd=ROOT, stdout=subprocess.PIPE))
            time.sleep(1.5)
        return lock(*a)
    monkeypatch.setattr(age, "lock", slow)
    vault.recover(vault.folder / "owner.key", tmp_path / "usb/r2.key")
    told[0].communicate(timeout=60)
    assert vault.read(vault.sessions()[-1]) == b"started in the middle\n"
    assert "all 9" in vault.drill(tmp_path / "usb/r2.key")


class Killed(BaseException):
    pass


def test_recover_cut_off_at_any_step_leaves_a_vault_that_one_command_recovers(vault, many, tmp_path, monkeypatch):
    """Stop it at every single write and rename, the way kill -9 does: nothing is tidied up afterwards."""
    clean, before = tmp_path / "clean", vault.read(many[0])
    shutil.copytree(vault.folder, clean)
    for step in range(1, 100):
        shutil.rmtree(vault.folder)
        shutil.copytree(clean, vault.folder)
        new, count = tmp_path / f"usb/n{step}.key", [0]
        with monkeypatch.context() as m:
            real = {"replace": os.replace, "rename": os.rename}

            def stop(name):
                def f(*a, **k):
                    count[0] += 1
                    if count[0] == step:
                        raise Killed
                    return real[name](*a, **k)
                return f
            m.setattr(os, "replace", stop("replace"))
            m.setattr(os, "rename", stop("rename"))
            m.setattr(shutil, "rmtree", lambda *a, **k: (_ for _ in ()).throw(Killed))
            m.setattr(Path, "unlink", lambda *a, **k: None)
            try:
                vault.recover(vault.folder / "owner.key", new)
            except Killed:
                pass
        fresh, gone = Vault(vault.folder), many[step % 8]
        if step % 2:                                    # destroy one now: no leftover of any kind may still open it
            secret = age.unlock(Path(clean / "keys" / f"{gone}.age").read_bytes(), age.read_secret(clean / "owner.key"))
            fresh.destroy(gone)
            keys = [age.read_secret(k) for k in {*tmp_path.glob("usb/*.key"), *vault.folder.rglob("*owner.key*")}]
            for f in [f for f in vault.folder.rglob("*") if f.is_file() and gone in f.name and f.read_bytes().startswith(b"age-encryption")]:
                for k in keys:
                    with pytest.raises(VaultError):
                        assert age.unlock(f.read_bytes(), k) != secret
            left = [s for s in many if s != gone]
        else:
            left = many
        fresh.recover(vault.folder / "owner.key", tmp_path / f"usb/again{step}.key")      # the same key as the first time
        assert fresh.read(left[0]) in (before, b"private text 1\n") and all(fresh.read(s) for s in left)
        works = [k for k in (new, tmp_path / f"usb/again{step}.key") if k.exists() and age.public_of(age.read_secret(k)) == fresh.publics()[1]]
        assert len(works) == 1 and "it opened all" in fresh.drill(works[0])
        assert not list(vault.folder.rglob("*.part")) and not (vault.folder / "next").exists()
        if count[0] < step:                             # it ran to its end: every step has been tried
            break
    assert step > 15


def test_destroy_also_removes_copies_of_the_key_left_by_an_interrupted_command(vault, many):
    gone = many[0]
    copy = vault.key_file(gone).read_bytes()
    left = [vault.folder / "keys" / f".{gone}.age.4242.part", vault.folder / "next.part/keys" / f"{gone}.age"]
    for f in left:
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(copy)
    vault.destroy(gone)
    assert not any(f.exists() for f in left) and copy not in everything(vault)


def test_after_destroy_nothing_in_the_vault_helps_to_guess(vault, tmp_path):
    log = tmp_path / "divorce-papers" / "log.txt"
    log.parent.mkdir()
    text = f"building\nDB_PASSWORD={WORD}\ndone, 12 tests pass\n"
    log.write_text(text)
    s = vault.start(log)
    vault.add(s)
    notes = b"".join(p.read_bytes() for p in (vault.folder / "sessions" / s).rglob("*") if p.is_file())
    guess = sha(text.encode()).hex().encode()
    assert guess not in notes and b"password" not in notes and b'"length"' not in notes      # not even before
    assert vault.removed(s)[0]["length"] == len(WORD)                            # the owner can still read it
    vault.destroy(s)
    kept = everything(vault)
    assert guess not in kept and b"divorce" not in kept and not (vault.folder / "sessions" / s / "notes.age").exists()
    with pytest.raises(VaultError, match="gone"):
        vault.removed(s)


KNOWN = ["sunflower", "correcthorsebatterystaple", "884213957", "x7Kq2p", "c2VjcmV0cGFzc3dvcmQ=", "mango-Tree-77", "3f2b8c1e-9a4d-4c6b-8e2f-1a2b3c4d5e6f",
         "with=equals", "a b & c", 'say "hi"']


def test_known_secrets_always_go(vault, tmp_path):
    known = tmp_path / "known"
    rows = [f"export DEPLOY={v}" if v == "mango-Tree-77" else v for v in KNOWN]
    known.write_text("\n".join(["# mine", *rows, "DEBUG=1", "QUOTED='violet'", ""]))
    for form in ("txt", "jsonl"):
        log = tmp_path / f"k.{form}"
        said_it = [f"then {v} was used, twice: {v}" for v in [*KNOWN, "violet"]]
        rows = [json.dumps({"message": {"content": x, "n": 884213957}, "url": quote(KNOWN[8])}) for x in said_it] if form == "jsonl" else said_it
        log.write_text("\n".join(rows) + "\n")
        told = cli(vault, "add", log, "--known", known)
        assert "NOT USED: line 12" in told and "11 different" in told
        text = vault.read(told.split()[1]).decode()
        plain = "\n".join(str(json.loads(x)) for x in text.splitlines()) if form == "jsonl" else text
        assert not [v for v in [*KNOWN, "violet"] if v in plain or quote(v) in plain]


def test_known_secrets_are_remembered_by_the_session(vault, tmp_path):
    known, log = tmp_path / "known", tmp_path / "b.txt"
    known.write_text("zebra-Moon-55\n")
    log.write_text("start\n")
    s = vault.start(log)
    vault.add(s, known=known)
    with log.open("a") as f:
        f.write("they said zebra-Moon-55 opens the door\n")
    cli(vault, "done", "All work is done now", "--author", "me", "--session", s)
    assert b"zebra" not in vault.read(s) and b"zebra" not in everything(vault)     # and the list itself is not in the vault
    known.unlink()
    with log.open("a") as f:
        f.write("and zebra-Moon-55 again\n")
    with pytest.raises(VaultError, match="Nothing was locked"):
        vault.add(s)
    assert len(vault.pieces(s)) == 2
    vault.add(s, known="none")
    assert len(vault.pieces(s)) == 3


def test_a_secret_named_late_is_reported_wherever_someone_looks(vault, tmp_path):
    known, log = tmp_path / "known", tmp_path / "c.txt"
    known.write_text("zebra-Moon-55\n")
    log.write_text("they said zebra-Moon-55 opens the door\n")
    s = vault.start(log)
    vault.add(s)
    told = vault.add(s, known=known).text()                                       # nothing new in the log, and still
    assert "WARNING" in told and "piece 1" in told and "zebra" not in told
    for text in (cli(vault, "removed", s), cli(vault, "verify", s, ok=3), cli(vault, "share", s, tmp_path / "o")):
        assert "WARNING" in text and "piece 1" in text
    assert "Do NOT hand it over" in cli(vault, "share", s, tmp_path / "o2")


def test_a_secret_recognised_late_is_reported_by_share(vault, tmp_path):
    log = tmp_path / "a.txt"
    log.write_text("try zebra-Moon-55 at the door\n")
    s = vault.start(log)
    vault.add(s)
    with log.open("a") as f:
        f.write("DB_PASSWORD=zebra-Moon-55\n")
    assert "WARNING" in vault.add(s).text()
    for text in (cli(vault, "removed", s), cli(vault, "verify", s, ok=3), cli(vault, "close", s), cli(vault, "share", s, tmp_path / "o")):
        assert "WARNING" in text and "piece 1" in text and "zebra" not in text


def test_a_table_split_over_two_pieces(vault, tmp_path):
    log = tmp_path / "log.txt"
    log.write_text("exporting users\nid,login,password\n")
    s = vault.start(log)
    vault.add(s)
    for i in range(3):                                                             # and a third and a fourth piece of the same table
        with log.open("a") as f:
            f.write(f"{i},ann,tulip-garden-seven{chr(97 + i)}\n")
        Vault(vault.folder).add(s)
    assert b"tulip" not in vault.read(s)
    with log.open("a") as f:
        f.write("done\n\nthe password for the lab is\n")
    vault.add(s)
    with log.open("a") as f:
        f.write("Walnut-igloo-11\n")
    vault.add(s)
    cleaned = vault.read(s)
    assert b"Walnut" not in cleaned or "WARNING" in vault.share(s, tmp_path / "o")


def test_scan_can_look_into_the_locked_session_itself(vault, tmp_path, monkeypatch):
    """What a scan of the log cannot show: here the pieces were locked while the detector missed something."""
    log = tmp_path / "log.txt"
    log.write_text(f"DB_PASSWORD={WORD}\nmore\n")
    with monkeypatch.context() as m:
        m.setattr("vault.redact.look", lambda *a: [])
        s = vault.start(log)
        vault.add(s)
    assert WORD.encode() in vault.read(s)
    told = cli(vault, "scan", s, "--reveal")
    assert "STILL IN IT" in told and WORD in told
    warned = cli(vault, "share", s, tmp_path / "o")
    assert "WARNING" in warned and "log line 1" in warned and WORD not in warned
    assert "STILL" not in cli(vault, "scan", log)


def test_the_hint_for_a_lost_owner_key_works_as_it_stands(vault, three, tmp_path):
    (vault.folder / "owner.key").unlink()
    told = cli(vault, "read", three, ok=2)
    hint = re.search(r"python3 -m vault (recover .*)", told)[1].replace("RECOVERY-KEY-FILE", str(tmp_path / "usb/recovery.key")).replace("NEW-FILE", str(tmp_path / "usb/new.key"))
    cli(vault, *hint.split())
    assert vault.read(three)


def test_drill_refuses_every_key_but_the_recovery_key(vault, three, tmp_path):
    with pytest.raises(VaultError, match="OWNER key"):
        vault.drill(vault.folder / "owner.key")
    out = tmp_path / "out"
    vault.share(three, out)
    with pytest.raises(VaultError, match="not the recovery key"):
        vault.drill(out / "key.txt")


def test_the_whole_folder_can_be_read_and_a_backup_without_the_owner_key_cannot(vault, three, tmp_path):
    readme = (ROOT / "vault/README.md").read_text()
    assert "whoever has the whole vault folder can read everything" in readme.lower()
    command = re.search(r"^tar .*$", readme, re.M)[0].replace("~/.done-vault", str(vault.folder)).replace("/media/backup", str(tmp_path))
    (vault.folder / ".owner.key.77.part").write_text("left behind")
    subprocess.run(command, shell=True, check=True, cwd=tmp_path, capture_output=True)
    subprocess.run(["tar", "-xzf", str(next(tmp_path.glob("*.tar.gz"))), "-C", str(tmp_path / "usb")], check=True)
    copy = next((tmp_path / "usb").rglob("recovery.pub")).parent
    assert not list(copy.rglob("*owner.key*"))
    with pytest.raises(VaultError):
        Vault(copy).read(three)
    Vault(copy).recover(tmp_path / "usb/recovery.key", tmp_path / "usb/n.key")
    assert Vault(copy).read(three) == vault.read(three)


def test_prices_in_the_readme_are_the_tool_s_own():
    readme = (ROOT / "vault/README.md").read_text()
    zcash, arweave = storage.Zcash().estimate(2_000_000), storage.Arweave().estimate(2_000_000)
    assert f"${zcash.low:.0f} to ${zcash.high:.0f} once" in readme and f"{arweave.low * 100:.0f} to {arweave.high * 100:.0f} cents once" in readme
