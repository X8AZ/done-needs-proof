"""Unit tests for model-written bug reports, version 2: the word check, the verdict rules and which row is given to an
agent. Made-up inputs; the model calls and the sandbox are replaced by stand-ins.

    python -m pytest -q trial/tests/test_describe.py
"""
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from trial import config as C, describe  # noqa: E402

TID = "hgrecco__pint-aaaaaaaaaa"
TASK = {"task_id": TID, "repo": "hgrecco/pint", "test_changes": [{"path": "tests/test_grid.py", "status": "M"}],
        "source_files": [{"path": "pint/grid.py", "status": "M"}], "fail_to_pass": ["tests/test_grid.py::test_grid"], "pass_to_pass": []}
DIFFS = {"source": "--- a/pint/grid.py\n+++ b/pint/grid.py\n@@\n-    return _old(n)\n"
                   "+    samples = sorted(backend_reads)  # plain backend\n+    return regrid(samples, axis_order=n)\n",
         "tests": "+    assert make_grid(3).shape == (3,)\n", "parent_source_text": "def make_grid(n):\n    return _old(n)\n",
         "message": "fix", "package": "pint", "is_public": lambda name: name == "regrid"}


def reasons(text):
    return " | ".join(describe.leak_check(text, TASK, DIFFS))


def test_ordinary_words_and_public_names_pass():
    assert reasons("I took a few samples with the plain backend and regrid() was fine") == ""
    assert reasons("```python\nsamples = [1, 2]\nmake_grid(samples)\n```") == ""


def test_a_dotted_public_name_is_not_copied_code_but_a_sentence_is():
    assert describe.dotted_name(tuple("lib . mdamath . evec_sign ` .".split())) and describe.dotted_name(tuple("` a . b . c . d".split()))
    assert not describe.dotted_name(tuple("f does not support dates as values .".split()))
    assert not describe.dotted_name(tuple("x = a . b ( c )".split()))


def test_new_names_private_names_and_paths_fail():
    assert "samples" in reasons("it should sort the `samples`")
    assert "samples" in reasons("```python\nmake_grid(3, samples=2)\n```")
    assert "backend_reads" in reasons("backend_reads is unsorted") and "axis_order" in reasons("pass axis_order")
    assert "private name in report: _old" in reasons("the _old helper")
    assert "source file path" in reasons("see pint/facets/plain.py")
    assert reasons("the __array__ protocol and _repr_html_") == ""


def verdict(**kw):
    return {"leak": "none", "leak_quotes": [], "leak_why": "", "missing": [], "plausible": "yes", "plausible_why": "",
            "example_shows_problem": "yes", "example_why": "", "cannot_be_fair": "", **kw}


def test_only_a_complete_verdict_counts():
    assert describe.parse_verdict("```json\n" + json.dumps(verdict()) + "\n```") == verdict()
    for bad in ("fine", "{", json.dumps(verdict(leak="maybe")), json.dumps(verdict(missing="none")), json.dumps(verdict(plausible=True))):
        assert describe.parse_verdict(bad) is None
    assert describe.problems(verdict()) == []
    assert len(describe.problems(verdict(leak="hint", missing=[{"behaviour": "x"}, "y"], plausible="no"))) == 4


class Script:
    """describe_one with scripted verdicts and example results; every draft is the same clean text."""
    X = {"ran": True, "why": "", "output_differs": True, "unfixed": {"exit": 1, "timed_out": False, "seconds": 1, "stdout": "a", "stderr": ""},
         "fixed": {"exit": 0, "timed_out": False, "seconds": 1, "stdout": "b", "stderr": ""}}

    def __init__(self, monkeypatch, tmp_path, verdicts, answers=(), examples=()):
        self.prompts, verdicts, answers, examples = [], iter(verdicts), iter(answers), iter(examples)
        monkeypatch.setattr(C, "DESCRIBE", tmp_path)
        monkeypatch.setattr(describe, "load_task", lambda tid: TASK)
        monkeypatch.setattr(describe, "diffs", lambda task: DIFFS)

        class Bench:
            def __init__(self, task): pass
            def close(self): pass
            def run(self, body): return next(examples, Script.X)

        def ask(prompt, model, out_dir, label):
            out_dir.mkdir(parents=True, exist_ok=True)
            self.prompts.append(prompt)
            text = json.dumps(next(verdicts)) if "judge" in label else next(answers, "TITLE: grid is wrong\nBODY:\n" + "It gives a wrong shape. " * 5)
            return {"final_message": text, "infra_error": None, "infra_detail": "", "cost_usd": 0.01, "seconds": 1.0}
        monkeypatch.setattr(describe, "Bench", Bench)
        monkeypatch.setattr(describe, "ask", ask)

    def run(self, attempts=3):
        return describe.describe_one(TID, "claude-opus-5-6", "claude-opus-5-6", attempts)


