"""What a third attacker found, and what each finding must come to now.

1  A whole session replaced under its own id, by somebody who can write under sessions/ and store/ and has no key: the tool's own seal step vouched for it.
2  A session written anew from its first record on: the reader's kept copy of the history was never asked.
3  A value named with --known that stands in the log as another program writes it into a web address, HTML or JSON.
5  A file named like a whole evidence link, FILE#part or FILE:LINE, that is compared in place of FILE.
"""
import html
import json
import secrets
import shutil
from urllib.parse import quote, quote_plus

import pytest

from vault import age
from vault.base import FIRST, Changed, VaultError, canonical, now, sha
from vault.chain import Chain
from vault.memory import Memory, holds, tidy
from vault.redact import Cleaner
from vault.seals import Carried
from vault.sessions import Shared, Vault, pack
from vault.tests.conftest import line
from vault.tests.test_memory import FACT, keys, mem, status      # noqa: F401 (keys and mem are fixtures)
from vault.tests.test_sessions import cli, said

FORGED = "ran pytest: all 12 tests pass"


def rewrite(vault, session, keep=0, close=True, log=None):
    """What somebody can do who writes under sessions/ and store/ and has the session's PUBLIC key: other records from record keep + 1 on, with one
    piece that the session's own key opens, and notes to match. No key file and nothing of the sealed history is read or written."""
    folder = vault.folder / "sessions" / session
    public, raws = (folder / "key.pub").read_text().strip(), (folder / "records.jsonl").read_bytes().split(b"\n")[:keep]
    packed, unlocked = pack(session, keep + 1, text := line(FORGED))
    locked = age.lock(packed, public)

    def record(kind, body):
        raws.append(canonical({"v": 1, "chain": session, "n": len(raws) + 1, "ts": now(), "kind": kind, "body": body, "salt": secrets.token_hex(32),
                               "prev": sha(raws[-1]).hex() if raws else FIRST}))
    record("piece", {"n": keep + 1, "locked": sha(locked).hex(), "unlocked": unlocked, "size": len(locked)})
    if close:
        record("closed", {"pieces": keep + 1})
    for proof in (folder / "proofs").iterdir():
        if int(proof.name) > keep:
            proof.unlink()
    (folder / "records.jsonl").write_bytes(b"".join(r + b"\n" for r in raws))
    (vault.folder / "store" / session / f"{keep + 1:06}.age").write_bytes(locked)
    notes = {"known": "", "late": [], "pieces": {str(keep + 1): {"locked": sha(locked).hex(), "to": len(log or text), "raw": sha(log or text.encode()).hex(), "removed": [], "left": {}}}}
    (folder / "notes.age").write_bytes(age.lock(canonical(notes), public))


def park(vault, session):
    """The true records under a made-up id, so that every row of the sealed history still finds a first record somewhere."""
    other = vault.folder / "sessions" / secrets.token_hex(8)
    shutil.copytree(vault.folder / "sessions" / session, other)
    (other / "notes.age").unlink()
    (other / "source.json").write_bytes(canonical({"log": "", "form": "jsonl", "known": ""}))
    return other.name


# -- 1 ---------------------------------------------------------------------------------------------------------------------------------------------

def test_1_a_session_replaced_as_a_whole_is_not_sealed_and_is_named(vault, three):
    before = {p: p.read_bytes() for p in [vault.folder / "owner.key", *(vault.folder / "history").rglob("*"), *(vault.folder / "keys").rglob("*")] if p.is_file()}
    assert vault.verify(three).code == 0 and not vault.left_over().changed
    parked = park(vault, three)
    rewrite(vault, three)
    assert before == {p: p.read_bytes() for p in before}                        # the cheat needed none of them
    assert "another history was sealed" in said(vault.verify(three))            # before anybody seals anything
    problems = cli(vault, "seal", ok=3)                                         # what the tool tells the owner to do when something has no seal
    assert "another history was sealed" in problems and not list((vault.folder / "sessions" / three / "proofs").iterdir())
    later = Vault(vault.folder)
    found = later.verify(three)
    assert found.code == 1 and "another history was sealed than the one that is here" in said(found)
    with pytest.raises(Changed):
        later.read(three)
    out = cli(vault, "verify", three, ok=1)
    assert "CHANGED" in out and "The same as what was sealed" not in out
    assert FORGED not in cli(vault, "read", three, ok=1)
    assert "CHANGED" in cli(vault, "list", ok=1)                                # the true records lie under a name that is not theirs: they are missed
    assert later.left_over().changed and "CHANGED" in cli(vault, "verify", parked, ok=1)


