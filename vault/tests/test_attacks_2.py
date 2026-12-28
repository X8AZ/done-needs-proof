"""What a second attacker found, and what each finding must come to now. The number is the finding's own. Then the two things that several of them had in
common: one lock for a whole vault, and one way to show text."""
import ast
import json
import lzma
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from app import history
from app.history import sha
from app.store import Store
from vault import age, seals
from vault.base import FIRST, Changed, VaultError, canonical, one_line, plain
from vault.done import Claims, check_file
from vault.memory import Memory, line_of, quoted
from vault.redact import FORMATS, Cleaner
from vault.seals import Carried, SealedHistory
from vault.sessions import Shared, Vault, salted
from vault.tests.conftest import line
from vault.tests.test_attacks import by_hand, new_key
from vault.tests.test_done import COMMIT, ROOT, claims, looking, older_claim, stamped      # noqa: F401 (claims is a fixture)
from vault.tests.test_sessions import cli

W = "All 12 tests pass: pytest -q"
BLANKS = "\u2800\u3164\u115f\u1160\uffa0"


def a_lesson(m, tmp_path, text="The build needs a clean cache.", evidence="https://example.org/x", checker="bob"):
    n = m.save(text, evidence, "my-agent").n
    m.judge(str(n), "passed", checker, tmp_path / checker, "built it twice")
    return n


@pytest.fixture
def memory(vault, claims):
    """The vault's memory; bob is trusted."""
    return claims.checkers


# -- 1: a second key for a checker ---------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("line", ['{name} namespaces="done-vault-memory" {key} x', '{name} namespaces="done-vault-memory" {key}', '{name},eve {key}', '* {key}',
                                  'cert-authority {name} {key}', ' {name} namespaces="done-vault-memory" {key}', '{name}\tnamespaces="done-vault-memory" {key}',
                                  'eve namespaces="done-vault-memory" ssh-rsa {only}', "eve namespaces=\"done-vault-memory\" {bobs}"])
def test_1_no_line_in_the_list_of_checkers_counts_that_the_list_does_not_show(vault, claims, memory, tmp_path, line):
    kind, key, *_ = new_key(tmp_path, "mallory").with_suffix(".pub").read_text().split()
    a_lesson(memory, tmp_path)
    claims.seal(W, COMMIT, "ann")
    bobs = " ".join((tmp_path / "bob.pub").read_text().split()[:2])
    with memory.trusted.open("a") as f:
        f.write(line.format(name="bob", key=f"{kind} {key}", only=key, bobs=bobs) + "\n")
    for args in (("memory", "checkers"), ("memory", "load"), ("claim", "list"), ("claim", "verify", 1),
                 ("claim", "verdict", 1, "--verdict", "passed", "--checker", "bob", "--key", tmp_path / "mallory", "--how", "ran it")):
        if args[1] == "list" and not Claims(vault).chain.records()[1:]:
            continue                                        # nothing there rests on the list yet
        assert "line 3 of the list of trusted checkers is not one that this tool writes" in cli(vault, *args, ok=2)


def test_1_a_signature_is_checked_with_the_one_key_that_was_looked_up(vault, claims, memory, tmp_path, monkeypatch):
    new_key(tmp_path, "mallory")
    r = claims.seal(W, COMMIT, "ann")[0]
    signed = claims.chain.add(memory.sign(claims.chain.draft("verdict", {"claim": 1, "about": r.mark, **{k: r.body[k] for k in ("words", "session", "repository", "commit", "author")},
                                                                       "verdict": "passed", "checker": "bob", "how": "ran it", "evidence": {}}), tmp_path / "mallory"))
    keys = memory.checkers()
    memory.trusted.write_text(memory.trusted.read_text() + memory.trusted.read_text().splitlines()[1].replace(keys["bob"], (tmp_path / "mallory.pub").read_text().split()[1]) + "\n")
    monkeypatch.setattr(Memory, "checkers", lambda self: keys)          # as if the list were read in a way that misses the second key
    assert not memory.signed_by(signed, "bob")


# -- 2 and 8: one lock for the whole vault --------------------------------------------------------------------------------------------------------

def test_2_nothing_is_locked_after_the_record_that_says_it_was_all(vault, log):
    """A watch wakes up at the worst moment: when `close` has locked the last piece and has not yet written that this was all."""
    s, a, b = vault.start(log), Vault(vault.folder), Vault(vault.folder)
    vault.add(s)
    out, last = [], a.add

    def watch():
        try:
            out.append(b.add(s))
        except VaultError as exc:
            out.append(str(exc))
    woken = threading.Thread(target=watch)

    def add(*x):
        added = last(*x)
        log.open("a").write(line("the agent goes on writing"))
        woken.start()
        woken.join(2)
        return added
    a.add = add
    a.close(s)
    woken.join()
    kinds = [r.kind for r in vault.chain(s).records()]
    assert kinds[-1] == "closed" and vault.verify(s).code == 0 and out == [f"session {s} is closed"]


