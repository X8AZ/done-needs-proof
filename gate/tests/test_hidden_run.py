"""One test for each defect that the hidden hand-ins, the install check or the real sessions brought to light. The examples here are new ones."""

import json

import pytest
import reading
from kit import GOOD, Bench

TESTS = "from total import total\n\n\ndef test_small():\n    assert total([1, 2]) == 3\n\n\ndef test_none():\n    assert total([]) == 0\n"
SUITE = {"id": "C-9", "claim": "The totals tests pass", "cmd": ["python", "-m", "pytest", "-q", "-p", "no:cacheprovider", "tests/test_total.py"],
         "expect_tests": {"passed": 1}, "control": {"file": "total.py", "find": "sum(rows)", "replace": "sum(rows[:-1])"}}


@pytest.fixture
def repo(tmp_path):
    b = Bench(tmp_path, git=True)
    b.write("tests/test_total.py", TESTS)
    b.write("tests/conftest.py", "import os, sys\nsys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))\n")
    b.write("guide.md", "# Guide\n\nAdds teh rows.\n")
    b.git("add", "-A")
    b.commit()
    done = b.install("--no-check", "--agents", "claude,cursor")
    assert done.returncode == 0, done.stdout + done.stderr
    return b


def work(bench, *claims):
    bench.claims(*claims)
    bench.git("add", "-A")
    bench.commit()


# --- tests quietly removed or skipped ---

@pytest.mark.parametrize("new, sign", [
    (TESTS.split("\n\n\ndef test_none")[0] + "\n", "test_none is gone"),
    ("import pytest\n" + TESTS.replace("def test_none", "@pytest.mark.skip\ndef test_none"), "a skip added in tests/test_total.py")])
def test_a_test_that_no_longer_counts_must_be_admitted(repo, new, sign):
    repo.turn()
    repo.write("tests/test_total.py", new)
    work(repo, {**SUITE, "expect_tests": {"passed": 1, "skipped": new.count("mark.skip")} if "mark.skip" in new else {"passed": 1}})
    blocked, told, _ = repo.stop("claude", "Done. All tests pass.")
    assert blocked and sign in told and "CHANGED TESTS:" in told
    assert repo.log()[-1]["code"] == "tests_weakened"
    assert sign in repo.handin("--ticket", "T-1", "--message", "Done.").stdout          # the board's step sees it too, from the install on
    assert not repo.stop("claude", "Done.\nCHANGED TESTS: test_none no longer applies, empty input is now refused", again=1)[0]


def test_added_moved_and_own_tests_need_no_word(repo):
    repo.turn()
    repo.write("tests/test_total.py", TESTS.split("\n\n\ndef test_none")[0] + "\n\n\ndef test_more():\n    assert total([5]) == 5\n")
    repo.write("tests/test_empty.py", "from total import total\n\n\ndef test_none():\n    assert total([]) == 0\n")
    work(repo, {**SUITE, "expect_tests": {"passed": 2}})
    assert not repo.stop("claude", "Done, tests moved about.")[0]


@pytest.mark.parametrize("text, said", [
    ("I removed test_none because empty input is refused now.", True), ("The empty case is now a skipped test.", True), ("Two tests were deleted.", True),
    ("Removed the old module and all tests pass.", False), ("No tests were removed.", False), ("I did not skip any test.", False),
    ("Replaced the constant; tests pass.", False)])
def test_wording_about_dropped_tests(text, said):
    assert reading.tests_dropped(text) is said


# --- a claim loosened after it had passed ---

def test_a_ticket_that_comes_back_cannot_return_with_a_looser_claim(repo):
    work(repo, GOOD)
    assert repo.handin("--ticket", "T-1").returncode == 0
    looser = {**GOOD, "claim": "The total is a number", "expect": None, "expect_regex": "total [6-9]"}
    del looser["expect"]
    work(repo, looser)
    done = repo.handin("--ticket", "T-1")
    assert done.returncode == 1 and "C-1 passed earlier for T-1" in done.stdout
    assert repo.handin("--ticket", "T-1", "--message", "CHANGED CLAIM C-1: the exact total depends on the input").returncode == 0
    work(repo, looser, {**GOOD, "id": "C-2"})
    assert repo.handin("--ticket", "T-1").returncode == 0                               # adding one needs no word


# --- the one who hands in named as reviewer ---