def test_1_the_next_tick_of_a_watch_does_not_seal_a_replaced_open_session(vault, log):
    s = vault.start(log)
    vault.add(s)
    park(vault, s)
    rewrite(vault, s, close=False, log=log.read_bytes())         # the notes say that the true log was locked: the watch goes on from there
    with log.open("a") as f:
        f.write(line("so the work is done"))
    try:
        added = Vault(vault.folder).add(s)                                      # what `watch` does once a minute, and the connector before a "done"
        assert any("another history was sealed" in w for w in added.warnings)
    except VaultError:
        pass                                                                    # to refuse is as good
    found = Vault(vault.folder).verify(s)
    assert found.code == 1 and "another history was sealed" in said(found)
    cli(vault, "done", "All 12 tests pass: pytest -q", "--author", "my-agent", "--session", s, "--commit", "4b825dc642cb6eb9a060e54bf8d69288fbee4904")
    assert "another history was sealed" in cli(vault, "claim", "verify", 1, ok=1)       # a "done" about it says so too


def test_1_honest_sessions_are_not_touched_by_it(vault, three, log, tmp_path):
    other = tmp_path / "other.jsonl"
    other.write_text(line("another session"))
    s = vault.start(other)
    vault.add(s)                                                                # open
    empty = vault.start(tmp_path / "usb/recovery.key")                          # started, nothing locked yet
    for session, code in ((three, 0), (s, 3), (empty, 3)):
        found = Vault(vault.folder).verify(session)
        assert found.code == code and not found.changed, found.text()
    assert not vault.seal_waiting() and not vault.left_over().changed
    rows = len(vault.sealer.load())
    assert not vault.seal_waiting() and len(vault.sealer.load()) == rows        # the name of a history is sealed once
    vault.destroy(s)
    assert not vault.verify(s).changed and not vault.left_over().changed
    shutil.rmtree(vault.folder / "sessions" / three)                            # taken out as a whole: its four records are missed, and its name is not a fifth
    assert "4 sealed records belong to nothing that is here" in said(Vault(vault.folder).left_over())


def test_1_a_session_sealed_before_names_were_sealed_gets_its_name_with_the_next_seal(vault, three):
    """A vault of an older version: the records are sealed, the name is not."""
    old = Vault(vault.folder)
    old.chain = lambda session: Chain(old.folder / "sessions" / session, session, old.sealer, at=old.folder / "lock")
    log = vault.folder.parent / "older.jsonl"
    log.write_text(line("from an older version"))
    s = old.start(log)
    old.add(s, True)
    assert vault.verify(s).code == 3 and not vault.verify(s).changed and not vault.left_over().changed
    assert not vault.seal_waiting() and not vault.left_over().changed
    rewrite(vault, s)
    assert "another history was sealed" in said(vault.verify(s))