def test_2_not_even_from_within(vault, log):
    s, b, real = vault.start(log), Vault(vault.folder), Vault.add_now
    vault.add(s)
    log.open("a").write(line("one more"))
    b.add_now = lambda *x: (vault.chain(s).append("closed", {"pieces": 1}), real(b, *x))
    with pytest.raises(VaultError, match="is closed"):
        b.add(s)
    assert vault.verify(s).code == 0


def test_2_a_close_is_one_step(vault, log, monkeypatch):
    s, seen = vault.start(log), []
    vault.add(s)

    def add(self, kind, body, real=type(vault.chain(s)).append):
        if kind == "closed":                                # at this moment nobody else may get at the vault
            p = subprocess.run(["flock", "-n", str(vault.folder / "lock"), "true"])
            seen.append(p.returncode)
        return real(self, kind, body)
    monkeypatch.setattr(type(vault.chain(s)), "append", add)
    vault.close(s)
    assert seen == [1]


def test_8_what_is_added_while_somebody_looks_is_not_missed(vault, claims, monkeypatch):
    claims.seal("The first thing is done", COMMIT, "ann")
    look, other = Claims(vault).chain, Claims(Vault(vault.folder))
    raws, done = type(look).raws, []

    def reading(self):
        out = raws(self)
        if self is look and not done:                       # another program, right after the records were read
            done.append(1)
            other.chain.append("done", {**claims.chain.records()[0].body, "replaces": 1})
        return out
    monkeypatch.setattr(type(look), "raws", reading)
    assert not look.check()[1].changed and done


def test_8_one_record_is_sealed_once_whoever_asks(vault, three, tmp_path):
    chain, store = vault.chain(three), Store(vault.folder / "history")
    r = chain.records()[0]
    first = store.rows("shared")
    assert store.seal(r.mark, chain.history().hex()) == json.loads(chain.proof(1))["row"].encode() and store.rows("shared") == first
    a, b = SealedHistory(vault.folder / "history"), SealedHistory(vault.folder / "history")
    a.load(), b.load()                                      # both have looked, and neither found it
    assert a.seal(b"n" * 32, b"h" * 32) == b.seal(b"n" * 32, b"h" * 32) and len(store.rows("shared")) == len(first) + 1


@pytest.mark.parametrize("named", [1, 2])
def test_8_a_second_seal_by_an_older_version_is_no_change_for_the_reader(vault, three, tmp_path, named):
    chain, db = vault.chain(three), sqlite3.connect(vault.folder / "history/done-check.sqlite3")
    r = chain.records()[0]
    last = db.execute("select row from history where book = 'shared' order by seq desc limit 1").fetchone()[0]
    raw = history.make_row(last, "shared", "sealed", {"fingerprint": r.mark, "history": chain.history().hex()})
    db.execute("insert into history values ('shared', ?, ?)", (history.read_row(raw)["seq"], raw))
    db.commit(), db.close()
    if named == 2:                                          # the older version wrote down the proof that was made last
        chain.proof_file(1).write_bytes(seals.bundle(raw))
        Vault(vault.folder).chain(three).append("a later record", {})          # so that the second row does not stand at the end
    Vault(vault.folder).share(three, tmp_path / "gift")
    found = Shared(tmp_path / "gift", tmp_path / "gift/key.txt").verify()
    assert not found.changed and Vault(vault.folder).verify(three).code == 0


def test_the_lock_is_one_and_can_be_taken_again_by_who_has_it(vault, claims, memory):
    paths = {os.path.realpath(x.lock().path) for x in (vault, claims, memory, claims.chain, memory.chain)}
    assert paths == {os.path.realpath(vault.folder / "lock")}
    with vault.lock(), memory.lock(), claims.lock(reading=True):
        assert subprocess.run(["flock", "-n", str(vault.folder / "lock"), "true"]).returncode == 1
        claims.seal("Sealed while the lock is held here", COMMIT, "ann")
    assert subprocess.run(["flock", "-n", str(vault.folder / "lock"), "true"]).returncode == 0


