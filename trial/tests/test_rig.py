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