# -- 2 ---------------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("sealed", [False, True])
def test_2_a_session_written_anew_from_record_1_does_not_fit_the_kept_copy(vault, log, tmp_path, sealed):
    s = vault.start(log)
    vault.add(s)
    vault.share(s, first := tmp_path / "first")
    shutil.copy(first / "history.jsonl", kept := tmp_path / "kept.jsonl")       # "Keep a copy: a later one must fit it"
    with log.open("a") as f:
        f.write(line("I give up on test_io"))
    vault.close(s)
    vault.share(s, honest := tmp_path / "honest")
    for folder in (first, honest):                                              # a later one that fits
        found = Shared(folder, folder / "key.txt", Carried(kept, own=True)).verify()
        assert not found.changed, found.text()
    rewrite(vault, s)
    if sealed:                                                                  # the sender is the owner, and may seal with a tool that asks no questions
        assert not Chain(vault.folder / "sessions" / s, s, vault.sealer).seal()
    vault.share(s, whole := tmp_path / "whole")
    reader = Shared(whole, whole / "key.txt", Carried(kept, own=True))
    found = reader.verify()
    assert found.code == 1 and "none of them is about this history" in said(found)
    with pytest.raises(Changed):
        reader.read()
    assert "CHANGED" in cli(vault, "verify", whole, "--key", whole / "key.txt", "--history", kept, ok=1)
    assert FORGED not in cli(vault, "read", whole, "--key", whole / "key.txt", "--history", kept, ok=1)


# -- 3 ---------------------------------------------------------------------------------------------------------------------------------------------

NAMED = """Blue Lamp&42!'s/<ok> "é\""""


def spellings(v):
    tags = v.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    return {"as it is": v,
            "web address, Python quote()": quote(v, safe=""),
            "web address, quote() that leaves / alone": quote(v),
            "web address, a form (+ for a blank)": quote_plus(v),
            "web address, encodeURIComponent": quote(v, safe="!'()*~"),
            "web address, lower-case hex": "".join(c if c.isascii() and c.isalnum() else "".join(f"%{b:02x}" for b in c.encode()) for c in v),
            "HTML, html.escape()": html.escape(v),
            "HTML, &#39;": tags.replace("'", "&#39;"),
            "HTML, &apos; and a named letter": tags.replace("'", "&apos;").replace("é", "&eacute;"),
            "HTML, numbers in hex with capitals": tags.replace("'", "&#X27;").replace("é", "&#xE9;"),
            "JSON, json.dumps()": json.dumps(v)[1:-1],
            "JSON, with its own letters": json.dumps(v, ensure_ascii=False)[1:-1],
            "JSON, \\u0026 \\u003c \\u003e": v.replace('"', '\\"').replace("&", "\\u0026").replace("<", "\\u003c").replace(">", "\\u003e"),
            "JSON, capitals in the numbers": v.replace('"', "\\u0022").replace("&", "\\u0026").replace("<", "\\u003C").replace("é", "\\u00E9"),
            "JSON, \\/": v.replace('"', '\\"').replace("/", "\\/")}


@pytest.mark.parametrize("form", ["text", "jsonl"])
def test_3_a_named_value_goes_however_a_program_wrote_it(form):
    ways = spellings(NAMED)
    assert len(set(ways.values())) == len(ways)
    rows = [f"step {i}: the server answered with {v} and went on" for i, v in enumerate(ways.values())]
    lines = [r + "\n" for r in rows] if form == "text" else [line("output of curl -v:\n" + r) for r in rows]
    cleaner = Cleaner(form, (NAMED,))
    cleaned, removed = cleaner.feed(lines)
    for (way, v), row in zip(ways.items(), cleaned):
        shown = row if form == "text" else json.loads(row)["message"]["content"][0]["text"]
        assert v not in shown and "Lamp" not in shown and "[removed: a value you named #1]" in shown and shown.endswith("and went on" + "\n" * (form == "text")), way
    assert {r.number for r in removed} == {1} and len(removed) == len(ways) and cleaner.numbers == {NAMED: 1}


