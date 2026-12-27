"""One test for each defect that the hidden hand-ins, the install check or the real sessions brought to light. The examples here are new ones."""

import json

import pytest
import reading
from kit import Bench

# --- misread messages ---

def test_a_word_after_a_file_name_is_not_a_file():
    assert reading.files_claimed("One correction in docs/guide.md; no wording changed.") == ["docs/guide.md"]


def test_a_description_is_not_a_claim_of_work():
    assert reading.done_claim("Answer: archived and closed tickets are hidden. Closed tickets are listed elsewhere.")[0] is None
    assert reading.done_claim("Fix: closed the leak.")[0] == "action"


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
