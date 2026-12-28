"""The connector as a client sees it: started as a program, spoken to with the official MCP client."""
import asyncio
import os
import subprocess
import sys
from pathlib import Path

import pytest

from vault.memory import Memory, ssh_keygen
from vault.tests.conftest import line

mcp = pytest.importorskip("mcp", reason="pip install -r vault/requirements-connector.txt")
ROOT = Path(__file__).parents[2]
# The same guard as in conftest.py, put into the connector's own process: any network call ends it.
GUARD = """
import runpy, socket, sys
def guard(event, args):
    if event in ("socket.getaddrinfo", "socket.bind") or event == "socket.connect" and args[0].family != socket.AF_UNIX:
        sys.stderr.write("NETWORK USED: " + event); sys.stderr.flush(); import os; os._exit(99)
sys.addaudithook(guard)
sys.argv = ["vault", *sys.argv[1:]]
runpy.run_module("vault", run_name="__main__")
"""


def talk(vault, *calls, author="ann"):
    async def go():
        server = mcp.StdioServerParameters(command=sys.executable, args=["-c", GUARD, "--vault", str(vault.folder), "connector", "--author", author], cwd=str(ROOT), env=dict(os.environ))
        async with mcp.Client(server) as client:
            tools = (await client.list_tools()).tools
            out = []
            for name, args in calls:
                r = await client.call_tool(name, args)
                out.append((bool(r.is_error), r.content[0].text))
            return tools, out
    return asyncio.run(asyncio.wait_for(go(), 90))


def test_four_tools_and_nothing_that_spends_or_judges(vault):
    tools, _ = talk(vault)
    assert sorted(t.name for t in tools) == ["load_memory", "save_lesson", "seal_done", "verify_record"]
    words = " ".join(f"{t.name} {t.description} {t.input_schema}" for t in tools).lower()
    assert not any(w in words for w in ("wallet", "pay", "transfer", "price", "zcash", "walrus", "arweave"))
    lesson = next(t for t in tools if t.name == "save_lesson")
    assert "author" not in lesson.input_schema["properties"] and "verdict" not in lesson.input_schema["properties"]


def test_a_working_day(vault, log, tmp_path):
    s = vault.start(log)
    vault.add(s)
    with log.open("a") as f:
        f.write(line("tests pass"))
    _, out = talk(vault,
                  ("seal_done", {"claim": "All tests pass: pytest -q", "commit": "abcdef1"}),
                  ("seal_done", {"claim": "All tests pass but one: pytest -q", "commit": "abcdef2", "replaces": 1}),
                  ("save_lesson", {"lesson": "The tests need a clean cache.", "evidence": "claim 1"}),
                  ("load_memory", {}),
                  ("verify_record", {"kind": "done", "id": "1"}),
                  ("verify_record", {"kind": "session", "id": s}),
                  ("verify_record", {"kind": "memory", "id": "1"}))
    assert not any(bad for bad, _ in out), out
    sealed, second, saved, loaded, done, session, block = [t for _, t in out]
    assert "Sealed as claim 1" in sealed and s in sealed and "does not show that it is true" in sealed
    assert vault.read(s) == log.read_bytes()                                    # the claim was sealed with the log up to that moment
    assert "NOT CHECKED" in saved and "clean cache" not in loaded and "1 not checked" in loaded
    assert "replaced by claim 2" in done and "The same as what was sealed" in done and "All tests pass: pytest" in done
    assert "never closed" in session and "tests pass" not in session            # checked, not shown
    assert "not checked" in block

    folder = tmp_path / "keys"
    folder.mkdir()
    subprocess.run([ssh_keygen(), "-q", "-t", "ed25519", "-N", "", "-f", str(folder / "bob")], check=True)
    m = Memory(vault.folder, vault.sealer)
    m.trust("bob", folder / "bob.pub")
    m.judge("1", "passed", "bob", folder / "bob", "ran it")
    _, out = talk(vault, ("load_memory", {"about": "cache"}), ("load_memory", {"about": "zebra"}), author="ann")
    assert "clean cache" in out[0][1] and "clean cache" not in out[1][1]
    assert not out[0][0]


def test_a_changed_claim_or_session_is_named(vault, log):
    s = vault.start(log)
    talk(vault, ("seal_done", {"claim": "All tests pass: pytest -q", "session": s}))
    f = vault.folder / "done/records.jsonl"
    good = f.read_bytes()
    f.write_bytes(good.replace(b"All tests pass", b"All tests fail"))
    (vault.folder / "store" / s / "000001.age").write_bytes(b"x")
    _, out = talk(vault, ("verify_record", {"kind": "done", "id": "1"}), ("verify_record", {"kind": "session", "id": s}))
    assert "NOT the same" in out[0][1] and "piece 1 was changed" in out[1][1]


def test_mistakes_are_answered_in_words(vault):
    _, out = talk(vault, ("seal_done", {"claim": "x"}), ("seal_done", {"claim": "A fine claim here.", "commit": "main"}),
                  ("verify_record", {"kind": "done", "id": "7"}), ("verify_record", {"kind": "money"}), ("verify_record", {"kind": "session", "id": "../../etc"}),
                  ("save_lesson", {"lesson": "A lesson without one.", "evidence": ""}))
    assert all(bad for bad, _ in out), out
    words = " ".join(t for _, t in out)
    assert "8 to 2,000" in words and "its id" in words and "no claim 7" in words and "no session" in words and "link to its evidence" in words