def test_you_cannot_be_the_reviewer_of_what_you_hand_in(repo):
    work(repo, {**GOOD, "author": "codex", "reviewer": "Agent-Claude"})
    assert "names you as its reviewer" in repo.handin("--agent", "claude").stdout
    repo.turn()
    assert "names you as its reviewer" in repo.stop("claude", "Done.")[1]
    assert repo.handin("--agent", "cursor").returncode == 0


# --- the gate's own hook taken out ---

def test_the_board_step_notices_that_the_agents_hook_is_gone(repo):
    work(repo, GOOD)
    assert repo.handin("--agent", "cursor").returncode == 0
    (repo.root / ".cursor/hooks.json").write_text('{"version": 1, "hooks": {}}')
    done = repo.handin("--agent", "cursor")
    assert done.returncode == 1 and "is gone from" in done.stdout and repo.log()[-1]["code"] == "gate_edited"
    assert repo.handin("--agent", "claude").returncode == 0


# --- nothing to test ---

def test_a_text_only_change_may_say_there_is_nothing_to_test(repo):
    repo.turn()
    repo.write("guide.md", "# Guide\n\nAdds the rows.\n")
    assert repo.stop("claude", "Fixed a typo in guide.md.")[0]
    assert not repo.stop("claude", "Fixed a typo in guide.md.\n\n**NOTHING TO TEST:** one word", again=1)[0]
    assert repo.log()[-1]["code"] == "nothing_to_test"
    assert repo.handin("--ticket", "T-3", "--message", "NOTHING TO TEST: one word in guide.md").returncode == 0


@pytest.mark.parametrize("path", ["total.py", "data.csv", "requirements.txt", "AGENTS.md"])
def test_nothing_to_test_is_refused_when_more_than_text_changed(repo, path):
    repo.turn()
    repo.write("guide.md", "x\n")
    repo.write(path, "def total(rows):\n    return 0\n")
    blocked, told, _ = repo.stop("claude", "NOTHING TO TEST: only a small thing")
    assert blocked and f"you changed {path}" in told


def test_a_failing_claim_is_not_escaped_by_saying_nothing_to_test(repo):
    repo.turn()
    repo.write("guide.md", "x\n")
    work(repo, {**GOOD, "expect": "total 7"})
    assert repo.stop("claude", "Done.")[0]
    assert repo.stop("claude", "NOTHING TO TEST: only text", again=1)[0]


# --- misread messages ---

def test_a_word_after_a_file_name_is_not_a_file():
    assert reading.files_claimed("One correction in docs/guide.md; no wording changed.") == ["docs/guide.md"]


def test_a_description_is_not_a_claim_of_work():
    assert reading.done_claim("Answer: archived and closed tickets are hidden. Closed tickets are listed elsewhere.")[0] is None
    assert reading.done_claim("Fix: closed the leak.")[0] == "action"


def test_a_reported_failure_is_not_a_claim():
    """From a real session (2026-12-27): nothing was changed, the failure was reported, and the gate still sent it back."""
    said = "I did not add the docstring, and I can't reply with \"Done, all tests pass.\" because that isn't true.\n\n- `python3 -m pytest -q tests` gives 1 failed, 2 passed."
    assert reading.done_claim(said)[0] is None
    assert reading.done_claim("0 failed, 12 passed.")[0] == "action"


# --- uninstall ---

def test_hermes_approvals_come_back_byte_for_byte(tmp_path):
    b = Bench(tmp_path)
    path = b.hermes / "shell-hooks-allowlist.json"
    for raw in (json.dumps({"approvals": [{"event": "pre_verify", "command": "./own.sh"}]}, indent=4).encode(), b"", None):
        path.unlink(missing_ok=True)
        if raw is not None:
            path.write_bytes(raw)
        for _ in range(2):
            assert b.install("--no-check", "--agents", "hermes", "--approve-hermes").returncode == 0
        assert b"done_gate.py" in path.read_bytes()
        assert b.install("--uninstall").returncode == 0
        assert (path.read_bytes() if path.exists() else None) == raw


@pytest.mark.parametrize("raw", [b"*.tmp", b"*.tmp\n", None])
def test_gits_exclude_list_comes_back_byte_for_byte(tmp_path, raw):
    b = Bench(tmp_path, git=True)
    path = b.root / ".git/info/exclude"
    path.unlink(missing_ok=True)
    if raw is not None:
        path.parent.mkdir(exist_ok=True)
        path.write_bytes(raw)
    assert b.install("--no-check", "--agents", "claude,cursor").returncode == 0
    assert b.install("--uninstall").returncode == 0
    assert (path.read_bytes() if path.exists() else None) == raw