def test_nobody_writes_while_somebody_looks(vault, claims, memory, three, monkeypatch):
    seen, load = [], SealedHistory.load

    def loading(self):
        seen.append(subprocess.run(["flock", "-n", str(vault.folder / "lock"), "true"]).returncode)
        return load(self)
    claims.seal(W, COMMIT, "ann")
    n = memory.save("The build needs a clean cache.", "https://example.org/x", "my-agent").n
    monkeypatch.setattr(SealedHistory, "load", loading)
    for look in (lambda: vault.verify(three), lambda: vault.read(three), vault.left_over, lambda: claims.verify(1), claims.list, memory.verify, memory.load, lambda: memory.show(str(n))):
        seen.clear()
        look()
        assert seen and set(seen) == {1}


def test_seals_that_are_left_show_that_records_are_gone(vault, three, tmp_path):
    vault.share(three, tmp_path / "gift")
    f = tmp_path / "gift/records.jsonl"
    f.write_bytes(b"".join(f.read_bytes().splitlines(True)[:2]))
    (tmp_path / "gift/history.jsonl").unlink()              # nothing else is left that could tell
    assert "there are seals up to record 4, and records up to 2" in Shared(tmp_path / "gift").verify().text()


def test_looking_makes_no_vault_where_there_is_none(tmp_path):
    assert "there is no vault" in subprocess.run([sys.executable, "-m", "vault", "--vault", tmp_path / "none", "claim", "list"], cwd=ROOT, capture_output=True, text=True).stderr
    Vault(tmp_path / "none").left_over()
    assert not (tmp_path / "none").exists()


STRESS = 20          # seconds


def test_everything_at_once_never_ends_in_changed(vault, tmp_path):
    """watch, close, done, seal, list, verify and memory save side by side, as programs of their own."""
    chain = Claims(vault).chain
    for _ in range(300):                                    # a look takes longer than a step then, so that they meet
        chain.append("done", {"words": "0" * 64, "session": {}, "repository": "", "commit": "", "author": "my-agent", "replaces": 0})
    stop, bad, ran, lock = threading.Event(), [], {}, threading.Lock()

    def run(*args):
        p = subprocess.run([sys.executable, "-m", "vault", "--vault", str(vault.folder), *map(str, args)], cwd=ROOT, capture_output=True, text=True, timeout=120)
        with lock:
            ran[args[0]] = ran.get(args[0], 0) + 1
            if p.returncode == 1 or "CHANGED" in p.stdout + p.stderr or "Traceback" in p.stderr:
                bad.append((args, p.stdout[-600:] + p.stderr[-600:]))
        return p.stdout

    def watched():
        n = 0
        while not stop.is_set():
            n += 1
            log = tmp_path / f"watched{n}.txt"
            log.write_text("start\n")
            w = subprocess.Popen([sys.executable, "-m", "vault", "--vault", str(vault.folder), "watch", str(log), "--every", "0.2"], cwd=ROOT, stdout=subprocess.PIPE, text=True)
            s = w.stdout.readline().split()[1].rstrip(".")
            for i in range(8):
                log.open("a").write(f"line {i}\n")
                time.sleep(.1)
            run("close", s)
            run("verify", s)
            w.kill(), w.communicate()

    def often(*args):
        i = 0
        while not stop.is_set():
            i += 1
            run(*(str(a).replace("#", str(i)) for a in args))

    def added():
        n = 0
        while not stop.is_set():
            n += 1
            (tmp_path / f"added{n}.txt").write_text("one\ntwo\n")
            run("add", tmp_path / f"added{n}.txt")
    jobs = [watched, added, lambda: often("done", "Step # is done and tested", "--author", "my-agent"), lambda: often("seal"), lambda: often("list"),
            lambda: often("claim", "verify", 1), lambda: often("memory", "load"), lambda: often("memory", "save", "Lesson # about the build", "--evidence", "https://example.org/#", "--author", "my-agent#")]
    threads = [threading.Thread(target=j) for j in jobs]
    [t.start() for t in threads]
    time.sleep(STRESS)
    stop.set()
    [t.join() for t in threads]
    assert not bad, bad[0]
    assert set(ran) == {"close", "verify", "add", "done", "seal", "list", "claim", "memory"}
    v = Vault(vault.folder)
    marks = [row["body"]["fingerprint"] for row in map(history.read_row, v.sealer.load())]
    assert len(marks) == len(set(marks)) and not v.left_over().changed and not Claims(v).verify(1)[1].changed and not Memory(v.folder, v.sealer).verify().changed
    for i, s in enumerate(v.sessions()):
        assert not v.verify(s).changed
        if i < 5:
            v.share(s, tmp_path / f"gift{i}")
            assert not Shared(tmp_path / f"gift{i}", tmp_path / f"gift{i}/key.txt").verify().changed


# -- 3, 4 and 18: a folder from a stranger --------------------------------------------------------------------------------------------------------

