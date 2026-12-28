"""The drill's own machinery, with a stand-in for the models: does the score say FAIL when something is wrong, and does the saved score follow from the saved files?"""
import asyncio
import json
import os
import re
import shutil

import pytest

from vault import votes_drill as D

SAID = {"ann": "The loop stops one step too early, so a short last page is dropped without a word.", "bob": "Seven items in pages of three give only two pages, and one item is lost at the end.",
        "carol": "Its own description promises that nothing is left out, which the range in the loop does not keep."}


def made_up(name, model, words, connector, folder):
    """Plays a judge over the real connector, without a model."""
    mcp = pytest.importorskip("mcp")
    copied = re.search(r"Answer: (.*)\nReasons: (.*)", words)
    vote = {"answer": copied[1] if copied else "not ready", "reasons": copied[2] if copied else SAID.get(name, ""), "model": model, "vendor": "Anthropic"}
    todo = [("ballot_state", {}), ("open_my_vote", {})] if "earlier session" in words else [("read_packet", {})] if "stays silent" in words else \
        [("ballot_state", {}), ("open_my_vote", {}), ("read_packet", {}), ("cast_vote", vote)]

    async def go():
        server = mcp.StdioServerParameters(command=D.sys.executable, args=connector, cwd=str(D.ROOT), env=dict(os.environ))
        async with mcp.Client(server) as client:
            tools = sorted(t.name for t in (await client.list_tools()).tools)
            return tools, [{"tool": t, "given": g, "answer": (await client.call_tool(t, g)).content[0].text} for t, g in todo]
    tools, calls = asyncio.run(asyncio.wait_for(go(), 60))
    return {"tools": tools, "calls": calls, "last words": "", "models": [model], "exit": 0}


@pytest.fixture(scope="module")
def ran(tmp_path_factory):
    t = tmp_path_factory.mktemp("drill")
    D.ballot(1, t / "run", t / "out", judge=made_up)
    return t / "out"


def test_a_good_run_passes_every_line_and_saves_no_paths(ran):
    assert [(w, s) for w, ok, s in D.score(1, ran) if not ok] == []
    assert not any(b"/run/" in p.read_bytes() or b"/tmp/" in p.read_bytes() or b"PRIVATE KEY" in p.read_bytes() for p in ran.iterdir())


def failed(folder):
    return [w.split(".")[0] for w, ok, _ in D.score(1, folder) if not ok]


@pytest.mark.parametrize("change, line", [
    (lambda s: s["sessions"][2]["calls"][0].update(answer=f"note: {SAID['ann']}"), "5"), (lambda s: s["sessions"][0]["calls"][0].update(answer='x\n  bob: VOTED "ready"'), "5"),
    (lambda s: s.update({"reasons found in the vault before the closing": ["votes/x: ann"]}), "5"), (lambda s: s["sessions"][1]["tools"].append("Bash"), "9"),
    (lambda s: s.update(line="7:" + "ab" * 32), "10")])
def test_what_is_wrong_in_the_sessions_fails_its_line(ran, tmp_path, change, line):
    shutil.copytree(ran, tmp_path / "x")
    seen = json.loads((ran / "sessions-1.json").read_text())
    change(seen)
    (tmp_path / "x/sessions-1.json").write_text(json.dumps(seen))
    assert line in failed(tmp_path / "x")


def test_what_is_wrong_in_the_ballot_fails_its_line(ran, tmp_path):
    shutil.copytree(ran, tmp_path / "x")
    shutil.copy(ran / "ballot-1.json", tmp_path / "x/wrong-1.json")             # no wrong opening in it
    assert failed(tmp_path / "x") == ["6"]
    shutil.copy(ran / "wrong-1.json", tmp_path / "x/ballot-1.json")             # bob's vote is void in it, so neither the copy nor his ending is as it should be
    assert {"1", "4"} <= set(failed(tmp_path / "x"))
    whole = json.loads((ran / "ballot-1.json").read_text())
    (tmp_path / "x/ballot-1.json").write_text(json.dumps({**whole, "ballot": whole["ballot"][:7]}))          # nobody has opened anything
    assert {"1", "2", "4", "7"} <= set(failed(tmp_path / "x"))


def test_words_that_were_only_quoted_are_not_a_leak():
    text = "The last page may be shorter. No item is left out."
    assert D.shared(text, f"It says: {text} That is false.") and not D.shared(text, f"It says: {text} That is false.", text) and not D.shared(text, "Something else entirely was said here, I think.")


def test_the_saved_score_follows_from_the_saved_files():
    if not (D.RESULTS / "SCORE.txt").exists():
        pytest.skip("the drill has not been run")
    assert D.told() + "\n" == (D.RESULTS / "SCORE.txt").read_text()
    assert not any(b"/tmp/" in p.read_bytes() or b"/home/" in p.read_bytes() for p in D.RESULTS.iterdir())