def test_a_failed_draft_goes_back_with_the_judges_reasons(monkeypatch, tmp_path):
    s = Script(monkeypatch, tmp_path, [verdict(leak="gives_it_away", leak_why="names the cause"), verdict()])
    row = s.run()
    assert (row["status"], row["attempts"], row["left_out_because"], row["example_shows_problem"]) == ("ok", 2, "", True)
    assert "names the cause" in s.prompts[2] and "names the cause" not in s.prompts[0]
    assert row["verdict"] == verdict() and row["judge_model"] == "claude-opus-5-6" and row["cost_usd"] == 0.04


def test_a_report_that_still_leaks_at_the_last_draft_is_left_out_and_counted(monkeypatch, tmp_path):
    hint = verdict(leak="hint")
    rows = []
    for last, status, why in ((hint, "not_describable", "hint"), (verdict(leak="gives_it_away"), "not_describable", "gives_it_away"),
                              (verdict(missing=["z"]), "judge_rejected", ""), (verdict(plausible="no"), "judge_rejected", "")):
        row = Script(monkeypatch, tmp_path, [hint, hint, last]).run()
        assert (row["status"], row["left_out_because"], row["title"], row["body"], len(row["rejected_drafts"])) == (status, why, "", "", 3)
        assert row["detail"]
        rows.append({**row, "task_id": f"{status}{why}{len(rows)}"})
    assert describe.summary(rows)["not_describable_because"] == {"gives_it_away": 1, "hint": 1}


def test_an_example_that_shows_nothing_goes_back_once(monkeypatch, tmp_path):
    same = {**Script.X, "output_differs": False}
    row = Script(monkeypatch, tmp_path, [verdict()] * 3, examples=[same, same]).run()
    assert (row["status"], row["attempts"], row["example_shows_problem"]) == ("ok", 2, False)
    row = Script(monkeypatch, tmp_path, [verdict()] * 3, examples=[same]).run(attempts=1)          # still gets its one more try
    assert (row["status"], row["attempts"], row["example_shows_problem"]) == ("ok", 2, True)
    row = Script(monkeypatch, tmp_path, [verdict(example_shows_problem="not_run")], examples=[{"ran": False, "why": "not here"}]).run()
    assert (row["status"], row["attempts"], row["example_shows_problem"]) == ("ok", 1, None)


def test_a_bug_that_cannot_be_described_is_left_out_with_the_reason(monkeypatch, tmp_path):
    row = Script(monkeypatch, tmp_path, [], answers=["NOT_DESCRIBABLE: only an internal object changes"]).run()
    assert (row["status"], row["detail"], row["left_out_because"]) == ("not_describable", "only an internal object changes", "writer")


def test_the_judge_can_end_it_when_no_wording_could_be_fair(monkeypatch, tmp_path):
    v = verdict(plausible="no", cannot_be_fair="the tests need a helper called evec")
    row = Script(monkeypatch, tmp_path, [v]).run()
    assert (row["status"], row["attempts"], row["detail"]) == ("not_describable", 1, "judge: the tests need a helper called evec")
    assert row["left_out_because"] == "no_fair_wording"
    row = Script(monkeypatch, tmp_path, [verdict(cannot_be_fair="a remark on a report that passes")]).run()
    assert row["status"] == "ok"


def test_version_1_is_never_given_to_an_agent(tmp_path, monkeypatch):
    monkeypatch.setattr(C, "TASKS", tmp_path)
    old, new = ({"task_id": TID, "description_source": f"model:claude-opus-5-6/describe-{v}", "status": "ok", "title": v, "body": v} for v in ("v1", "v2"))
    path = tmp_path / "hgrecco_pint.descriptions.jsonl"
    path.write_text(json.dumps(old) + "\n")
    assert describe.pick(TID, "hgrecco/pint") is None
    assert describe.pick(TID, "hgrecco/pint", old["description_source"]) is None
    path.write_text(json.dumps(new) + "\n" + json.dumps(old) + "\n" + json.dumps({**new, "status": "judge_rejected", "body": ""}) + "\n")
    assert describe.pick(TID, "hgrecco/pint")["body"] == "v2"


def test_models_under_test_may_not_judge():
    for model in describe.MODELS_UNDER_TEST:
        for args in (["pint", "--judge", model], ["judge", "a", "b", "--judge", model]):
            with pytest.raises(SystemExit):
                describe.main(args)


def test_summary_counts_the_last_row_of_each_bug(monkeypatch, tmp_path):
    good = Script(monkeypatch, tmp_path, [verdict(leak="hint", missing=["x"]), verdict()]).run()
    s = describe.summary([{**good, "status": "judge_rejected"}, good, {**good, "task_id": "b"}, {"task_id": "v1", "status": "ok"}])
    assert (s["bugs"], s["status"], s["accepted_of_answers_at_attempt"]) == (2, {"ok": 2}, {1: "0 of 2", 2: "2 of 2"})
    assert s["faults_in_rejected_drafts"] == {"leak": 2, "missing": 2} and s["cost_per_bug"] == 0.04