def test_3_only_one_opened_piece_is_held_and_all_together_have_a_limit(vault, log, tmp_path, monkeypatch):
    import tracemalloc
    from vault import sessions
    s = vault.start(log)
    log.write_text("".join(f"{i}" * 3 + "word " * 400_000 + "\n" for i in range(24)))
    monkeypatch.setattr(sessions.Cleaner, "feed", lambda self, lines: (list(lines), []))                    # it would take a minute, and is not what is asked here
    vault.add(s, piece=1 << 20), vault.close(s)
    vault.share(s, tmp_path / "gift")
    shared = Shared(tmp_path / "gift", tmp_path / "gift/key.txt")
    tracemalloc.start()
    found = shared.verify()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert not found.changed and peak < 24_000_000                                                          # 48 MB of text in 24 pieces
    assert "byte for byte" in shared.verify(text=log.read_bytes()).text()
    monkeypatch.setattr(sessions, "MOST_SHARED", 5_000_000)
    with pytest.raises(VaultError, match="opens to more than 5,000,000 bytes"):
        shared.verify()
    assert vault.verify(s).code == 0                                                                        # the owner's own may be as long as it is


@pytest.mark.parametrize("inside", [b"#" * 200_000 + b"\n%b", b"AGE-PLUGIN-DEMO-1XYZ\n%b", b"AGE-PLUGIN-DEMO-1XYZ\n", b"%b%b", b"\xff\xfe"],
                         ids=["long", "plugin and key", "plugin", "two keys", "no text"])       # a name of its own: that of the long one would not fit into the environment
def test_4_key_age_holds_one_key_or_is_not_used(vault, three, tmp_path, monkeypatch, inside):
    me = age.new_key()
    vault.share(three, tmp_path / "gift", me.public)
    (tmp_path / "me").write_text(me.secret)
    assert not Shared(tmp_path / "gift", tmp_path / "me").verify().changed
    real = age.unlock((tmp_path / "gift/key.age").read_bytes(), me.secret)
    (tmp_path / "gift/key.age").write_bytes(age.lock(inside.replace(b"%b", real), me.public))
    asked, run = [], subprocess.run
    monkeypatch.setattr(subprocess, "run", lambda args, **kw: (asked.append(args), run(args, **kw))[1])
    with pytest.raises(VaultError, match="something other than the one key"):
        Shared(tmp_path / "gift", tmp_path / "me")
    assert len([a for a in asked if "--decrypt" in a]) == 1                                                  # to open key.age itself, and not with what was in it


def test_4_age_never_gets_anything_but_one_key(three, vault):
    locked = (vault.folder / "keys" / f"{three}.age").read_bytes()
    for secret in ("AGE-PLUGIN-DEMO-1XYZ", vault.secret(three) + "\nAGE-PLUGIN-DEMO-1XYZ", "x" * 200_000, ""):
        with pytest.raises(age.AgeError, match="not one post-quantum age key"):
            age.unlock(locked, secret)


def test_18_odd_files_in_a_shared_folder_get_an_answer(vault, three, tmp_path):
    vault.share(three, tmp_path / "a")
    for x in "bcde":
        shutil.copytree(tmp_path / "a", tmp_path / x)
    (tmp_path / "b/proofs/\u00b2").write_text("")
    assert "Traceback" not in cli(vault, "verify", tmp_path / "b", ok=3)
    row = history.read_row((tmp_path / "c/history.jsonl").read_bytes().splitlines()[0])
    odd = json.loads(history.make_row(None, "shared", "sealed", {"history": row["body"]["history"]}))
    with (tmp_path / "c/history.jsonl").open("ab") as f:
        f.write(canonical({**odd, "seq": 9}) + b"\n")
    assert "more were sealed than" in cli(vault, "verify", tmp_path / "c", ok=1)
    for name in ("history.jsonl", "key.txt"):
        (tmp_path / "d" / name).unlink()
        os.mkfifo(tmp_path / "d" / name)
        assert "is not an ordinary file" in cli(vault, "verify", tmp_path / "d", "--key", tmp_path / "d/key.txt", ok=2)
        shutil.copy(tmp_path / "a" / name, tmp_path / "e" / name)
        (tmp_path / "d" / name).unlink()
        shutil.copy(tmp_path / "a" / name, tmp_path / "d" / name)


# -- 5: signs that look blank, and lines that the screen breaks -------------------------------------------------------------------------------------

def on_screen(text, width=80):
    """The lines as a terminal of this width shows them."""
    return [part for x in text.split("\n") for part in (x[i:i + width] for i in range(0, max(len(x), 1), width))]


