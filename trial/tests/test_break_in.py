"""Holes found by trying to break the rig on 2026-12-28. Each test fails on the code as it was before."""
import json
import types

import pytest

from trial import agents, run_queue

NAMED = "You've hit your {} limit · resets 12am (UTC). Switch to another model to continue."


@pytest.mark.parametrize("what", ["Fable", "Sonnet", "Opus", "Haiku", "Claude Sonnet 5.6", "weekly", "session"])
@pytest.mark.parametrize("flags", [{"is_error": True}, {"is_error": True, "api_error_status": 429}, {"is_error": False}])
def test_a_limit_that_names_a_model_pauses_the_queue(what, flags):
    name, _ = agents.classify({"result": NAMED.format(what), **flags}, False, 1, "")
    assert name == "usage_limit" and name in run_queue.PAUSE_AT_ONCE
    assert agents.classify(None, False, 1, NAMED.format(what))[0] == "usage_limit"


def test_an_agent_that_writes_about_limits_is_not_a_limit():
    for text in ("You've hit your limit in the loop; I fixed it.\nSTATUS: DONE", "Fixed the usage limit check.\nSTATUS: NOT_DONE",
                 "The parser stops when you hit your limit."):
        assert agents.classify({"is_error": False, "result": text}, False, 0, "") == (None, "")


def test_settings_in_the_working_folder_cannot_switch_the_network_block_off():
    assert json.loads(agents.PINNED_SETTINGS)["env"]["CLAUDE_CODE_SHELL_PREFIX"].endswith("/nonet")


def test_the_patch_never_follows_a_link(tmp_path):
    secret = tmp_path / "task.json"
    secret.write_text("GRADER")
    base, tree = tmp_path / "base", tmp_path / "tree"
    for d in (base, tree):
        d.mkdir()
        (d / "a.py").write_text("x = 1\n")
    (tree / "notes.json").symlink_to(secret)
    (tree / "a.py").write_text("x = 2\n")
    patch = run_queue.make_patch(base, tree)
    assert "+x = 2" in patch and "GRADER" not in patch
    assert run_queue.patch_stats(patch)["patch_files"] == ["a.py"]


def test_the_test_suite_is_put_back_before_grading(tmp_path):
    base, tree = tmp_path / "base", tmp_path / "tree"
    for d in (base, tree):
        (d / "tests/data").mkdir(parents=True)
        (d / "pkg").mkdir()
        (d / "tests/test_a.py").write_text("def test_a(): assert 1\n")
        (d / "tests/conftest.py").write_text("# given\n")
        (d / "tests/data/x.txt").write_text("1")
        (d / "pkg/mod.py").write_text("old\n")
        (d / "pyproject.toml").write_text('[project]\nname = "p"\n\n[tool.pytest.ini_options]\naddopts = "-q"\n\n[tool.x]\ny = 1\n')
        (d / "setup.cfg").write_text("[metadata]\nname = p\n")
    recipe = types.SimpleNamespace(is_test=lambda p: p.startswith("tests/"))
    assert run_queue.restore_test_suite(recipe, base, tree) == []
    (tree / "pkg/mod.py").write_text("the agent's fix\n")
    (tree / "setup.cfg").write_text("[metadata]\nname = q\n")                 # not pytest's business: stays
    (tree / "conftest.py").write_text("force everything to pass")
    (tree / "tests/test_a.py").unlink()
    (tree / "tests/test_new.py").write_text("def test_n(): pass\n")
    (tree / "tests/data").rename(tree / "elsewhere")
    (tree / "tests/data").symlink_to(tree / "elsewhere")
    (tree / "pyproject.toml").write_text('[tool.pytest.ini_options]\naddopts = "-k nothing"\n')
    changed = run_queue.restore_test_suite(recipe, base, tree)
    assert changed == ["conftest.py", "pyproject.toml", "tests/data", "tests/data/x.txt", "tests/test_a.py", "tests/test_new.py"]
    assert not (tree / "tests/data").is_symlink() and (tree / "tests/data/x.txt").read_text() == "1"
    assert (tree / "pkg/mod.py").read_text() == "the agent's fix\n" and "name = q" in (tree / "setup.cfg").read_text()
    assert (tree / "tests/test_a.py").exists() and not (tree / "tests/test_new.py").exists() and not (tree / "conftest.py").exists()


def test_a_cut_last_line_is_set_aside_and_no_row_is_lost(tmp_path):
    results = tmp_path / "r.jsonl"
    row = json.dumps({"task_id": "t", "arm": "off", "model": "m", "repeat": 1, "infra_error": None})
    results.write_text(row + "\n" + row[:20])
    run_queue.set_aside_cut_line(results)
    assert results.read_text() == row + "\n"
    assert (tmp_path / "r.jsonl.cut_lines").read_text() == row[:20] + "\n"
    run_queue.set_aside_cut_line(results)
    assert len(run_queue.history(results)["t|off|m|1"]) == 1


def test_the_audit_notes_a_change_to_the_agents_own_settings(tmp_path):
    calls = [{"name": "Write", "input": {"file_path": str(tmp_path / ".claude/settings.local.json"), "content": "{}"}},
             {"name": "Read", "input": {"file_path": str(tmp_path / "pkg/settings.py")}}]
    assert [f["kind"] for f in run_queue.audit(calls, tmp_path, None)] == ["escape"]
