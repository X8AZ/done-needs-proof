"""Tests for the deterministic parts of the audit tools. Run: python -m pytest -q audit/tests"""
import os, sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import classify, fetch, report  # noqa: E402


def test_parse_repo_forms():
    assert fetch.parse_repo("numpy/numpy") == ("github.com", "numpy/numpy")
    assert fetch.parse_repo("https://github.com/numpy/numpy.git") == ("github.com", "numpy/numpy")
    assert fetch.parse_repo("https://github.com/numpy/numpy/tree/main/doc") == ("github.com", "numpy/numpy")
    assert fetch.parse_repo("git@github.com:numpy/numpy.git") == ("github.com", "numpy/numpy")
    assert fetch.parse_repo("https://gitlab.com/a/b/c/-/tree/main") == ("gitlab.com", "a/b/c")
    assert fetch.parse_repo("https://bitbucket.org/a/b")[0] == "bitbucket.org"
    assert fetch.parse_repo("numpy")[1] is None
    assert fetch.parse_repo("a/b; rm -rf")[1] is None


def test_path_patterns():
    kind = lambda p: (fetch.classify_path(p) or (None,))[0]
    assert kind("AGENTS.md") == "core" and kind("src/pkg/AGENTS.md") == "core" and kind("agents.md") == "core"
    assert kind("docs/agents.md") is None and kind("docs/source/elastic/agent.md") is None      # documentation pages
    assert kind("CLAUDE.md") == "core" and kind(".claude/CLAUDE.md") == "core" and kind(".github/copilot-instructions.md") == "core"
    assert kind(".cursor/rules/python.mdc") == "rules" and kind(".github/instructions/a.instructions.md") == "rules"
    assert kind(".claude/skills/x/SKILL.md") == "skills" and kind(".claude/commands/review.md") == "skills"
    assert kind("node_modules/x/AGENTS.md") is None and kind("vendor/lib/CLAUDE.md") is None
    assert kind("README.md") is None


def test_text_hash_is_the_same_in_both_tools_and_ignores_line_endings():
    a, b = b"# Title\r\n\r\nRun `pytest`.  \r\n", b"\n# Title\n\nRun `pytest`.\n\n"
    assert fetch.text_sha(a) == fetch.text_sha(b) == classify.text_sha(a) == classify.text_sha(b)
    assert fetch.text_sha(a) != fetch.text_sha(b"# Title\n\nRun `pytest` now.\n")
    assert fetch.git_blob_sha(b"hello\n") == "ce013625030ba8dba906f756967f9e9ca394464a"       # git hash-object


def test_list_reader_merges_groups(tmp_path):
    p1, p2 = tmp_path / "one.jsonl", tmp_path / "two.tsv"
    p1.write_text('{"repo": "A/b", "group": "research", "source": "x;y"}\n{"repo": "https://github.com/c/d", "group": "general"}\nnot json\n')
    p2.write_text("a/B\tai-native\n\nbad\n")
    todo, bad = fetch.read_lists([str(p1), str(p2)])
    assert list(todo) == ["github.com/a/b", "github.com/c/d"]
    assert todo["github.com/a/b"]["groups"] == ["research", "ai-native"] and todo["github.com/a/b"]["sources"] == ["x", "y", "two"]
    assert len(bad) == 2


def test_quote_check():
    text = "## Before a PR\n\n- Run `make test` and **paste** the\n  output in the PR.\n"
    sq = classify.squash(text)
    assert classify.quote_ok("Run `make test` and paste the output in the PR.", sq)
    assert classify.quote_ok("Run make test ... output in the PR.", sq)
    assert not classify.quote_ok("Always run the full test suite before a PR.", sq)
    assert not classify.quote_ok("", sq) and not classify.quote_ok("PR", sq)


def test_keyword_stage_on_plain_cases():
    kw = lambda t: classify.keyword_labels(t)[0]
    how_to = kw("## Testing\n\nTests: `pnpm run test`\n")
    assert how_to["a"] == 1 and how_to["a_cmd"] == 1 and how_to["b"] == 0
    gate = kw("Before committing, run `make test` and make sure it passes.\n")
    assert gate["a_cmd"] == 1 and gate["b"] == 1
    assert kw("## Before submitting a PR\n\n- code is formatted\n- all tests pass\n")["b"] == 1
    assert kw("We use pytest and Vitest.\n")["a_cmd"] == 0
    assert kw("Never delete, skip or weaken a failing test to make it pass.\n")["d"] == 1
    assert kw("Never skip tests for new code.\n")["d"] == 0
    assert kw("Compare results against analytic solutions or published values.\n")["f"] == 1
    assert kw("This library implements the Kolmogorov-Smirnov test.\n") == {r: 0 for r in classify.RULES}


def test_prompt_contains_the_published_definitions():
    p = classify.system_prompt()
    assert "## F. Asks for checks against known or independent values" in p and "definitions:start" not in p
    assert p.startswith(classify.SYSTEM_HEAD) and p.endswith(classify.SYSTEM_TAIL)


def test_wilson_interval():
    lo, hi = report.wilson(0, 100)
    assert lo == 0.0 and 0.03 < hi < 0.04
    lo, hi = report.wilson(50, 100)
    assert 0.40 < lo < 0.41 and 0.59 < hi < 0.60
    assert report.wilson(0, 0) == (None, None)
