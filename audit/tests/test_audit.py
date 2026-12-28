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


def _accuracy(cells, name="haiku", rule="c"):
    return {"classifiers": {name: {"model": "m1", "prompt_sha": "p1", "rules": {rule: {"cells": {"weight": cells}}}}}}


def _label(said, kw=0, chars=500, rule="c", sha="p1", src="model"):
    return {"chars": chars, "final": {rule: said}, "kw": {rule: kw}, "final_from": {rule: src}, "model_name": "m1", "prompt_sha": sha}


CELLS = {"11": {"share_true": 0.9, "n_eff": 40}, "10": {"share_true": 0.6, "n_eff": 30},
         "01": {"share_true": 0.25, "n_eff": 40}, "00": {"share_true": 0.01, "n_eff": 150}}


def test_correction_removes_wrong_yes_and_adds_missed():
    co = report.Correction(_accuracy(CELLS))
    texts = [_label(1, 1)] * 50 + [_label(1, 0)] * 50 + [_label(0, 1)] * 100 + [_label(0, 0)] * 780 + [_label(0, 0, chars=10)] * 20
    r = co.texts([co.cell(L, "c") for L in texts])
    assert r["n"] == 1000
    # 50 x .9 + 50 x .6 + 100 x .25 + 780 x .01 = 107.8; the 20 texts too short to hold a rule add nothing
    assert r["pct_lo_model"] == r["pct_hi_model"] == 10.78
    assert r["lo"] < 10.78 < r["hi"]
    assert r["hi"] - r["lo"] > 2 * 1.92                    # wider than the 1.92 points either side from counting 1,000 texts alone


def test_correction_recovers_a_known_rate_from_a_weighted_sample():
    """Made-up population with a known answer: a weak classifier, and a sample that over-draws keyword hits."""
    import random
    rng = random.Random(3)
    pop = []
    for _ in range(40000):
        t = rng.random() < 0.08
        kw = int(rng.random() < (0.6 if t else 0.05))
        pop.append((int(t), int(rng.random() < (0.65 if t else 0.03)), kw))
    truth = 100 * sum(p[0] for p in pop) / len(pop)
    said = 100 * sum(p[1] for p in pop) / len(pop)
    drawn = [(p, 1 / q) for p in pop for q in [0.2 if p[2] else 0.03] if rng.random() < q]
    cells = {}
    for s in (0, 1):
        for k in (0, 1):
            sel = [(p[0], w) for p, w in drawn if p[1:] == (s, k)]
            s1, s2 = sum(w for _, w in sel), sum(w * w for _, w in sel)
            cells[f"{s}{k}"] = {"share_true": sum(t * w for t, w in sel) / s1, "n_eff": s1 * s1 / s2}
    co = report.Correction(_accuracy(cells))
    r = co.texts([co.cell(_label(s, k), "c") for _, s, k in pop])
    assert abs(r["pct_lo_model"] - truth) < abs(said - truth) / 2 + 0.3
    assert r["lo"] < truth < r["hi"]


def test_correction_of_repositories_gives_both_ends():
    co = report.Correction(_accuracy(CELLS))
    no, yes = co.cell(_label(0, 0), "c"), co.cell(_label(1, 1), "c")
    one = co.repositories([[no]] * 100)
    assert one["pct_lo_model"] == one["pct_hi_model"] == 1.0          # one text each: nothing to assume
    many = co.repositories([[no] * 20 + [yes]] * 50 + [[no] * 20] * 50 + [[None]] * 100)
    assert many["pct_lo_model"] == round(100 * (50 * .9 + 50 * .01) / 200, 2)
    assert many["pct_hi_model"] == round(100 * (50 * (1 - .1 * .99 ** 20) + 50 * (1 - .99 ** 20)) / 200, 2)
    assert many["lo"] < many["pct_lo_model"] < many["pct_hi_model"] < many["hi"]


def test_correction_refuses_an_unmeasured_prompt():
    import pytest
    co = report.Correction(_accuracy(CELLS))
    with pytest.raises(SystemExit):
        co.cell(_label(1, 1, sha="another"), "c")