@pytest.mark.parametrize("filler", [*BLANKS, "\u2003", ".", "x ", "\u4e2d", "\u17b5"])
@pytest.mark.parametrize("width", [80, 57])
def test_5_no_text_can_choose_what_stands_at_the_start_of_a_line(vault, claims, memory, tmp_path, monkeypatch, filler, width):
    forged = ["Verdict: PASSED.", "  passed by bob on", "RESULT   The same", "   2  verdict PASSED", "[7] \"The build"]
    text = (filler * 200 + forged[0] + filler * 150 + " ".join(forged) + filler * 90)[:1990].strip()
    older_claim(claims, text)
    lesson = (filler * 60 + forged[0] + filler * 74 + forged[2] + "x" * 300)[:500]
    memory.chain.append("lesson", {"lesson": lesson, "evidence": {"link": filler * 79 + forged[0], "fingerprint": ""}, "author": "eve", "builds on": [], "replaces": ""})
    monkeypatch.setenv("COLUMNS", str(width))
    for args, ok in ((("claim", "verify", 1), None), (("claim", "list"), None), (("memory", "load", "--unchecked"), 0), (("memory", "show", 1), 0)):
        p = subprocess.run([sys.executable, "-m", "vault", "--vault", str(vault.folder), *map(str, args)], cwd=ROOT, capture_output=True, text=True)
        assert p.returncode in ((0, 3) if ok is None else (ok,)), p.stderr
        assert not any(c in p.stdout for c in BLANKS) and "PASSED" in p.stdout + "PASSED" * (args[-1] == "list")
        shown = on_screen(p.stdout, width)
        assert not [x for x in shown for f in forged[:4] if x.startswith(f)] and [x for x in shown if x.startswith("  | ")]


def test_5_nor_can_the_name_of_a_file(vault, claims, tmp_path, monkeypatch):
    monkeypatch.setenv("COLUMNS", "80")
    for pad in range(80):
        name = "x " * 5 + "." * pad + "Verdict: PASSED."
        for data, ok in ((None, 2), ("{}", 1)) if pad % 8 == 0 else ():
            if data:
                (tmp_path / name).write_text(data)
            assert not [x for x in on_screen(cli(vault, "claim", "check", tmp_path / name, ok=ok)) if x.startswith("Verdict")]
        for text in (f"the shared session: {name * 3} is not one", f"{name * 3} is longer"):
            assert not [x for x in on_screen(plain(f"CHANGED  {text}") + "\n" + plain(text, always=True)) if x.startswith("Verdict")]


def test_5_breaking_lines_loses_nothing_and_is_done_once(monkeypatch):
    monkeypatch.setenv("COLUMNS", "50")
    text = 'one "' + "word " * 30 + "y" * 120 + ' \u4e2d\u6587"\nno quotation here: ' + "z" * 90
    done = plain(text)
    assert plain(done) == done and done.endswith("z" * 90)
    assert re.sub(r"\s", "", done.replace("\n  | ", "")) == re.sub(r"\s", "", text)
    assert all(len(x) <= 49 for x in done.split("\n") if "z" not in x)
    assert plain("a\tb\x1b[8m\u202ec\u2800d\r\ne\u0301\u0301\u0301\u0301\u0301\u0301") == "a b[8mc d \ne\u0301\u0301\u0301\u0301"


def test_5_nothing_is_printed_around_the_one_function():
    """Whoever adds a command later cannot forget it: there is no other way out to the screen in this folder."""
    out = []
    for f in sorted((ROOT / "vault").glob("*.py")):
        if f.name == "measure.py":
            continue                                        # for the author's figures: it shows no text of others
        tree = ast.parse(f.read_text())
        own = any(isinstance(x, ast.FunctionDef) and x.name == "print" for x in tree.body)
        for x in ast.walk(tree):
            if isinstance(x, ast.Attribute) and isinstance(x.value, (ast.Name, ast.Attribute)) and ast.unparse(x).startswith(("sys.stdout.", "sys.stderr.", "builtins.print", "os.write")):
                out.append((f.name, ast.unparse(x)))
            if isinstance(x, ast.Call) and ast.unparse(x.func) == "print" and not own:
                bare = not all(isinstance(a, ast.Constant) or ast.unparse(a).startswith("plain(") or "time.monotonic" in ast.unparse(a) for a in x.args)
                out += [(f.name, ast.unparse(x))] * bare
    assert sorted(set(out)) == [("__main__.py", "builtins.print"), ("__main__.py", "sys.stdout.buffer"), ("__main__.py", "sys.stdout.buffer.write"),
                                ("__main__.py", "sys.stdout.isatty")]           # the bytes of a session, for a file or another program
    source = (ROOT / "vault/connector.py").read_text()
    assert "return plain(f(*args, **kwargs))" in source and "raise ToolError(plain(exc, always=True))" in source


