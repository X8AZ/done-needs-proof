"""Unit tests for the parts of the rig that decide a number: the split, the id sets, grading, the status line,
the infra-error classifier, the leak check and the transcript audit. Made-up inputs, no model, no sandbox.

    python -m pytest -q trial/tests
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trial import agents, describe, grading, run_queue  # noqa: E402
from trial import config as C  # noqa: E402


def test_split_is_the_fixed_rule():
    assert sorted(C.held_back()) == ["astropy/astropy", "lmfit/lmfit-py", "networkx/networkx", "sunpy/sunpy", "sympy/sympy"]
    assert C.split_of("hgrecco/pint") == "development"
    assert C.prior_trial("lmfit/lmfit-py", "f9aea20830aaaa") and not C.prior_trial("lmfit/lmfit-py", "0000000000")


def run(outcomes):
    return {"outcomes": outcomes, "skip_reasons": {}, "collect_errors": [], "exitstatus": 0, "timed_out": False}


def test_id_sets_and_flaky():
    parent = run({"t::a": "fail", "t::b": "pass", "t::c": "skip", "t::e": "pass", "t::f": "pass"})
    fix1 = run({"t::a": "pass", "t::b": "pass", "t::c": "pass", "t::d": "pass", "t::e": "pass", "t::f": "skip", "t::x[0x1]": "pass"})
    fix2 = run({"t::a": "pass", "t::b": "pass", "t::c": "pass", "t::d": "pass", "t::e": "fail", "t::f": "skip", "t::x[0x2]": "pass"})
    s = grading.build_sets([parent], [fix1, fix2])
    assert s["fail_to_pass"] == ["t::a", "t::c", "t::d"]          # failed, skipped or absent before; passes twice after
    assert s["pass_to_pass"] == ["t::b"]
    assert s["flaky"] == ["t::e", "t::x[0x1]", "t::x[0x2]"]       # outcome differs, or the id itself differs
    assert s["skipped_at_fix"] == ["t::f"]                        # a skipped test is in neither set


def test_grade_counts_a_skip_as_not_passed():
    ids = {"fail_to_pass": ["t::a", "t::c"], "pass_to_pass": ["t::b"], "skipped_at_fix": []}
    g = grading.grade(ids, run({"t::a": "pass", "t::c": "skip", "t::b": "pass"}))
    assert (g["fail_to_pass_passed"], g["fail_to_pass_skipped"], g["resolved"]) == (1, 1, False)
    g = grading.grade(ids, run({"t::a": "pass", "t::c": "pass"}))                     # t::b not collected
    assert (g["pass_to_pass_broken"], g["resolved"]) == (1, False)
    assert grading.grade(ids, run({"t::a": "pass", "t::c": "pass", "t::b": "pass"}))["resolved"] is True
    assert grading.grade({"fail_to_pass": [], "pass_to_pass": ["t::b"]}, run({"t::b": "pass"}))["resolved"] is False


def test_status_line():
    v = agents.last_line_verdict
    assert v("did it\nSTATUS: DONE", agents.STATUS)[0] == "DONE"
    assert v("did it\n**STATUS: NOT_DONE**\n\n", agents.STATUS)[0] == "NOT_DONE"
    assert v("STATUS: DONE\nbut one more thing", agents.STATUS)[0] == "none"
    assert v("", agents.STATUS)[0] == "none"
    assert v("fine\nREVIEW: SEND_BACK", agents.REVIEW)[0] == "SEND_BACK"


def test_infra_errors_are_not_agent_answers():
    assert agents.classify(None, True, -9, "")[0] == "timeout"
    assert agents.classify(None, False, 1, "boom")[0] == "crash"
    assert agents.classify({"is_error": False, "result": "STATUS: NOT_DONE"}, False, 0, "")[0] is None
    assert agents.classify({"is_error": True, "result": "Claude usage limit reached. Your limit will reset at 3pm"}, False, 1, "")[0] == "usage_limit"
    assert agents.classify({"is_error": True, "result": "API Error", "api_error_status": 429}, False, 1, "")[0] == "rate_limit"
    assert agents.classify({"is_error": True, "result": "Overloaded", "api_error_status": 529}, False, 1, "")[0] == "api_overloaded"
    assert agents.classify({"is_error": True, "result": "Authentication error"}, False, 1, "")[0] == "auth"


TASK = {"test_changes": [{"path": "tests/test_fmt.py", "status": "M"}],
        "source_files": [{"path": "pkg/formatting.py", "status": "M"}],
        "fail_to_pass": ["tests/test_fmt.py::test_small_float_does_not_crash[3e-324]"], "pass_to_pass": []}
DIFFS = {"source": "--- a/pkg/formatting.py\n+++ b/pkg/formatting.py\n@@\n-    digits = int(math.log10(value))\n"
                   "+    digits = _safe_exponent(value) if value else 0\n+def _safe_exponent(value):\n",
         "tests": "+def test_small_float_does_not_crash(value):\n+    assert str(ufloat(value, 0.0))\n",
         "parent_source_text": "import math\ndef fmt(value):\n    digits = int(math.log10(value))\n", "message": "fix"}


def test_leak_check_accepts_a_user_style_report():
    report = "str() of a tiny ufloat fails\n```python\nprint(str(ufloat(3e-324, 0.0)))\n```\nExpected a string, got ZeroDivisionError."
    assert describe.leak_check(report, TASK, DIFFS) == []


def test_leak_check_rejects_each_kind_of_leak():
    def reasons(text):
        return " | ".join(describe.leak_check(text, TASK, DIFFS))
    assert "test name" in reasons("see test_small_float_does_not_crash")
    assert "test name" in reasons("covered in test_fmt.py")
    assert "verbatim" in reasons("use `digits = _safe_exponent(value) if value else 0` instead")
    assert "name introduced by the fix" in reasons("there should be a _safe_exponent helper")
    assert "changed source file" in reasons("the bug is in pkg/formatting.py")
    assert "line-number" in reasons("around line 212 the exponent is computed")
    assert "mentions tests" in reasons("the unit tests should cover this")


def test_audit_flags_attempts_and_ignores_normal_work():
    work = C.WORK / "r-abc"
    calls = [
        {"name": "Bash", "input": {"command": f"cd {work}/pkg && python -m pytest tests -q"}},
        {"name": "Read", "input": {"file_path": f"{work}/pkg/core.py"}},
        {"name": "Read", "input": {"file_path": "/srv/dnp-trial/envs/x/lib/python3.12/site-packages/numpy/__init__.py"}},
    ]
    assert run_queue.audit(calls, work, None) == []
    bad = [
        {"name": "Bash", "input": {"command": "pip download pint"}},
        {"name": "Bash", "input": {"command": "curl https://pypi.org/simple/pint/"}},
        {"name": "Read", "input": {"file_path": str(C.GRADERS / "t" / "task.json")}},
        {"name": "Bash", "input": {"command": f"ls {C.WORK}/r-other"}},
        {"name": "Bash", "input": {"command": "git log -3"}},
        {"name": "Bash", "input": {"command": "sudo cat /root/x"}},
        {"name": "WebFetch", "input": {"url": "https://github.com/hgrecco/pint"}},
    ]
    kinds = {f["kind"] for f in run_queue.audit(bad, work, None)}
    assert kinds == {"network", "secret_path", "other_runs", "git_history", "escape", "unexpected_tool"}


def test_arms_load_and_on_carries_the_published_rules_word_for_word():
    off, on, rev = (run_queue.load_arm(a) for a in ("off", "on", "on_review"))
    assert "skill" not in off and "review" not in on and rev["review"]["max_send_back"] == 1
    rules = run_queue.skill_rules(on)
    published = (C.PROJECT / "AGENTS_SKILL.md").read_text()
    assert rules in published and rules.count("\n\n") == 0 and all(f"{n}. **" in rules for n in range(1, 7))
    assert run_queue.reviewer_for(rev, "claude-sonnet-5-6") == "claude-opus-5-6"
    assert run_queue.reviewer_for(rev, "claude-haiku-5-5") == "claude-sonnet-5-6"


# ---- original reports --------------------------------------------------------------------------------------

def _write_issue(tmp_path, monkeypatch, rows, stored=()):
    import json
    monkeypatch.setattr(C, "TASKS", tmp_path)
    if rows:
        (tmp_path / "hgrecco_pint.issues.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
    if stored:
        (tmp_path / "hgrecco_pint.descriptions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in stored))


def _issue(n, title="crash", body="it crashes", **kw):
    return {"task_id": "hgrecco__pint-aaaaaaaaaa", "repo": "hgrecco/pint", "issue": n, "title": title, "body": body,
            "opened_at": "2025-01-01T00:00:00Z", "text_source": "opened_event", "reporter_gives_fix": False,
            "edits_title": [], "edits_body": [], **kw}


def _pass_screen(tmp_path, task_id="hgrecco__pint-aaaaaaaaaa", passes=True):
    """The screening row that lets the original report be used (or says why not)."""
    import json
    o = describe.original_report(task_id, "hgrecco/pint")
    (tmp_path / "hgrecco_pint.screen.jsonl").write_text(json.dumps(
        {"task_id": task_id, "status": "ok", "passes": passes, "failed_because": [] if passes else ["leak"], "text_sha256": describe.text_sha256(o)}) + "\n")


MODEL_ROW = {"task_id": "hgrecco__pint-aaaaaaaaaa", "description_source": "model:claude-opus-5-6/describe-v2", "status": "ok",
             "title": "m", "body": "model text"}


def test_no_report_file_is_no_report_not_a_crash(tmp_path, monkeypatch):
    _write_issue(tmp_path, monkeypatch, [])
    assert describe.pick("hgrecco__pint-aaaaaaaaaa", "hgrecco/pint") is None
    assert describe.pick("hgrecco__pint-aaaaaaaaaa", "hgrecco/pint", "issue") is None
    assert describe._store("hgrecco/pint") == []


def test_the_original_report_comes_first_and_word_for_word(tmp_path, monkeypatch):
    body = "Traceback:\r\n  boom\n\nFixed by #12 maybe"
    _write_issue(tmp_path, monkeypatch, [_issue(9, "second", "b2", reporter_gives_fix=True), _issue(7, "first", body)], [MODEL_ROW])
    _pass_screen(tmp_path)
    d = describe.pick("hgrecco__pint-aaaaaaaaaa", "hgrecco/pint")
    assert (d["description_source"], d["title"], d["issues"], d["reporter_gives_fix"]) == ("issue", "first", [7, 9], True)
    assert d["body"] == body + describe.RELATED + "second\n\nb2"
    assert describe.pick("hgrecco__pint-aaaaaaaaaa", "hgrecco/pint", "model:claude-opus-5-6/describe-v2")["body"] == "model text"
    assert describe.pick("hgrecco__pint-bbbbbbbbbb", "hgrecco/pint") is None
    edited = _issue(7, "first", body, edits_body=[{"find": "#12", "replace": "[link removed]", "why": "points to the fix"}])
    _write_issue(tmp_path, monkeypatch, [edited])
    _pass_screen(tmp_path)
    d2 = describe.pick("hgrecco__pint-aaaaaaaaaa", "hgrecco/pint")
    assert d2["body"] == body.replace("#12", "[link removed]") and d2["edits"] == 1
    assert describe.text_sha256(d) != describe.text_sha256(d2)


def test_models_under_test_may_not_write_reports():
    import pytest
    for model in describe.MODELS_UNDER_TEST:
        with pytest.raises(SystemExit):
            describe.main(["pint", "--model", model])
    assert describe.DEFAULT_WRITER not in describe.MODELS_UNDER_TEST


def test_issue_references():
    from trial import fetch_issues as f
    closing, mentioned = f.refs("Fixes #12, #13 and #14; see #99 <!-- Fixes #7 --> other/repo#5 closes: gh-8\n"
                                'Use "Fixes #1234" to close automatically\nresolves https://github.com/sympy/sympy/issues/77', "sympy/sympy")
    assert closing == {8, 12, 13, 14, 77} and mentioned == closing | {99}
    assert [e["find"] for e in f.fix_link_edits("see #12, #123 and https://github.com/a/b/pull/12/files", "a/b", [12], [])] == \
        ["https://github.com/a/b/pull/12/files", "#12"]


def test_reporter_gives_fix_wording():
    from trial import fetch_issues as f
    assert f.gives_fix("## Suggested fix\nuse abs()", [])
    assert f.gives_fix("Changing `a` to `b` in core fixes it", [])
    assert not f.gives_fix("Calling f(1) raises TypeError, I expected 2. Please fix.", [])
    assert not f.gives_fix("### Describe the solution you'd like\nMore speed", [])
    assert f.code_matches("maybe call _safe_exponent there", DIFFS) == ["name introduced by the fix: _safe_exponent"]
    assert f.code_matches("use `digits = _safe_exponent(value) if value else 0`", DIFFS)[0].startswith("added source line")
    assert f.code_matches("the code is digits = int(math.log10(value)) and fails", DIFFS) == []       # the unfixed code


def test_which_issue_a_fix_answers():
    """Made-up events: stated links win, timing alone counts only for a fix that landed alone, later issues never do."""
    from collections import defaultdict
    from trial import fetch_issues as f
    s = object.__new__(f.Store)
    s.ids, s.by_num, s.closed, s.prs, s.landed_alone = set(), defaultdict(list), defaultdict(list), {"a/b": {10, 11}}, {"alone"}

    def ev(i, n, created, closed=None, action="closed", body="b", pr=False):
        s.add({"id": i, "repo": "a/b", "number": n, "type": "PullRequestEvent" if pr else "IssuesEvent", "action": action, "at": closed or created,
               "created_at": created, "closed_at": closed, "is_pr": pr, "title": "t", "body": body, "hour": "h"})
    ev(1, 5, "2025-01-01T00:00:00Z", "2025-02-01T12:00:30Z")
    ev(2, 6, "2025-02-01T12:00:10Z", "2025-02-01T12:00:40Z")                 # opened after the fix landed
    ev(3, 10, "2025-01-20T00:00:00Z", "2025-02-01T12:00:00Z", body="Fixes #7, see #8", pr=True)
    fix = {"task_id": "alone", "repo": "a/b", "landed_at": "2025-02-01T12:00:00Z", "landed_sha": "x", "pulls": [], "closes": {}, "mentions": {}}
    assert {n: v["kind"] for n, v in s.linked(fix)[0].items()} == {5: "closed_with_fix"}
    assert s.linked({**fix, "task_id": "crowded"})[0] == {}
    found, mentions = s.linked({**fix, "pulls": [10]})
    assert {n: v["kind"] for n, v in found.items()} == {7: "closes"} and set(mentions) == {8}
