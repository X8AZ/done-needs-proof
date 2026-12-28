import json
import lzma
import os
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from vault import age, storage
from vault.base import VaultError, canonical, sha
from vault.seals import Journal, SealError, Standing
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
        p = subprocess.Popen(args, cwd=ROOT, stdout=subprocess.PIPE, text=True)
        with log.open("a") as f:
            f.write(line(text))
        deadline = time.time() + 40
        while time.time() < deadline and not (vault.sessions() and log.stat().st_size == max([x["to"] for x in vault.places(vault.sessions()[0]).values()] or [0])):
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
    found = vault.verify(three)
    assert found.code == 3 and "never closed" in found.text()                    # all that can be said without an earlier look
    assert "was seen before and is gone" in said(vault.verify(three, seen=(seen.n, seen.mark)))


def test_a_rewritten_journal_is_caught_with_an_older_copy(vault, three, tmp_path):
    shutil.copy(vault.folder / "journal.jsonl", tmp_path / "mine.jsonl")
    vault.share(three, tmp_path / "out")
    out = tmp_path / "out"
    rewrite(out, lambda rows: rows[0].update(ts="2020-01-01T00:00:00Z"))
    (out / "journal.jsonl").unlink()
    forged = Journal(out / "journal.jsonl")
    for n, raw in enumerate((out / "records.jsonl").read_bytes().splitlines(), 1):
        (out / "proofs" / f"{n:06}").write_bytes(forged.seal(sha(raw)))
    assert Shared(out, out / "key.txt").verify().code == 0                       # the sender's own journal shows nothing against the sender
    assert Shared(out, out / "key.txt", Journal(tmp_path / "mine.jsonl")).verify().code == 1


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
    assert reader.verify().code == 0 and reader.read() == vault.read(three)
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

    def seal(self, fingerprint):
        if self.mood == "down":
            raise SealError("nobody answers")
        self.given.append(fingerprint)
        return b"promise"

    def check(self, fingerprint, proof):
        return Standing("waiting", "only promised so far") if proof == b"promise" else Standing("sealed", "ok") if proof == b"final" else Standing("wrong", "?")

    def newer(self, fingerprint, proof):
        return b"final" if self.mood == "final" else None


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


def test_the_journal_takes_fingerprints_only_and_notices_edits(tmp_path):
    j = Journal(tmp_path / "j")
    with pytest.raises(TypeError):
        j.seal(b"the text itself")
    a, b = j.seal(sha(b"a")), j.seal(sha(b"b"))
    assert j.check(sha(b"a"), a).kind == "sealed" and j.check(sha(b"b"), a).kind == "wrong"
    for bad in (b"", b"[]", b"{}", b'{"is":"x","journal line":99}', b'{"is":"x","journal line":0}', b'{"is":"x","journal line":true}'):
        assert j.check(sha(b"a"), bad).kind == "wrong"
    (tmp_path / "j").write_bytes((tmp_path / "j").read_bytes().replace(sha(b"a").hex().encode(), sha(b"c").hex().encode()))
    assert j.check(sha(b"b"), b).kind == "wrong"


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
    cli(vault, "verify", tmp_path / "o", "--key", tmp_path / "o/key.txt")
    assert "[NOT BUILT]" in cli(vault, "prices", s)
    assert "Session-Log: " in cli(vault, "log-line", s)
    cli(vault, "drill", "--recovery", tmp_path / "usb/recovery.key")
    cli(vault, "destroy", s, ok=2)
    cli(vault, "destroy", s, "--yes")
    cli(vault, "verify", s, ok=3)
    cli(vault, "verify", "nosuch", ok=2)
    os.remove(vault.folder / "owner.pub")
    assert "there is no vault" in cli(vault, "list", ok=2)