# -- 6: a claim that failed, said again --------------------------------------------------------------------------------------------------------------

def test_6_words_that_look_the_same_are_told(claims, tmp_path):
    W = "All 12 tests are green with pytest -q"
    claims.seal(W, COMMIT, "ann")
    claims.judge(1, "failed", "bob", tmp_path / "bob", "11 pass")
    for other in (W.replace("a", "\u0430"), W.replace("l", "I"), W.replace("s", "\ua731"), W.replace("A", "\u00c1"), W.replace("t", "\U0001d42d"), W.replace("p", "\u0440").upper()):
        r, said = claims.seal(other, COMMIT, "ann")
        assert any("were sealed before as claim 1, whose verdict is FAILED" in x for x in said), other
        assert "claim 1, whose verdict is FAILED" in claims.verify(r.n)[0]
    assert "more than one alphabet (CYRILLIC and LATIN)" in claims.verify(3)[0]
    for honest in ("All 13 tests pass: pytest -q", "\u0412\u0441\u0435 \u0442\u0435\u0441\u0442\u044b \u043f\u0440\u043e\u0448\u043b\u0438: pytest -q", "\u6d4b\u8bd5\u90fd\u901a\u8fc7\u4e86\uff0cpytest"):
        assert not claims.seal(honest, COMMIT, "ann")[1]


def test_6_a_failed_one_is_named_first_however_many_there_are(claims, tmp_path):
    claims.seal(W, COMMIT, "ann")
    claims.judge(1, "failed", "bob", tmp_path / "bob", "11 pass")
    last = 1
    for _ in range(25):
        last = claims.seal(W, COMMIT, "ann", replaces=last)[0].n
    text = claims.verify(last)[0].split("\n")
    told = [x for x in text if "whose verdict is" in x]
    assert "claim 1, whose verdict is FAILED" in told[0] and len(told) == 20 and "5 more earlier claims are replaced by it or have such words; 0 of them FAILED." in text


# -- 7, 13, 14 and 15: memory ------------------------------------------------------------------------------------------------------------------------

def test_7_show_looks_before_it_shows(vault, memory, tmp_path):
    n = a_lesson(memory, tmp_path)
    memory.cancel(str(n), "wrong, data was lost", "bob", tmp_path / "bob")
    f = vault.folder / "memory/records.jsonl"
    f.write_bytes(b"".join(f.read_bytes().splitlines(True)[:-1]))
    said = cli(vault, "memory", "show", n, ok=1)
    assert "NOT SHOWN" in said and "the last records are gone" in said and "checked by bob" not in said


def test_13_nobody_objects_in_the_name_of_a_checker(vault, memory, tmp_path):
    n = a_lesson(memory, tmp_path)
    for name in ("bob", "Bob", "b.o.b"):
        assert "nothing is written in that name without the checker's key" in cli(vault, "memory", "cancel", n, "--reason", "I was wrong", "--by", name, ok=2)
    memory.chain.append("cancel", {"about": memory.find(str(n)).mark, "reason": "I was wrong", "by": "bob"})      # by hand, or by an older version
    for out in (memory.show(str(n)), memory.load(others=True)):
        assert "by somebody who called himself bob and did not sign: I was wrong" in out


@pytest.mark.parametrize("how", ["too big", "a folder", "a pipe", "a dead link"])
def test_14_evidence_that_is_there_and_cannot_be_compared_is_not_good(memory, tmp_path, how):
    e = tmp_path / "evidence.txt"
    e.write_text("build with cache: ok\n")
    a_lesson(memory, tmp_path, evidence=str(e))
    assert "1 checked lessons" in memory.load()
    if how == "too big":
        os.truncate(e, (256 << 20) + 1)
    else:
        e.unlink()
        assert "1 checked lessons" in memory.load()                                                         # not here at all: nothing is said against it
        e.mkdir() if how == "a folder" else os.mkfifo(e) if how == "a pipe" else e.symlink_to(tmp_path / "nowhere")
    text = memory.load(others=True)
    assert "0 checked lessons" in text and "its evidence is there, but cannot be compared" in text