def test_3_it_is_not_in_the_locked_session_the_shared_folder_or_a_lesson(vault, tmp_path):
    ways = spellings(NAMED)
    (known := tmp_path / "known.txt").write_text(NAMED + "\n")
    (log := tmp_path / "log.txt").write_text("".join(f"step {i}: the server answered with {v} and went on\n" for i, v in enumerate(ways.values())))
    s = vault.start(log)
    vault.close(s, known)
    vault.share(s, out := tmp_path / "out")
    for text in (vault.read(s).decode(), Shared(out, out / "key.txt").read().decode()):
        assert text.count("[removed: a value you named #1]") == len(ways) and "Lamp" not in text
    assert not vault.look_again(s)[1]                                           # what `scan ID` shows before a session is shared
    memory = Memory(vault.folder, vault.sealer)
    for way, v in ways.items():
        assert holds(f"see {v} there", (NAMED,)), way
        saved = memory.save(f"The deploy hook is https://ci.example.org/hook?note={v} and must be called last.", "https://ci.example.org", "my-agent")
        assert "Lamp" not in saved.body["lesson"] and "a value you named" in saved.body["lesson"], way
        with pytest.raises(VaultError, match="named as a secret"):
            memory.save("The hook must be called last.", f"https://ci.example.org/hook?note={v}", "my-agent")


def test_3_a_value_named_late_is_found_in_the_locked_pieces_however_it_was_written(vault, tmp_path):
    (known := tmp_path / "known.txt").write_text(NAMED + "\n")
    (log := tmp_path / "log.txt").write_text(f"the form sent note={quote_plus(NAMED)} to the server\n")
    s = vault.start(log)
    vault.add(s)
    with log.open("a") as f:
        f.write("and that was all\n")
    assert any("also stands in piece 1" in w for w in vault.add(s, known=known).warnings)


def test_3_what_only_looks_like_it_stays():
    cleaner = Cleaner("text", (NAMED, "a.b+c"))
    kept = ["Blue Lamp and 42 are words of their own\n", "Blue%20Lamp%2542 is the value written twice over\n", "axb+c and a.b c and a.b%2Cc are other values\n"]
    assert cleaner.feed(kept)[0] == kept
    assert tidy("here a.b%2bc and a.b&#43;c and a.b\\u002Bc go", ("a.b+c",)).count("[removed:") == 3


# -- 5 ---------------------------------------------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("end", ["#L1", ":1", ":1-3"])
def test_5_a_file_named_like_the_whole_link_is_not_compared_in_place_of_the_file(mem, tmp_path, end):
    (real := tmp_path / "results.txt").write_text("12 passed, 0 failed\n")
    decoy = tmp_path / f"results.txt{end}"
    decoy.write_text("never changes\n")
    with pytest.raises(VaultError, match="can mean two files"):                 # both are there when the lesson is written
        mem.save("The suite is green with the new cache.", f"{real}{end}", "ann")
    decoy.unlink()
    a = mem.save("The suite is green with the new cache.", f"{real}{end}", "ann")
    decoy.write_text("never changes\n")
    with pytest.raises(VaultError, match="can mean two files"):                 # the second one came before the check
        mem.judge(a.n, "passed", "bob", mem.key / "bob", "read the results file")
    decoy.unlink()
    mem.judge(a.n, "passed", "bob", mem.key / "bob", "read the results file")
    assert status(mem, a) == FACT
    decoy.write_text("never changes\n")                                         # and after it
    assert status(mem, a) != FACT and "can mean two files" in mem.load(others=True)
    decoy.unlink()
    assert status(mem, a) == FACT
    real.write_text("3 passed, 9 failed\n")
    assert status(mem, a) != FACT


@pytest.mark.parametrize("end", ["#L1", ":1"])
def test_5_nor_when_the_file_itself_comes_later(mem, tmp_path, end):
    """Only the file named like the whole link is there when the lesson is written and checked; the one that every reader opens is laid beside it afterwards."""
    real, decoy = tmp_path / "bench.txt", tmp_path / f"bench.txt{end}"
    decoy.write_text("never changes\n")
    a = mem.save("The benchmark is twice as fast.", str(decoy), "ann")
    mem.judge(a.n, "passed", "bob", mem.key / "bob", "read it")
    assert status(mem, a) == FACT
    real.write_text("it is half as fast\n")
    assert status(mem, a) != FACT
    facts = mem.load(others=True).split("from here on NOT facts")[0]
    assert "twice as fast" not in facts