def test_settled_labels_are_the_agreement_the_rulings_and_the_recheck():
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "validation"))
    import settle
    readers = settle.load("readers.jsonl")
    s = settle.apply_recheck(settle.settle(readers, settle.load("rulings.jsonl")), readers, settle.load("recheck.jsonl"))
    assert {r["id"]: r["labels"] for r in settle.load("settled.jsonl")} == s and len(s) == 320


def test_registry_names_and_groups():
    import publish
    assert publish.families(["cran-archived:cran-to-git", "julia-general-jll", "pypi-top15000+numfocus-sponsored"]) == "cran-archived,julia-jll,numfocus-scipy,pypi-science"
    assert publish.families(["awesome:a/b"]) == ""
    assert publish.group_of(["general", "research"]) == "research" and publish.group_of(["general"]) == "general"
    root = lambda p, kind="core": publish.is_root({"path": p, "kind": kind})
    assert root("AGENTS.md") and root(".github/copilot-instructions.md") and root("docs/x.md", "pointer_target")
    assert not root("src/AGENTS.md") and not root(".cursor/rules/a.mdc", "rules")


def test_committed_data_is_complete_small_and_holds_no_text():
    import publish
    size = {n: os.path.getsize(os.path.join(publish.DATA, n)) for n in os.listdir(publish.DATA)}
    assert max(size.values()) < 5e6 and sum(size.values()) < 15e6
    repos, texts = publish.load()                              # fails if a file names a repository or a text that is not there
    assert len(repos) == 92795 + 44982 and len({t["text_sha"] for t in texts}) == len(texts)
    for r in repos:
        assert r["status"] in ("files", "no_files", "not_found", "empty", "error") and bool(r["files"]) == (r["status"] == "files")
        assert len(r["commit"]) == 40 or r["status"] not in ("files", "no_files")
        assert all(len(f["blob"]) == 40 for f in r["files"])
    assert set(next(publish.read("texts.tsv.xz"))) == {"text_sha", "chars", "pointer", "keywords", "final", "by", "dropped"}


def test_recount_uses_the_same_correction_as_the_report():
    """The extra question (at least one of B to F) must not move the random draws of the seven rules."""
    import json, recount
    with open(os.path.join(recount.HERE, "validation", "second_read", "accuracy.json"), encoding="utf-8") as fh:
        plain = report.Correction(json.load(fh), "weight_to_full_lists")
    D = recount.Data.__new__(recount.Data)
    D._corr = {}
    C = D.correction()
    assert all(C.draws[k] == v and C.shares[k] == plain.shares[k] for k, v in plain.draws.items()) and C.noise == plain.noise
    assert {k[1] for k in C.draws if k not in plain.draws} == {"any"}


def test_a_repository_named_in_both_groups_counts_as_research():
    import publish
    rows = [{"repo": "a/old-name", "groups": ["general"], "head": "1"}, {"repo": "b/new-name", "groups": ["research"], "head": "1"},
            {"repo": "d/x", "groups": ["general"], "head": "2"}, {"repo": "c/x", "groups": ["general"], "head": "2"}, {"repo": "e/gone", "groups": ["general"]}]
    assert publish.first_names(rows) == {"1": "b/new-name", "2": "c/x"}
    repos, _ = publish.load()
    group = {r["repo"]: r["group"] for r in repos}
    assert not [r["repo"] for r in repos if r["group"] == "research" and group.get(r["same_commit_as"]) == "general"]


def test_every_file_of_the_shared_template_is_a_counted_file():
    import publish
    repos, _ = publish.load()
    counted = {(r["repo"], f["path"], f["blob"]) for r in repos if not r["same_commit_as"] for f in r["files"] if f["kind"] in publish.COUNTED}
    with open(os.path.join(publish.DATA, "shared_template.tsv"), encoding="utf-8") as fh:
        rows = [tuple(l.rstrip("\n").split("\t")) for l in fh][1:]
    assert len(rows) == len({r[0] for r in rows}) == 146 and set(rows) <= counted