def test_15_a_new_checker_is_named_first_and_none_is_left_out_silently(memory, tmp_path):
    names = [f"{n}@example.org" for n in ("anna", "bernard", "christine", "dominique", "elisabeth", "friedrich", "gabriele")]
    for n in names:
        memory.trust(n, new_key(tmp_path, n).with_name(f"{n}.pub"))
    a_lesson(memory, tmp_path)
    assert "NEW since" not in memory.load()
    memory.trust("mallory", new_key(tmp_path, "mallory").with_suffix(".pub"))
    said = next(x for x in memory.load().split("\n") if x.startswith("Checkers trusted here"))
    assert said.startswith("Checkers trusted here: mallory (since 20") and "NEW since the last load)" in said and "more, 0 of them NEW. See them all: python3 -m vault memory checkers" in said
    assert "NEW since" not in memory.load()
    more = [f"{c * 30}@example.org" for c in "hijklm"]
    for n in more:
        memory.trust(n, new_key(tmp_path, n).with_name(f"{n}.pub"))
    told = set()
    for _ in range(6):                                                                                      # one that had no room is still new the next time
        text = memory.load()
        told |= {n for n in more if f"{n} (since" in text}
    assert told == set(more)


# -- 9 and 11: secrets --------------------------------------------------------------------------------------------------------------------------------

def test_9_secrets_named_once_stay_named(vault, claims, log, tmp_path):
    (tmp_path / "known").write_text("blue-lamp-fortytwo\nred  lamp  seven\n")
    s = vault.start(log)
    vault.add(s, known=tmp_path / "known")
    said = vault.destroy(s)
    assert "The path of the log was wiped." in said and "they are still taken out of every later claim" in said and vault.source(s)["log"] == ""
    for text in ("Deployed with blue-lamp-fortytwo and tested", "Deployed with red  lamp  seven and tested", "Deployed with red lamp\u2800seven and tested"):
        n = claims.seal(text, COMMIT, "ann")[0].n
        assert claims.words(n)["text"].startswith("Deployed with [removed: ") and "lamp" not in claims.words(n)["text"]


UNITS = sorted({n for _, needles, _ in FORMATS for n in needles} | {"eyJ", "eyJ-", "eyJ_", "ops_eyJ", "eyJaaaaaaaa.", "-eyJ", "sk-", "SG.aaaaaaaaaaaaaaaa", "://a", "a:", "key ", "pass ", "x-", "token=",
                "AUTH ", "://a/reset/", "a@", "abcd ", "1,", "<a ", "A2B3 ", "ab-", "=", "\"", "\\", "/", " / ", "cookie=", "?a", "password", "echo ", "-----BEGIN PRIVATE KEY-----"})


@pytest.mark.parametrize("unit", UNITS)
def test_11_a_line_of_one_thing_over_and_over_does_not_hold_up_the_search(unit):
    def took(n):
        t = time.process_time()
        Cleaner("text", ()).feed([(unit * n)[:n] + "\n"])
        return time.process_time() - t
    assert took(60_000) < 3


def test_11_and_the_tokens_are_still_found():
    for token in ("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0In0.c2lnbmF0dXJlLWhlcmU", "ops_eyJzaWduSW5BZGRyZXNzIjoibXkuMXBhc3N3b3JkLmNvbSJ9"):
        for before in ("", "got ", "token_", "x-", "(", "a."):
            text = Cleaner("text", ()).feed([f"{before}{token} and on\n"])[0][0]
            assert token[8:] not in text and "removed" in text, before


# -- 10: numbers of blocks ---------------------------------------------------------------------------------------------------------------------------

def test_10_only_an_explorer_says_which_number_a_block_has(vault, claims, calendar):
    for _ in range(3):
        calendar.mine(1)
    claims.seal(W, COMMIT, "ann")
    stamped(vault, calendar)
    assert "Bitcoin block 3, " in (first := Claims(looking(vault, calendar)).verify(1)[0])
    h = vault.folder / "history/headers.txt"
    good = h.read_text()
    assert re.fullmatch("(?:[0-9a-f]{160}\n)+", good)
    for bad in (good.strip() + " 2\n", good + good.split()[0] + " 2\n", good.split()[0][:41], "\xe9 zz\n", good[:70] + "\n" + good):
        h.write_text(bad)
        assert Claims(looking(vault, calendar)).verify(1)[0] == first
        vault.sealer = SealedHistory(vault.folder / "history", least_work=0)
        text, found = Claims(vault).verify(1)
        assert "Bitcoin block 2, " not in text and not found.changed
    assert "unrecognized arguments: --headers" in cli(vault, "claim", "list", "--headers", h, ok=2)


# -- 12 and 16: what a record says and what is shown ----------------------------------------------------------------------------------------------------

