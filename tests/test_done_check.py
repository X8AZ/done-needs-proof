import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import done_check as dc  # noqa: E402

PY = f'"{sys.executable}"'


def test_pass_needs_exit_and_evidence():
    assert dc.grade({"expect": "ok"}, 0, "all ok") == ("PASS", "")
    assert dc.grade({"expect": "ok"}, 1, "all ok")[0] == "FAIL"        # right words, wrong exit
    assert dc.grade({"expect": "ok"}, 0, "nothing")[0] == "FAIL"       # right exit, no evidence


def test_reject_regex_beats_expected_text():
    v, d = dc.grade({"expect": "passed", "reject_regex": r"\d+ failed"}, 0, "3 passed, 1 failed")
    assert v == "FAIL" and "rejected" in d


def test_missing_command_is_unverified_not_pass():
    assert dc.grade({"expect": "x"}, 127, "x")[0] == "UNVERIFIED"


def test_invalid_file_is_refused():
    errs = dc.validate({"claims": [{"id": "a", "cmd": "echo"}, {"id": "a", "cmd": "", "expect": "x"}]})
    assert any("no evidence key" in e for e in errs)
    assert any("duplicate id" in e for e in errs)
    assert any("empty cmd" in e for e in errs)


def test_author_cannot_review_own_claim():
    errs = dc.validate({"claims": [{"id": "a", "cmd": "echo", "expect": "x", "author": "agent-1",
                                    "reviewer": "agent-1"}]})
    assert any("reviewer is the author" in e for e in errs)


def test_end_to_end_exit_codes(tmp_path):
    good = {"id": "g", "claim": "prints hello", "cmd": f"{PY} -c \"print('hello')\"", "expect": "hello"}
    bad = {"id": "b", "claim": "prints bye", "cmd": f"{PY} -c \"print('hello')\"", "expect": "bye"}
    f = tmp_path / "claims.json"
    f.write_text(json.dumps({"claims": [good]}), encoding="utf-8")
    assert dc.main(["--claims", str(f)]) == 0
    f.write_text(json.dumps({"claims": [good, bad]}), encoding="utf-8")
    assert dc.main(["--claims", str(f)]) == 1
    report = json.loads((tmp_path / "claims_report.json").read_text(encoding="utf-8"))
    assert report["counts"] == {"PASS": 1, "FAIL": 1, "UNVERIFIED": 0}


def test_skipped_slow_claims_are_not_a_pass(tmp_path):
    slow = {"id": "s", "cmd": f"{PY} -c \"print(1)\"", "expect": "1", "tier": "slow"}
    f = tmp_path / "claims.json"
    f.write_text(json.dumps({"claims": [slow]}), encoding="utf-8")
    assert dc.main(["--claims", str(f), "--fast"]) == 2