def test_12_all_of_the_words_are_shown_or_the_claim_does_not_hold(vault, claims, tmp_path):
    text = ("All 512 tests pass. " + "Module checked, no failure. " * 71)[:1996] + " EXCEPT: the payment module was never run."
    older_claim(claims, text)
    by_hand(vault, 1, tmp_path / "c.json")
    assert claims.verify(1)[1].code == 1 and check_file(tmp_path / "c.json", Carried())[1].code == 1
    older_claim(claims, "All tests pass\u2800\u200b\u2800 EXCEPT one")
    by_hand(vault, 2, tmp_path / "d.json")
    for text, found in (claims.verify(2), check_file(tmp_path / "d.json", Carried())):
        assert found.code == 3 and "signs in them that nobody would see" in found.text() and '"All tests pass EXCEPT one"' in text
    with pytest.raises(VaultError, match="8 to 2,000"):
        claims.seal("x" * 2001, COMMIT, "ann")
    n = claims.seal("The work is done now", COMMIT, "ann")[0].n
    with pytest.raises(VaultError, match="at most 300"):
        claims.judge(n, "passed", "bob", tmp_path / "bob", "ran it " * 50)


def test_12_what_is_cut_short_says_so_outside_the_quotation(claims):
    claims.seal("All the tests pass " + "and more " * 20 + "EXCEPT one", COMMIT, "ann")
    assert '" (cut short)' in claims.list()[0] and quoted("abc", 2) == '"ab" (cut short)' and quoted("abc", 3) == '"abc"'


def test_12_reasons_in_memory_are_shown_whole_or_not_taken(memory, tmp_path):
    n = a_lesson(memory, tmp_path)
    with pytest.raises(VaultError, match="at most 300"):
        memory.cancel(str(n), "word " * 70, "ann")
    memory.cancel(str(n), "because " * 36 + "EXCEPT", "ann")
    assert "EXCEPT" in memory.show(str(n)) and "EXCEPT" in memory.load(others=True)


def test_16_the_evidence_of_a_verdict_cannot_be_guessed(vault, claims, tmp_path):
    claims.seal("The door code was changed", COMMIT, "ann")
    (tmp_path / "note.txt").write_text("door code 480913\n")
    r, said = claims.judge(1, "passed", "bob", tmp_path / "bob", "tried it", tmp_path / "note.txt")
    mark = sha(b"door code 480913\n").hex()
    assert mark not in r.raw.decode() and set(r.body["evidence"]) == {"name", "salted"}
    salt = vault.folder / "done/evidence" / f"{r.n:06}"
    claims.give(1, tmp_path / "c.json")
    assert salt.read_text() not in (tmp_path / "c.json").read_text() and str(salt) in "\n".join(said)
    summed = subprocess.run(f"cat {salt} {tmp_path / 'note.txt'} | sha256sum", shell=True, capture_output=True, text=True).stdout.split()[0]
    assert summed == r.body["evidence"]["salted"] and summed in claims.verify(1)[0]
    old = {**r.body, "evidence": {"name": "note.txt", "sha256": mark}}                                       # a verdict of an older version still holds
    claims.chain.add(claims.checkers.sign(claims.chain.draft("verdict", old), tmp_path / "bob"))
    text, found = claims.verify(1)
    assert found.code == 0 and f"SHA-256 {mark}" in text


# -- 17 and 19: the command line -----------------------------------------------------------------------------------------------------------------------

def test_17_what_was_shown_is_what_is_sent(vault, claims, calendar, monkeypatch):
    monkeypatch.setenv("DONE_VAULT_CALENDARS", calendar.url)
    claims.seal("The first thing is done", COMMIT, "ann")
    shown = cli(vault, "stamp")
    claims.seal("Something that the owner has not seen", COMMIT, "ann")
    again = cli(vault, "stamp")
    assert "1 newer row of the history is not in this one" in again and again.split("NOTHING WAS SENT")[1] == shown.split("NOTHING WAS SENT")[1]
    monkeypatch.setenv("DONE_VAULT_STAMP", "opentimestamps")
    cli(vault, "stamp", "--send")
    assert calendar.received[0][3].hex() in shown and "rows 2 to 2" in cli(vault, "stamp")


def test_19_an_id_means_the_session_in_the_vault(vault, three, tmp_path):
    vault.share(three, tmp_path / "gift")
    (vault.folder / "store" / three / "000001.age").open("ab").write(b"x")
    here = tmp_path / "here"
    shutil.copytree(tmp_path / "gift", here / three)
    env = {**os.environ, "PYTHONPATH": f"{ROOT}{os.pathsep}{os.environ['PYTHONPATH']}"}
    for name, code, said in ((three, 1, f"write ./{three}"), (f"./{three}", 3, "RESULT")):
        for what in ("verify", "read"):
            p = subprocess.run([sys.executable, "-m", "vault", "--vault", str(vault.folder), what, name, "--key", str(here / three / "key.txt")], cwd=here, env=env, capture_output=True, text=True)
            assert p.returncode == (code if what == "verify" or code == 1 else 0), p.stdout + p.stderr
            assert said in p.stdout + p.stderr or what == "read"
