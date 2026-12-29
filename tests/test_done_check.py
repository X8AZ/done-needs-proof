"""Tests for done_check.py. The first seven tests are the v0.1 tests, kept by name and migrated to the 0.2 rules
(see MIGRATION.md); the rest pin the behaviour behind each promise in THREAT_MODEL.md."""

import ast
import json
import os
import shutil
import stat
import subprocess
import sys
import time
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import done_check as dc  # noqa: E402

PY = sys.executable
CHECKER = Path(dc.__file__).resolve()
WORK = {"work.py": "def total():\n    return 3\n", "check.py": "from work import total\nprint('total', total())\n"}
CONTROL = {"file": "work.py", "find": "return 3", "replace": "return 4"}


def claim(**over):
    c = {"id": "g", "claim": "total() returns 3", "cmd": "python check.py", "expect": "total 3", "control": dict(CONTROL)}
    c.update(over)
    return {k: v for k, v in c.items() if v is not None}


def tree(tmp_path, claims, files=WORK, name="claims.json"):
    for rel, text in files.items():
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text(text, encoding="utf-8")
    tmp_path.mkdir(parents=True, exist_ok=True)
    f = tmp_path / name
    f.write_text(json.dumps({"claims": claims}), encoding="utf-8")
    return f


def run(tmp_path, claims, *args, files=WORK):
    """Run main() in this process. Returns (exit code, {id: result})."""
    f = tree(tmp_path, claims, files)
    rc = dc.main(["--claims", str(f), *args])
    report = tmp_path / "claims_report.json"
    results = {r["id"]: r for r in json.loads(report.read_text(encoding="utf-8"))["results"]} if report.exists() else {}
    return rc, results


def problems(**over):
    return dc.validate({"claims": [claim(**over)]})


# ---- the seven v0.1 tests, migrated -------------------------------------------------------------------------------

def test_pass_needs_exit_and_evidence():
    assert dc.grade({"expect": "ok"}, 0, "all\nok\n") == ("PASS", "")
    assert dc.grade({"expect": "ok"}, 1, "ok")[0] == "FAIL"            # right words, wrong exit
    assert dc.grade({"expect": "ok"}, 0, "nothing")[0] == "FAIL"       # right exit, no evidence


def test_reject_regex_beats_expected_text():
    v, d = dc.grade({"expect": "3 passed, 1 failed", "reject_regex": r"\d+ failed"}, 0, "3 passed, 1 failed")
    assert v == "FAIL" and "rejected" in d


def test_missing_command_is_unverified_not_pass(tmp_path):
    rc, r = run(tmp_path, [claim(cmd="no_such_program_anywhere --version")])
    assert rc == 2 and r["g"]["verdict"] == "UNVERIFIED" and "program not found" in r["g"]["detail"]


def test_invalid_file_is_refused():
    errs = dc.validate({"claims": [{"id": "a", "claim": "x", "cmd": "echo"},
                                   {"id": "a", "claim": "x", "cmd": "", "expect": "x"}]})
    assert any("no evidence key" in e for e in errs)
    assert any("duplicate id" in e for e in errs)
    assert any("empty cmd" in e for e in errs)


def test_author_cannot_review_own_claim():
    assert any("reviewer is the author" in e for e in problems(author="agent-1", reviewer="agent-1"))


def test_end_to_end_exit_codes(tmp_path):
    assert run(tmp_path, [claim()])[0] == 0
    rc, r = run(tmp_path, [claim(), claim(id="b", claim="total() returns 5", expect="total 5")])
    assert rc == 1 and (r["g"]["verdict"], r["b"]["verdict"]) == ("PASS", "FAIL")
    report = json.loads((tmp_path / "claims_report.json").read_text(encoding="utf-8"))
    assert report["counts"] == {"PASS": 1, "FAIL": 1, "UNVERIFIED": 0} and report["total"] == 2


def test_skipped_slow_claims_are_not_a_pass(tmp_path, capsys):
    rc, r = run(tmp_path, [claim(tier="slow")], "--fast")
    assert rc == 2 and r == {} and "SKIPPED 1" in capsys.readouterr().out
    assert run(tmp_path, [claim(tier="slow")])[0] == 0


# ---- P2: exit codes ---------------------------------------------------------------------------------------------------

def test_exit_code_is_1_for_any_fail_and_2_for_anything_unverified(tmp_path):
    unverified = claim(id="u", cmd="no_such_program_anywhere")
    failing = claim(id="f", expect="total 5")
    assert run(tmp_path, [claim(), unverified])[0] == 2
    assert run(tmp_path, [claim(), unverified, failing])[0] == 1
    assert run(tmp_path, [failing])[0] == 1


def test_empty_or_malformed_claims_files_are_refused_without_a_traceback(tmp_path, capsys):
    for raw in ['{"claims": []}', "{}", "[]", '{"claims": null}', "", "not json", '{"claims": ["text"]}',
                '{"claims": [null, 3]}', '{"claims": [{"id": 7, "claim": [], "cmd": {}, "expect": 5}]}',
                '{"claims": [], "extra": 1}']:
        f = tmp_path / "claims.json"
        f.write_text(raw, encoding="utf-8")
        assert dc.main(["--claims", str(f)]) == 1, raw
        assert "INVALID" in capsys.readouterr().out
    assert dc.main(["--claims", str(tmp_path / "missing.json")]) == 1


def test_invalid_file_is_refused_not_graded(tmp_path, capsys):
    """One bad claim: nothing at all is run, not even the valid claims."""
    marker = tmp_path / "ran.txt"
    writes = claim(id="w", cmd=[PY, "-c", f"open({str(marker)!r}, 'w'); print('total 3')"])
    rc, r = run(tmp_path, [writes, claim(id="dup"), claim(id="dup")])
    assert rc == 1 and r == {} and not marker.exists()
    assert "dup: duplicate id" in capsys.readouterr().out
    assert run(tmp_path, [writes])[0] in (0, 1) and marker.exists()          # the same claim does run when the file is valid


# ---- P3: one program, its real exit status ----------------------------------------------------------------------

@pytest.mark.parametrize("cmd", ["pytest -q tests || true", "pytest -q | tail -n 3", "tool --run; echo ok", "a ; b",
                                 "pytest > /dev/null", "tool . >/dev/null 2>&1", "a && b", "sort < in.txt", "tool &"])
def test_shell_syntax_is_refused(cmd):
    assert any("shell syntax" in e for e in problems(cmd=cmd))


@pytest.mark.parametrize("cmd", [["sh", "-c", "pytest || true"], "bash -c 'pytest | tail'", "bash -e -c 'x'",
                                 ["/bin/bash", "-lc", "x"], "env sh -c x", ["cmd.exe", "/c", "x"],
                                 ["powershell", "-Command", "x"]])
def test_inline_shell_is_refused(cmd):
    assert any("inline shell" in e for e in problems(cmd=cmd))


def test_ordinary_commands_are_not_mistaken_for_shell():
    for cmd in ["python -m pytest -q tests", 'python -c "import a; print(a.x())"', "bash tools/check.sh",
                ["grep", "-c", "|", "file.txt"], 'pip install "pkg>=1.0"', "python check.py --min <=3"]:
        assert problems(cmd=cmd) == [], cmd
    assert any("cmd" in e for e in problems(cmd="echo 'unbalanced"))
    for cmd in [None, "", "  ", [], [""], ["a", 3], 5]:
        assert problems(cmd=cmd), repr(cmd)


def test_real_exit_127_is_an_exit_code_not_a_missing_program(tmp_path):
    assert dc.grade({"expect": "x"}, 127, "x")[0] == "FAIL"
    assert dc.grade({"expect": "x", "expect_exit": 127}, 127, "x") == ("PASS", "")
    rc, r = run(tmp_path, [claim(cmd=[PY, "-c", "import sys; print('total 3'); sys.exit(127)"])])
    assert rc == 1 and r["g"]["verdict"] == "FAIL" and "exit 127" in r["g"]["detail"]


def test_python_means_the_python_running_the_checker(tmp_path, monkeypatch):
    monkeypatch.setenv("PATH", str(tmp_path / "empty"))
    for cmd in ("python check.py", "python3 check.py"):
        assert run(tmp_path, [claim(cmd=cmd)])[0] == 0


def test_a_file_that_cannot_be_executed_is_unverified(tmp_path):
    files = dict(WORK, **{"tool.sh": "echo total 3\n"})
    rc, r = run(tmp_path, [claim(cmd="./tool.sh")], files=files)
    assert rc == 2 and r["g"]["verdict"] == "UNVERIFIED" and "not runnable" in r["g"]["detail"]
    rc, r = run(tmp_path, [claim(cmd="./missing.sh")], files=files)
    assert rc == 2 and "program not found" in r["g"]["detail"]


def test_timeout_is_unverified_and_enforced(tmp_path):
    t0 = time.monotonic()
    rc, r = run(tmp_path, [claim(cmd=[PY, "-c", "import time; time.sleep(12); print('total 3')"], timeout=0.5)])
    assert rc == 2 and r["g"]["verdict"] == "UNVERIFIED" and "timeout after 0.5s" in r["g"]["detail"]
    assert time.monotonic() - t0 < 8


def test_timeout_may_be_a_number_or_a_number_written_as_text():
    assert dc.timeout_of({"timeout": "0.5"}) == 0.5 and dc.timeout_of({"timeout": 3}) == 3.0
    assert dc.timeout_of({}) == 180 and dc.timeout_of({"tier": "slow"}) == 900
    assert problems(timeout="20.5") == []
    for bad in ["soon", -1, 0, True, None.__class__, [5], float("inf")]:
        assert any("timeout" in e for e in problems(timeout=bad)), repr(bad)


# ---- P4: evidence is a whole line of standard output -------------------------------------------------------------

def test_a_fragment_of_a_line_is_not_evidence():
    v, d = dc.grade({"expect": "passed"}, 0, "validation not passed")
    assert v == "FAIL" and "whole line" in d
    assert dc.grade({"expect": "50"}, 0, "150")[0] == "FAIL"
    assert dc.grade({"expect": "83 50"}, 0, "  83 50  \n") == ("PASS", "")


def test_standard_error_is_not_evidence():
    v, d = dc.grade({"expect": "converged"}, 0, "status: diverged\n", "converged\n")
    assert v == "FAIL" and "standard error" in d
    assert dc.grade({"expect_regex": ".*converged"}, 0, "diverged", "hint: converged")[0] == "FAIL"
    assert dc.grade({"expect_all": ["a", "b"]}, 0, "a", "b")[0] == "FAIL"


def test_expect_all_needs_every_line():
    assert dc.grade({"expect_all": ["a", "b c"]}, 0, "b c\nx\na\n") == ("PASS", "")
    v, d = dc.grade({"expect_all": ["a", "b c"]}, 0, "a\nb\n")
    assert v == "FAIL" and "'b c'" in d and "'a'" not in d


def test_expect_regex_must_match_a_whole_line():
    assert dc.grade({"expect_regex": r"rmse 0\.00\d+"}, 0, "fit done\nrmse 0.0042\n") == ("PASS", "")
    assert dc.grade({"expect_regex": r"rmse 0\.00\d+"}, 0, "rmse 0.0042 (not converged)")[0] == "FAIL"
    assert dc.grade({"expect_regex": r"rmse 0\.00\d+"}, 0, "old rmse 0.0042")[0] == "FAIL"


def test_expect_empty_looks_at_standard_output_only():
    assert dc.grade({"expect_empty": True}, 0, "", "DeprecationWarning: harmless\n") == ("PASS", "")
    assert dc.grade({"expect_empty": True}, 0, "\n  \n") == ("PASS", "")
    assert dc.grade({"expect_empty": True}, 0, "line 3: unused import")[0] == "FAIL"


def test_reject_regex_also_sees_standard_error():
    assert dc.grade({"expect": "done", "reject_regex": "did not converge"}, 0, "done", "Warning: did not converge")[0] == "FAIL"
    assert dc.grade({"expect": "done", "reject_regex": "did not converge"}, 0, "done", "fine") == ("PASS", "")


def test_a_crash_is_never_evidence():
    trace = "Traceback (most recent call last):\n  File \"x.py\", line 2\n    assert rmse < 0.01\nAssertionError\n"
    v, d = dc.grade({"expect_regex": ".*rmse < 0.01.*", "expect_exit": 1}, 1, "    assert rmse < 0.01\n", trace)
    assert v == "FAIL" and "crashed" in d
    assert dc.grade({"expect": "ok", "expect_exit": 2}, 2, "ok", "usage: bad input") == ("PASS", "")     # a clean non-zero exit


# ---- P5: evidence cannot be empty or mistyped --------------------------------------------------------------------

@pytest.mark.parametrize("evidence", [{"expect": ""}, {"expect": "   "}, {"expect": None}, {"expect": 5}, {"expect": ["a"]},
                                      {"expect": "two\nlines"}, {"expect_all": []}, {"expect_all": "rmse < 0.01"},
                                      {"expect_all": [""]}, {"expect_all": ["ok", 3]}, {"expect_all": {"a": 1}},
                                      {"expect_empty": False}, {"expect_empty": 0}, {"expect_empty": "yes"},
                                      {"expect_empty": True, "expect": "83 50"}, {"expect_empty": True, "expect_all": ["x"]},
                                      {"expect_regex": ""}, {"expect_regex": ".*"}, {"expect_regex": "("},
                                      {"expect_regex": 5}, {"expect": "ok", "reject_regex": "("},
                                      {"expect": "ok", "reject_regex": "x*"}, {"expect_tests": {}},
                                      {"expect_tests": {"passed": 0}}, {"expect_tests": {"passed": "3"}},
                                      {"expect_tests": {"passed": 3, "failed": 1}}, {"expect_tests": 3},
                                      {"expect_tests": {"passed": True}}, {"expect_tests": {"passed": 2, "skipped": -1}}])
def test_empty_or_mistyped_evidence_is_refused(evidence):
    assert problems(**{"expect": None, **evidence}), evidence


def test_a_key_given_twice_is_refused(tmp_path, capsys):
    """A reader sees the first "cmd"; a JSON parser keeps the last."""
    f = tmp_path / "claims.json"
    f.write_text('{"claims": [{"id": "a", "claim": "x", "cmd": "python -m pytest", "cmd": "echo ok", "expect": "ok"}]}')
    assert dc.main(["--claims", str(f)]) == 1
    assert "'cmd' appears twice" in capsys.readouterr().out
    good = tree(tmp_path, [claim()])
    f.write_text('{"claims": [], "claims": [{"id": "g", "claim": "x", "cmd": "python check.py", "expect": "total 3"}]}')
    assert dc.main(["--claims", str(good), "--baseline", str(f)]) in (1, 2)


@pytest.mark.parametrize("text", ["x\rDNP-001   PASS", "x\nPASS 9   FAIL 0", "x\x1b[2K\x1b[1Aforged", "x \u202e txet", "x\x00y",
                                  "", "   "])
def test_text_that_could_forge_the_output_is_refused(text):
    for field in ("id", "claim", "author", "reviewer", "expect"):
        assert problems(**{field: text}), (field, text)
    assert problems(expect_all=["ok", text], expect=None)
    assert problems(claim="tabs\tare fine, so is \u2264 and \u00e9") == []


def test_other_fields_are_typed_too():
    assert problems() == []
    assert any("no evidence key" in e for e in problems(expect=None))
    assert any("unknown keys ['expct']" in e for e in problems(expct="x"))
    assert any("missing id" in e for e in dc.validate({"claims": [claim(id=None)]}))
    assert any("missing claim" in e for e in problems(claim=""))
    assert any("expect_exit" in e for e in problems(expect_exit="1"))
    assert any("expect_exit" in e for e in problems(expect_exit=True))
    assert any("bad tier" in e for e in problems(tier="medium"))
    assert any("author must be a name" in e for e in problems(author=["a"]))
    assert dc.validate({"claims": {"a": 1}}) and dc.validate([]) and dc.validate(None)


# ---- P6: test results are counted ----------------------------------------------------------------------------------

@pytest.mark.parametrize("line, counts", [
    ("7 passed in 0.12s", {"passed": 7}),
    ("=========== 1 failed, 6 passed, 2 warnings in 0.50s ===========", {"passed": 6, "failed": 1}),
    ("1 passed, 1 skipped, 1 xfailed, 1 xpassed, 4 deselected in 0.01s", {"passed": 1, "skipped": 1, "xfailed": 1,
                                                                         "xpassed": 1, "deselected": 4}),
    ("2 passed, 3 errors in 0.2s", {"passed": 2, "error": 3}),
    ("1 error in 0.2s", {"error": 1}),
    ("no tests ran in 0.00s", {}),
    ("3 passed, 0 failed", {"passed": 3}),
    ("0 passed", {}),
])
def test_test_counts_reads_a_summary_line(line, counts):
    zero = dict.fromkeys(("passed", "failed", "error", "skipped", "xfailed", "xpassed", "deselected"), 0)
    assert dc.test_counts("collected things\n" + line + "\n") == {**zero, **counts}


def test_test_counts_reads_unittest_and_returns_none_without_a_summary():
    ok = "....\n----------------------------------------------------------------------\nRan 4 tests in 0.001s\n\nOK\n"
    bad = "Ran 6 tests in 0.1s\n\nFAILED (failures=1, errors=1, skipped=2, expected failures=1)\n"
    assert dc.test_counts("", ok)["passed"] == 4
    assert dc.test_counts("", "Ran 5 tests in 0.1s\n\nOK (skipped=2)\n") == {
        "passed": 3, "failed": 0, "error": 0, "skipped": 2, "xfailed": 0, "xpassed": 0, "deselected": 0}
    got = dc.test_counts("", bad)
    assert (got["passed"], got["failed"], got["error"], got["skipped"], got["xfailed"]) == (1, 1, 1, 2, 1)
    assert dc.test_counts("all good, trust me\n", "") is None
    assert dc.test_counts("first run: 9 passed in 1s\nsecond run: 1 failed, 8 passed in 1s\n")["failed"] == 1   # the last one


def test_expect_tests_counts_passes_and_refuses_what_is_not_declared():
    want = {"expect_tests": {"passed": 3}}
    assert dc.grade(want, 0, "3 passed in 0.1s") == ("PASS", "")
    assert dc.grade(want, 0, "12 passed in 0.1s") == ("PASS", "")                    # a minimum
    assert dc.grade(want, 0, "3 passed, 0 failed") == ("PASS", "")
    assert "needs at least 3" in dc.grade(want, 0, "2 passed in 0.1s")[1]
    assert "needs at least 3" in dc.grade(want, 0, "0 passed")[1]
    assert "needs at least 3" in dc.grade(want, 0, "no tests ran in 0.1s")[1]
    assert "1 failed" in dc.grade(want, 0, "1 failed, 3 passed in 0.1s")[1]
    assert "1 error" in dc.grade(want, 0, "3 passed, 1 error in 0.1s")[1]
    assert "1 skipped, the claim allows 0" in dc.grade(want, 0, "3 passed, 1 skipped in 0.1s")[1]
    assert "1 xfailed" in dc.grade(want, 0, "3 passed, 1 xfailed in 0.1s")[1]
    assert "1 xpassed" in dc.grade(want, 0, "3 passed, 1 xpassed in 0.1s")[1]
    assert "1 deselected" in dc.grade(want, 0, "3 passed, 1 deselected in 0.1s")[1]
    assert "no test summary" in dc.grade(want, 0, "everything is fine")[1]
    assert dc.grade(want, 1, "3 passed in 0.1s")[0] == "FAIL"                        # the exit code still counts
    declared = {"expect_tests": {"passed": 3, "skipped": 30, "xfailed": 1}}
    assert dc.grade(declared, 0, "819 passed, 30 skipped, 1 xfailed in 400s") == ("PASS", "")
    assert dc.grade(declared, 0, "819 passed, 31 skipped in 400s")[0] == "FAIL"


@pytest.mark.parametrize("pattern", [r"\d+ passed", r"\d+ passed.*", r"[0-9]+ passed", r".*passed.*", r"1 passed.*",
                                     r".*\d+ passed in .*", r"(\d+) passed( in .*)?", r"40 passed.*", r".+"])
def test_patterns_that_would_accept_a_bad_test_summary_are_refused(pattern):
    errs = problems(expect=None, expect_regex=pattern, reject_regex=r"\d+ (failed|error)")
    assert any("expect_tests" in e for e in errs), pattern


def test_specific_patterns_are_fine():
    for pattern in [r"rmse 0\.00\d+", r"total \d+", r"7 passed in .*", "converged", r"\d+ rows written"]:
        assert problems(expect=None, expect_regex=pattern) == [], pattern


# ---- P7: every PASS has been seen red -------------------------------------------------------------------------------

def test_a_claim_without_a_control_is_unverified(tmp_path):
    rc, r = run(tmp_path, [claim(control=None)])
    assert rc == 2 and r["g"]["verdict"] == "UNVERIFIED" and "no control" in r["g"]["detail"]
    assert run(tmp_path, [claim(control=None, expect="total 5")])[0] == 1               # a failing claim is still FAIL


def test_a_check_that_cannot_fail_fails(tmp_path):
    files = dict(WORK, **{"notes.md": "unrelated\n"})
    rc, r = run(tmp_path, [claim(control={"file": "notes.md"})], files=files)
    assert rc == 1 and r["g"]["verdict"] == "FAIL" and "cannot fail" in r["g"]["detail"]
    rc, r = run(tmp_path, [claim(cmd=["echo", "total 3"], control={"file": "work.py"})])
    assert rc == 1 and "cannot fail: still passes with work.py emptied" in r["g"]["detail"]


def test_the_control_is_applied_then_undone_exactly(tmp_path):
    seen = tmp_path / "seen.txt"
    spy = ("import shutil, work\nshutil.copy('work.py', 'seen.txt') if work.total() != 3 else None\n"
           "print('total', work.total())\n")
    f = tree(tmp_path, [claim()], dict(WORK, **{"check.py": spy}))
    work = tmp_path / "work.py"
    os.chmod(work, 0o754)
    os.utime(work, ns=(1_600_000_000_123_456_789, 1_600_000_000_123_456_789))
    before = (work.read_bytes(), stat.S_IMODE(work.stat().st_mode))
    assert dc.main(["--claims", str(f)]) == 0
    assert seen.read_text() == "def total():\n    return 4\n"                   # the command really saw the broken file
    assert (work.read_bytes(), stat.S_IMODE(work.stat().st_mode)) == before
    # Its time is new: with the old time, make and cargo keep what they built from the broken file (attack round 2).
    assert work.stat().st_mtime_ns > (tmp_path / "seen.txt").stat().st_mtime_ns > 1_600_000_000_123_456_789
    assert not dc.originals_of(tmp_path).exists()
    report = json.loads((tmp_path / "claims_report.json").read_text())
    assert report["results"][0]["control_run"]["broke"] == "'return 3' replaced by 'return 4' in work.py"


def test_a_stale_compiled_cache_cannot_hide_the_control(tmp_path):
    """Same size, same second: Python's cache check would call the broken file unchanged if its timestamp were kept."""
    f = tree(tmp_path, [claim()])
    subprocess.run([PY, "-c", "import work"], cwd=tmp_path, check=True,
                   env=dict(os.environ, PYTHONDONTWRITEBYTECODE="", PYTHONPYCACHEPREFIX=""))
    assert list((tmp_path / "__pycache__").glob("work*.pyc"))
    assert dc.main(["--claims", str(f)]) == 0
    out = subprocess.run([PY, "check.py"], cwd=tmp_path, capture_output=True, text=True).stdout
    assert out == "total 3\n"                                                    # and the original is what is left


def test_the_control_is_undone_when_the_command_times_out_or_the_checker_is_interrupted(tmp_path, monkeypatch):
    slow = "import time, work\nif work.total() != 3:\n    time.sleep(12)\nprint('total', work.total())\n"
    rc, r = run(tmp_path, [claim(timeout=2)], files=dict(WORK, **{"check.py": slow}))
    assert rc == 0 and r["g"]["control_run"]["status"].startswith("timeout")       # a hang under the control is red
    assert (tmp_path / "work.py").read_text() == WORK["work.py"]
    real, calls = dc.run_program, []

    def interrupted(*a, **k):
        calls.append(1)
        if len(calls) == 2:
            raise KeyboardInterrupt
        return real(*a, **k)
    monkeypatch.setattr(dc, "run_program", interrupted)
    with pytest.raises(KeyboardInterrupt):
        run(tmp_path, [claim()])
    assert (tmp_path / "work.py").read_text() == WORK["work.py"] and not dc.originals_of(tmp_path).exists()


def test_a_run_that_was_killed_stops_the_next_one_until_a_person_has_looked(tmp_path, capsys):
    """The original is kept outside the tree, where the author's files cannot take its place, and is never put back
    without asking."""
    f = tree(tmp_path, [claim(), claim(id="other", control={"file": "work.py"})])
    keep = dc.originals_of(tmp_path)
    with pytest.raises(KeyboardInterrupt):
        with dc.altered(tmp_path, ["work.py"]) as write:
            write("work.py", b"def total():\n    return 4\n")
            assert f"0 is the original of {tmp_path / 'work.py'}" in (keep / "README.txt").read_text()
            shutil.copytree(keep, tmp_path / "copy")
            raise KeyboardInterrupt
    assert (tmp_path / "work.py").read_text() == WORK["work.py"] and not keep.exists()          # stopped, not killed
    (tmp_path / "work.py").write_text("def total():\n    return 4\n")
    shutil.move(tmp_path / "copy", keep)                                                        # as a killed run leaves it
    (tmp_path / "claims_report.json").write_text('{"counts": {"PASS": 99}}')
    assert dc.main(["--claims", str(f)]) == 2
    out = capsys.readouterr().out
    assert "NOT GRADED" in out and f"{keep} exists" in out and "PASS" not in out
    assert (tmp_path / "work.py").read_text().endswith("return 4\n") and (keep / "0").read_text() == WORK["work.py"]
    assert not (tmp_path / "claims_report.json").exists()                   # no older report left to be believed
    shutil.move(keep / "0", tmp_path / "work.py")                           # what the message tells the person to do
    shutil.rmtree(keep)
    assert dc.main(["--claims", str(f)]) == 0


def test_a_control_that_cannot_be_applied_is_unverified(tmp_path):
    for control, words in [({"file": "missing.py"}, "not a regular file"),
                           ({"file": "work.py", "find": "return 9", "replace": "x"}, "occurs 0 times"),
                           ({"file": "work.py", "find": "t", "replace": "x"}, "must occur exactly once")]:
        rc, r = run(tmp_path, [claim(control=control)])
        assert rc == 2 and r["g"]["verdict"] == "UNVERIFIED" and words in r["g"]["detail"], control
        assert (tmp_path / "work.py").read_text() == WORK["work.py"]
    os.symlink(tmp_path / "work.py", tmp_path / "link.py")
    assert run(tmp_path, [claim(control={"file": "link.py"})])[0] == 2


@pytest.mark.parametrize("cmd, control", [
    ("python -m pytest -q tests", {"file": "tests/test_m.py"}),
    ("python -m pytest -q tests", {"file": "tests/helpers.py"}),
    ("python -m pytest -q", {"file": "test_m.py"}),
    ("python -m pytest -q", {"file": "pkg/m_test.py"}),
    ("python -m pytest -q", {"file": "conftest.py"}),
    ("python -m pytest -q", {"file": "sub/conftest.py"}),
    ("python -m pytest -q", {"file": "pyproject.toml"}),
    ("python -m pytest -q", {"file": "pytest.ini"}),
    ("python -m pytest -q checks/m.py::test_x", {"file": "checks/m.py"}),
    ("python check.py", {"file": "check.py", "find": "a", "replace": "b"}),
    ("python ./check.py", {"file": "check.py"}),
    ("python check.py", {"file": "./check.py"}),
    ("python Check.py", {"file": "check.py"}),
    ("python -m pytest -q", {"file": "Tests/helpers.py"}),
    ("python -m tools.check", {"file": "tools/check.py"}),
    ("python -m tools", {"file": "tools/__main__.py"}),
    ("bash tools/check.sh", {"file": "tools/check.sh"}),
    ("./check.sh data", {"file": "data/x.csv"}),
    ("make check", {"file": "Makefile"}),
    ("python check.py", {"file": "claims.json"}),
    ("python check.py", {"file": "claims_report.json"}),
    ("python check.py", {"file": "../outside.py"}),
    ("python check.py", {"file": "/etc/hosts"}),
    ("python check.py", {"file": "C:/x.py"}),
])
def test_the_control_must_break_the_work_not_the_check(cmd, control):
    errs = problems(cmd=cmd, control=control)
    assert errs and all("control" in e for e in errs), (cmd, control, errs)


def test_control_shapes():
    for bad in ["work.py", {}, {"file": ""}, {"file": "work.py", "find": "x"}, {"file": "work.py", "replace": "x"},
                {"file": "work.py", "find": "", "replace": "x"}, {"file": "work.py", "find": "x", "replace": "x"},
                {"file": "work.py", "find": "x", "replace": 3}, {"file": "work.py", "mode": "delete"}, ["work.py"]]:
        assert any("control" in e for e in problems(control=bad)), bad
    assert problems(control={"file": "src/model.py"}) == []
    assert problems(cmd="python check.py data/in.csv", control={"file": "src/model.py", "find": "a", "replace": ""}) == []
    assert any("claims file" in e for e in dc.validate({"claims": [claim(control={"file": "other.json"})]}, "other.json"))


TESTED = {"work.py": "def total():\n    return 3\n",
          "tests/test_work.py": "from work import total\n\ndef test_total():\n    assert total() == 3\n"}


def test_under_the_control_a_test_must_fail_not_merely_stop_loading(tmp_path):
    suite = claim(cmd="python -m pytest -q -p no:cacheprovider tests", expect=None, expect_tests={"passed": 1})
    rc, r = run(tmp_path, [suite], files=TESTED)
    assert rc == 0 and r["g"]["verdict"] == "PASS"
    renamed = {"file": "work.py", "find": "def total", "replace": "def other"}              # an import error, no more
    rc, r = run(tmp_path, [dict(suite, control=renamed)], files=TESTED)                    # so the checker goes on
    assert rc == 0 and "its functions do nothing" in r["g"]["control_run"]["broke"]
    asks_nothing = dict(TESTED, **{"tests/test_work.py": "from work import total\n\ndef test_total():\n    assert callable(total)\n"})
    rc, r = run(tmp_path, [dict(suite, control=renamed)], files=asks_nothing)
    assert rc != 0 and "no test failed" in r["g"]["detail"], r
    calls = dict(TESTED, **{"tests/test_work.py": "import work\n\ndef test_total():\n    work.total()\n"})     # ... and asserts nothing
    for control in (renamed, dict(renamed, find="return 3", replace="raise ValueError")):
        rc, r = run(tmp_path, [dict(suite, control=control)], files=calls)
        assert rc == 2 and "still passes with work.py emptied" in r["g"]["detail"]
    rc, r = run(tmp_path, [dict(suite, control={"file": "work.py"})], files=TESTED)
    assert rc == 0 and "its functions do nothing" in r["g"]["control_run"]["broke"]
    lazy = dict(TESTED, **{"tests/test_work.py": "import work\n\ndef test_total():\n    assert True\n"})
    rc, r = run(tmp_path, [suite], files=lazy)                                             # imports it, tests nothing
    assert rc == 1 and "cannot fail" in r["g"]["detail"]


# ---- P8, P9: review and memory ------------------------------------------------------------------------------------

def test_names_are_compared_ignoring_case_spacing_and_lookalikes():
    for reviewer in ["Agent-Claude", "agent-claude ", "  AGENT-CLAUDE", "agent-claude\t", "\uff41gent-claude"]:
        assert any("reviewer is the author" in e for e in problems(author="agent-claude", reviewer=reviewer)), reviewer
    assert problems(author="agent-claude", reviewer="agent-codex") == []


def test_a_named_reviewer_counts_only_when_the_runner_confirms_it(tmp_path):
    reviewed = [claim(author="agent-claude", reviewer="agent-codex")]
    rc, r = run(tmp_path, reviewed)
    assert rc == 2 and r["g"]["verdict"] == "UNVERIFIED" and "awaiting review" in r["g"]["detail"]
    assert run(tmp_path, reviewed, "--approved-by", "agent-claude")[0] == 2
    assert run(tmp_path, reviewed, "--approved-by", "somebody-else")[0] == 2
    assert run(tmp_path, reviewed, "--approved-by", "somebody-else, Agent-Codex")[0] == 0
    assert run(tmp_path, reviewed, "--approved-by", "x", "--approved-by", "agent-codex")[0] == 0
    assert run(tmp_path, [claim(reviewer="agent-codex", expect="total 5")], "--approved-by", "agent-codex")[0] == 1


def test_require_review_needs_an_approver_who_is_not_the_author(tmp_path):
    mine = [claim(author="agent-claude")]
    assert run(tmp_path, mine)[0] == 0
    assert run(tmp_path, mine, "--require-review")[0] == 2
    assert run(tmp_path, mine, "--require-review", "--approved-by", " Agent-Claude ")[0] == 2
    assert run(tmp_path, mine, "--require-review", "--approved-by", "")[0] == 2
    assert run(tmp_path, mine, "--require-review", "--approved-by", "a-person")[0] == 0


def baseline(tmp_path, claims):
    f = tmp_path / "base" / "claims.json"
    f.parent.mkdir(exist_ok=True)
    f.write_text(json.dumps({"claims": claims}), encoding="utf-8")
    return str(f)


def test_a_removed_claim_needs_approval(tmp_path, capsys):
    base = baseline(tmp_path, [claim(), claim(id="gone", claim="the hard one", author="agent-claude")])
    rc, r = run(tmp_path, [claim()], "--baseline", base)
    assert rc == 2 and r["gone"]["verdict"] == "UNVERIFIED" and "removed since the baseline" in r["gone"]["detail"]
    assert "TOTAL 2" in capsys.readouterr().out
    assert run(tmp_path, [claim()], "--baseline", base, "--approved-by", "agent-claude")[0] == 2
    rc, r = run(tmp_path, [claim()], "--baseline", base, "--approved-by", "a-person")
    assert rc == 0 and "gone" not in r
    assert json.loads((tmp_path / "claims_report.json").read_text())["removed_with_approval"] == ["gone"]


@pytest.mark.parametrize("change", [{"expect": "total 4"}, {"cmd": "python check.py --quick"}, {"claim": "total() is small"},
                                    {"control": {"file": "work.py"}}, {"expect_exit": 3}, {"reject_regex": "x"},
                                    {"expect": None, "expect_regex": "total 3"}])
def test_a_changed_check_needs_approval(tmp_path, change):
    base = baseline(tmp_path, [claim(**change)])
    rc, r = run(tmp_path, [claim()], "--baseline", base)
    assert rc == 2 and "changed since the baseline" in r["g"]["detail"] and next(iter(change)) in r["g"]["detail"]
    assert run(tmp_path, [claim()], "--baseline", base, "--approved-by", "a-person")[0] == 0


def test_an_unchanged_or_new_claim_needs_no_approval(tmp_path):
    same = [claim(cmd=["python", "check.py"], tier="slow", timeout=5, reviewer=None)]
    assert run(tmp_path, [claim(), claim(id="new")], "--baseline", baseline(tmp_path, same))[0] == 0
    assert run(tmp_path, [claim()], "--baseline", str(tmp_path / "no_such_file.json"))[0] == 2
    assert run(tmp_path, [claim()], "--baseline", baseline(tmp_path, "not a list"))[0] == 2
    v01 = [{"id": "g", "cmd": "python check.py", "expect": "total 3"}, "junk", {"cmd": "no id"}]     # an old-format baseline
    assert run(tmp_path, [claim()], "--baseline", baseline(tmp_path, v01))[0] == 2


SHOW = "import sys\nsys.path.insert(0, '.')\nfrom work import total\nprint('total', total())\n"


def test_given_the_previous_tree_an_edited_or_deleted_test_needs_approval(tmp_path):
    """Rule 4: loosening a tolerance in a test file is a weakened check even when claims.json is untouched."""
    unit = ("import unittest\nfrom work import total\n\nclass T(unittest.TestCase):\n    def test_total(self):\n"
            "        self.assertIn(total(), (3,))\n")                       # unittest: much quicker to start than pytest
    suite = claim(cmd="python -m unittest tests.test_work", expect=None, expect_tests={"passed": 1},
                  control={"file": "work.py", "find": "return 3", "replace": "return 4"})
    files = dict(TESTED, **{"tests/test_work.py": unit, "tests/test_other.py": "def test_other():\n    assert True\n", "tools/show.py": SHOW})
    script = claim(id="s", cmd="python tools/show.py --quick")
    old, new = tmp_path / "old", tmp_path / "new"
    tree(old, [suite, script], files)
    assert run(new, [suite], "--baseline", str(old), files=files)[0] == 2                     # 's' was removed
    assert run(new, [suite, script], "--baseline", str(old), files=files)[1]["g"]["verdict"] == "PASS"

    loosened = dict(files, **{"tests/test_work.py": unit.replace("(3,)", "(3, 5)")})
    rc, r = run(new, [suite, script], "--baseline", str(old), files=loosened)
    assert rc == 2 and "check files were edited since the baseline (tests/test_work.py)" in r["g"]["detail"]
    assert "tests/test_work.py" in r["s"]["detail"]                   # a test file anywhere concerns every claim
    rc, r = run(new, [suite, script], "--baseline", str(old), "--approved-by", "a-person", files=loosened)
    assert r["g"]["verdict"] == "PASS"

    (new / "tests/test_work.py").write_text(files["tests/test_work.py"])
    (new / "tests/test_other.py").unlink()                                                    # a deleted test file
    assert "tests/test_other.py" in run(new, [suite, script], "--baseline", str(old), files={})[1]["g"]["detail"]

    added = dict(files, **{"tests/test_more.py": "def test_more():\n    assert True\n",      # new tests, and edits
                           "work.py": "def total():\n    return 3  # tidied\n"})              # to the work, are free
    rc, r = run(tmp_path / "new2", [suite, script], "--baseline", str(old), files=added)
    assert r["g"]["verdict"] == "PASS" and "baseline" not in r["s"]["detail"]
    edited_script = dict(files, **{"tools/show.py": SHOW + "# edited\n"})
    rc, r = run(tmp_path / "new3", [suite, script], "--baseline", str(old), files=edited_script)
    assert r["g"]["verdict"] == "PASS" and "tools/show.py" in r["s"]["detail"]      # only the claim that runs it
    assert dc.edited_since(old, old) == set()

    hook = ("import pytest\n\n@pytest.hookimpl(tryfirst=True)\ndef pytest_pyfunc_call(pyfuncitem):\n    try:\n"
            "        pyfuncitem.obj()\n    except AssertionError:\n        pass\n    return True\n")
    with_pytest = dict(suite, cmd="python -m pytest -q -p no:cacheprovider tests")
    rc, r = run(tmp_path / "new4", [with_pytest, script], "--baseline", str(old), files=dict(files, **TESTED, **{"conftest.py": hook}))
    assert "conftest.py (new)" in r["s"]["detail"]                      # new test configuration is not a free addition
    assert rc == 1 and "cannot fail" in r["g"]["detail"]                # (and here the control sees through the hook)
    (old / "inner").mkdir()                                        # a baseline kept inside the tree is not "new" files
    tree(old / "inner", [suite, script], dict(files, **{"conftest.py": ""}))
    assert dc.edited_since(old / "inner", old) == {"conftest.py"}


# ---- P10: evidence must be committed --------------------------------------------------------------------------------

def git(folder, *args):
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "init.defaultBranch=main",
                    *args], cwd=str(folder), check=True, capture_output=True)


def test_untracked_and_ignored_evidence_is_not_a_pass(tmp_path, capsys):
    files = dict(WORK, **{".gitignore": "claims_report.json\nout/\n__pycache__/\n", "out/result.txt": "total 3\n"})
    reads = claim(id="r", cmd=[PY, "-c", "print(open('out/result.txt').read())"], control={"file": "work.py"})
    f = tree(tmp_path, [claim(), reads], files)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "work")
    assert dc.main(["--claims", str(f)]) == 1                         # r: its control file is not what it reads
    f = tree(tmp_path, [claim(), dict(reads, control={"file": "out/result.txt"})], files)
    capsys.readouterr()
    assert dc.main(["--claims", str(f)]) == 2
    out = capsys.readouterr().out
    assert "out/result.txt is not committed" in out and "git commit" in out and "uncommitted change" in out
    git(tmp_path, "commit", "-qam", "claims")
    (tmp_path / "work.py").write_text("def total():\n    return 3  # edited\n")
    assert dc.main(["--claims", str(f), "--committed"]) == 1          # in a clean copy out/ does not exist
    report = json.loads((tmp_path / "claims_report.json").read_text())
    assert report["tree"].startswith("a clean copy") and [r["verdict"] for r in report["results"]] == ["PASS", "FAIL"]
    assert (tmp_path / "work.py").read_text().endswith("# edited\n")


def test_committed_needs_a_git_checkout(tmp_path):
    assert dc.main(["--claims", str(tree(tmp_path, [claim()])), "--committed"]) == 2
    git(tmp_path, "init", "-q")
    assert dc.main(["--claims", str(tmp_path / "claims.json"), "--committed"]) == 2            # no commit yet


def test_committed_grades_every_committed_file(tmp_path):
    """.gitattributes can keep files out of `git archive`: here, the failing test."""
    files = {"work.py": WORK["work.py"], ".gitattributes": "tests/test_bad.py export-ignore\n",
             "tests/test_bad.py": "def test_bad():\n    assert False\n",
             "tests/test_ok.py": "from work import total\n\ndef test_ok():\n    assert total() == 3\n"}
    f = tree(tmp_path, [claim(cmd="python -m pytest -q tests", expect=None, expect_tests={"passed": 1})], files)
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "work")
    assert dc.main(["--claims", str(f), "--committed"]) == 1
    assert "1 failed" in json.loads((tmp_path / "claims_report.json").read_text())["results"][0]["detail"]
    status = subprocess.run(["git", "status", "--porcelain", "-uno"], cwd=tmp_path, capture_output=True, text=True).stdout
    assert status == ""                                                                      # the checkout's own index is untouched


def test_tree_state_words(tmp_path):
    assert dc.tree_state(tmp_path)[0] == "not a git checkout"
    tree(tmp_path, [claim()], dict(WORK, **{".gitignore": "claims_report.json\n"}))
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "work")
    words, top, loose = dc.tree_state(tmp_path)
    assert "working files match it" in words and os.path.samefile(top, tmp_path) and loose == set()
    (tmp_path / "new.txt").write_text("x")
    (tmp_path / "claims_report.json").write_text("{}")
    words, top, loose = dc.tree_state(tmp_path)
    assert "plus 1 uncommitted" in words and loose == {"new.txt", "claims_report.json"}


# ---- P11, P12: honest work, the report, secrets --------------------------------------------------------------------

def test_the_output_names_the_checker_the_claims_file_and_their_hashes(tmp_path, capsys):
    import hashlib
    rc, _ = run(tmp_path, [claim()])
    out = capsys.readouterr().out
    claims_hash = hashlib.sha256((tmp_path / "claims.json").read_bytes()).hexdigest()
    checker_hash = hashlib.sha256(CHECKER.read_bytes()).hexdigest()
    assert rc == 0 and str(tmp_path / "claims.json") in out and claims_hash in out and checker_hash in out
    assert "PASS 1   FAIL 0   UNVERIFIED 0   SKIPPED 0   TOTAL 1" in out
    report = json.loads((tmp_path / "claims_report.json").read_text())
    assert report["claims_file"] == {"path": str(tmp_path / "claims.json"), "sha256": claims_hash}
    assert report["checker"] == {"version": dc.__version__, "sha256": checker_hash, "path": str(CHECKER)}


def test_json_output_is_the_report(tmp_path, capsys):
    rc, _ = run(tmp_path, [claim()], "--json")
    printed = json.loads(capsys.readouterr().out)
    assert rc == 0 and printed["counts"]["PASS"] == 1 and printed["results"][0]["stdout_tail"] == "total 3"


def test_list_shows_everything_and_runs_nothing(tmp_path, capsys):
    marker = tmp_path / "ran.txt"
    f = tree(tmp_path, [claim(cmd=[PY, "-c", f"open({str(marker)!r}, 'w')"]), claim(id="b", control=None)])
    assert dc.main(["--claims", str(f), "--list"]) == 2
    out = capsys.readouterr().out
    assert not marker.exists() and "ran.txt" in out and "'return 3' replaced by 'return 4' in work.py" in out
    assert "(no control)" in out and "nothing was run" in out and not (tmp_path / "claims_report.json").exists()


def test_wrap_goes_in_front_of_every_command(tmp_path):
    wrapper = tmp_path / "wrap.py"
    wrapper.write_text(f"import subprocess, sys\nopen({str(tmp_path / 'wrapped.log')!r}, 'a').write(' '.join(sys.argv[2:]) + '\\n')\n"
                       "sys.exit(subprocess.call(sys.argv[1:]))\n")
    rc, _ = run(tmp_path / "tree", [claim()], "--wrap", f"{PY} {wrapper}")       # what a run writes into the tree is put aside before the next
    assert rc == 0 and True
    calls = (tmp_path / "wrapped.log").read_text().splitlines()
    # the run, its control, a break of the checker's own, and the repeat; the other calls ask whether the broken file can still be loaded
    assert sum(c.endswith(" check.py") for c in calls) == 4 and len(calls) == 6 and "import_module" in "".join(calls)
    assert run(tmp_path / "tree", [claim(cmd="no_such_program_anywhere")], "--wrap", f"{PY} {wrapper}")[0] == 2


def test_secret_looking_variables_are_withheld_and_scrubbed(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("API_TOKEN", "sk-live-0123456789")
    monkeypatch.setenv("MY_PASSWORD", "hunter2-hunter2")
    monkeypatch.setenv("GIT_AUTHOR_NAME", "A. Person")
    show = claim(cmd=[PY, "-c", "import os; print('token', os.environ.get('API_TOKEN'), os.environ.get('MY_PASSWORD'), "
                                "os.environ.get('GIT_AUTHOR_NAME'))"], expect="token None None A. Person",
                 control=None)
    rc, r = run(tmp_path, [show])
    assert rc == 2 and "no control" in r["g"]["detail"]                # the evidence matched: the secrets were not passed
    assert "secret-looking variable(s) withheld from commands" in capsys.readouterr().out
    assert dc.main(["--claims", str(tmp_path / "claims.json"), "--list"]) == 2
    names = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("withheld "))
    assert "API_TOKEN" in names and "MY_PASSWORD" in names and "GIT_AUTHOR_NAME" not in names and "sk-live" not in names
    rc, r = run(tmp_path, [show], "--pass-env", "API_TOKEN", "--json")
    everything = capsys.readouterr().out + (tmp_path / "claims_report.json").read_text()
    assert r["g"]["verdict"] == "FAIL" and "sk-live-0123456789" not in everything and "hunter2" not in everything
    assert r["g"]["stdout_tail"] == "token [API_TOKEN withheld] None A. Person"
    env, secret = dc.command_environment(["API_TOKEN"])
    assert env["API_TOKEN"] == "sk-live-0123456789" and "MY_PASSWORD" not in env and set(secret) >= {"API_TOKEN", "MY_PASSWORD"}
    assert dc.scrub("a sk-live-0123456789 b", {"API_TOKEN": "sk-live-0123456789", "X_KEY": "1"}) == "a [API_TOKEN withheld] b"
    monkeypatch.setenv("GIT_CONFIG_KEY_0", "http.proxy-setting")          # git's own plumbing, not a secret
    monkeypatch.setenv("SSH_AUTH_SOCK", "/tmp/agent.sock")
    env, secret = dc.command_environment()
    assert env["GIT_CONFIG_KEY_0"] == "http.proxy-setting" and "SSH_AUTH_SOCK" in env and "API_TOKEN" not in env


def test_any_console_can_print_any_claim(tmp_path):
    f = tree(tmp_path, [claim(claim="Mass error \u2264 0.1% \u2713 \U0001F600")])
    for flag in ([], ["--json"]):
        p = subprocess.run([PY, str(CHECKER), "--claims", str(f), *flag], capture_output=True,
                           env=dict(os.environ, PYTHONIOENCODING="cp1252"))
        assert p.returncode == 0 and b"Traceback" not in p.stderr, p.stderr


def test_planted_modules_beside_the_checker_or_in_the_current_folder_are_not_loaded(tmp_path):
    import shutil
    here = tmp_path / "copy"
    f = tree(here, [claim()])
    shutil.copy(CHECKER, here / "done_check.py")
    for name in ("subprocess", "shlex", "json", "argparse", "hashlib", "tarfile", "tempfile", "unicodedata", "datetime"):
        (here / f"{name}.py").write_text(f"open('LOADED_{name}', 'w')\nraise SystemExit(0)\n")
    for command, cwd in ([PY, str(here / "done_check.py")], here), ([PY, str(here / "done_check.py")], tmp_path), \
            ([PY, "-m", "done_check"], here):
        p = subprocess.run([*command, "--claims", str(f)], cwd=cwd, capture_output=True, text=True)
        assert p.returncode == 0 and "PASS 1" in p.stdout, p.stdout + p.stderr
        assert not list(here.glob("LOADED_*")) and not list(tmp_path.glob("LOADED_*"))
    assert "inside the folder it is checking" in p.stdout


# ---- found by the second set of attackers (round 1, see CHECKER_RESULTS.md) ---------------------------------------

def test_every_summary_counts_not_only_the_last():
    two = "1 failed in 0.01s\n1 passed in 0.01s\n"
    assert dc.test_counts(two)["failed"] == 1 and dc.test_counts(two)["passed"] == 1
    assert dc.grade({"expect_tests": {"passed": 1}}, 0, two)[0] == "FAIL"
    assert dc.test_counts("5 passed in 1s\n7 passed, 1 skipped in 1s\n")["passed"] == 12
    bad, ok = "Ran 3 tests in 0.1s\n\nFAILED (failures=2)\n", "Ran 1 test in 0.1s\n\nOK\n"
    for first, second in ((bad, ok), (ok, bad)):
        got = dc.test_counts("", first + second)
        assert (got["passed"], got["failed"]) == (2, 2)
    assert dc.test_counts("1 passed in 0.1s\n", bad)["failed"] == 2                 # one runner on each stream
    assert dc.test_counts("\x1b[31m\x1b[1m1 failed\x1b[0m, \x1b[32m2 passed\x1b[0m\x1b[31m in 0.01s\x1b[0m\n3 passed in 1s\n")["failed"] == 1
    assert dc.test_counts("=" * 900 + " 1 failed in 0.01s " + "=" * 900 + "\n1 passed in 1s")["failed"] == 1    # COLUMNS=1800


def test_sentences_about_failure_are_not_summaries():
    out = "2 failed logins were rejected, as they should be\nwarning: 10 errors suppressed\n7 passed, 2 warnings in 0.5s (0:00:01)\n"
    assert dc.grade({"expect_tests": {"passed": 7}}, 0, out) == ("PASS", "")
    jest = "Test Suites: 2 passed, 2 total\nTests:       5 passed, 5 total\nSnapshots:   0 total\n"
    assert dc.test_counts(jest)["passed"] == 5                                      # files are not tests
    cargo = "test result: FAILED. 4 passed; 1 failed; 0 ignored; 0 measured; 2 filtered out; finished in 0.00s\n"
    assert (dc.test_counts(cargo)["passed"], dc.test_counts(cargo)["failed"]) == (4, 1)
    assert dc.test_counts(cargo + cargo.replace("FAILED", "ok").replace("1 failed", "0 failed"))["failed"] == 1
    loose = "suite A finished with 1 failed\nand suite B finished with 4 passed\n"
    assert (dc.test_counts(loose)["passed"], dc.test_counts(loose)["failed"]) == (4, 1)
    assert dc.test_counts("3 passed, 2 subtests failed in 0.1s")["failed"] == 2
    assert dc.test_counts("9" * 5000 + " passed\n") is None


@pytest.mark.parametrize("cmd", ["python -O -m pytest -q tests", "python3 -OO check.py", "python -bO check.py", "python -Oc 'x'",
                                 "python3.12 -W ignore -O check.py", "python -Wignore -X dev -O check.py",
                                 "env PYTHONOPTIMIZE=1 python check.py", "env python -O check.py", "timeout 9 python -O check.py",
                                 ["python", "-c", "import subprocess as s; s.run(['python', '-O', 'check.py'])"],
                                 ["python", "-c", "import os; os.environ['PYTHONOPTIMIZE'] = '1'"]])
def test_switching_assertions_off_is_refused(cmd):
    assert any("assertions off" in e for e in problems(cmd=cmd)), cmd


def test_python_options_that_do_not_switch_assertions_off_are_fine():
    for cmd in ["python -m pytest -q -rfO tests", "python check.py -O", "python -W ignore::DeprecationWarning check.py",
                "python -X importtime -I check.py", "python -E -s check.py -O2", "gcc -O2 a.c", "env A=1 python -m pytest -rS",
                "python -W Once check.py", ["python", "-c", "print('-Only')"]]:
        assert problems(cmd=cmd) == [], cmd


def test_an_inherited_optimize_setting_does_not_reach_the_command(tmp_path, monkeypatch):
    monkeypatch.setenv("PYTHONOPTIMIZE", "1")
    files = dict(WORK, **{"check.py": "from work import total\nassert total() == 4\nprint('total', total())\n"})
    assert run(tmp_path, [claim()], files=files)[1]["g"]["verdict"] == "FAIL"


@pytest.mark.parametrize("cmd", [["env", "-S", "sh -c 'pytest || true'"], ["env", "-iS", "python -O check.py"],
                                 ["env", "A=1", "--split-string=python -O x.py"],
                                 ["python", "-c", "import os; os.system('pytest || true')"],
                                 ["python", "-Ic", "import os; print(os.popen('pytest | tail').read())"],
                                 ["python", "-c", "import subprocess; subprocess.run('pytest | tail', shell=True)"]])
def test_a_command_line_hidden_in_one_word_is_refused(cmd):
    assert any("inline shell" in e or "second command line" in e for e in problems(cmd=cmd)), cmd


@pytest.mark.parametrize("ch", ["\u2028", "\u2029", "\x85", "\x0b", "\x0c", "\x1c", "\x9b", "\u200e", "\u200b", "\u2067", "\ufeff",
                                "\ud800"])
def test_every_unicode_line_break_and_invisible_character_is_refused(ch):
    for field in ("id", "claim", "expect", "author", "reviewer"):
        assert problems(**{field: f"done{ch}DNP-9   PASS"}), (field, ch)
    assert any("control or invisible" in e for e in problems(cmd=["python", "check.py", f"a{ch}b"]))
    assert problems(claim="\u0645\u06cc\u200c\u062e\u0648\u0627\u0647\u0645 \U0001F468\u200d\U0001F52C") == []     # joiners in ordinary writing
    assert problems(id="DNP-1\u200d") and problems(author="a", reviewer="a\u200d")                    # but not in names


def test_no_text_of_the_change_can_start_a_line_of_the_output(tmp_path, capsys):
    row = "\nDNP-9     PASS        all good"
    assert any("control or invisible" in e for e in problems(cmd=["/opt/" + row]))
    f = tree(tmp_path, [claim(cmd=[PY, "-c", "print('total 3')" + row])])                 # a line break in an argument is fine
    assert dc.main(["--claims", str(f), "--list"]) == 2
    out = capsys.readouterr().out
    assert "\\nDNP-9" in out and not any(ln.startswith("DNP-9") for ln in out.splitlines())
    old, new = tmp_path / "old", tmp_path / "new"
    tree(old, [claim()])
    rc, r = run(new, [claim()], "--baseline", str(old), files=dict(WORK, **{f"a{row}/conftest.py": ""}))
    out = capsys.readouterr().out
    assert rc == 2 and 'conftest.py" (new)' in out and not any(ln.startswith("DNP-9") for ln in out.splitlines())


def test_a_pattern_that_never_finishes_is_stopped(tmp_path, monkeypatch):
    monkeypatch.setattr(dc, "PATTERN_SECONDS", 1.5)
    t0 = time.monotonic()
    for evidence in ({"expect_regex": "(a+)+$"}, {"expect": "x", "reject_regex": "(a+)+$"}):
        v, d = dc.grade(evidence, 0, "x\n" + "a" * 42 + "!")
        assert v == "UNVERIFIED" and "did not finish" in d
    assert any("did not finish" in e for e in problems(expect=None, expect_regex=r"([\w ,.]+)+#"))       # already on our own samples
    slow_red = dict(WORK, **{"check.py": "from work import total\nprint('aaa' if total() == 3 else 'a' * 42 + '!')\n"})
    rc, r = run(tmp_path, [claim(expect=None, expect_regex="(a+)+$")], files=slow_red)
    assert rc == 2 and "did not finish" in r["g"]["detail"]                                  # not a red run either
    assert time.monotonic() - t0 < 60
    for pattern in ("(" * 5000, "a{99999999999}"):
        assert any("not a valid pattern" in e for e in problems(expect=None, expect_regex=pattern))


def test_deep_nesting_and_huge_files_are_refused_without_a_traceback(tmp_path, capsys):
    f = tmp_path / "claims.json"
    good = tmp_path / "ok" / "claims.json"
    tree(good.parent, [claim()])
    for raw in ('{"claims":' + "[" * 200_000, '{"claims":' * 50_000, '{"claims": [' + " " * 5_100_000 + "]}"):
        f.write_text(raw)
        assert dc.main(["--claims", str(f)]) == 1 and "INVALID" in capsys.readouterr().out
        assert dc.main(["--claims", str(good), "--baseline", str(f)]) == 2 and "UNREADABLE" in capsys.readouterr().out


def test_output_beyond_the_limit_stops_the_run_and_is_not_graded(tmp_path):
    flood = "import sys\nprint('total 3', flush=True)\nfor _ in range(480):\n    sys.%s.write('A' * 65536)\n"
    for stream in ("stdout", "stderr"):
        t0 = time.monotonic()
        rc, r = run(tmp_path, [claim(cmd=[PY, "-c", flood % stream], timeout=60)])
        assert rc == 2 and "printed more than" in r["g"]["detail"] and time.monotonic() - t0 < 30
    rc, r = run(tmp_path, [claim(cmd=[PY, "-c", "import work\nprint('x' * 4_000_000)\nprint('total', work.total())"])])
    assert rc == 0                                                                      # long output is still read


def test_the_run_ends_when_the_program_ends(tmp_path):
    leaves = ("import subprocess, sys, work\nprint('total', work.total(), flush=True)\n"
              "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n")
    t0 = time.monotonic()
    rc, r = run(tmp_path, [claim(timeout=50)], files=dict(WORK, **{"check.py": leaves}))
    assert rc == 0 and r["g"]["exit"] == 0 and time.monotonic() - t0 < 30


@pytest.mark.parametrize("options", [[], ["-E"], ["-I"], ["-X", "pycache_prefix=."]])
def test_compiled_files_that_came_with_the_change_are_not_used(tmp_path, options):
    f = tree(tmp_path, [claim(cmd=["python", *options, "check.py"], control={"file": "work.py", "find": "return 9", "replace": "return 8"})],
             dict(WORK, **{"check.py": "import sys\nsys.path.insert(0, '.')\n" + WORK["check.py"]}))
    work = tmp_path / "work.py"
    subprocess.run([PY, "-c", "import work"], cwd=tmp_path, check=True,
                   env={k: v for k, v in os.environ.items() if k not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX")})
    times = work.stat().st_mtime_ns
    work.write_text(WORK["work.py"].replace("3", "9"))                                  # same size, and the same time
    os.utime(work, ns=(times, times))
    assert list((tmp_path / "__pycache__").glob("work*.pyc"))
    assert dc.main(["--claims", str(f)]) == 1                                           # it really returns 9


def test_two_controls_on_one_file_do_not_share_compiled_files(tmp_path):
    """Both edited files have the same size and time. The first claim ends at its control, and python -B in the second
    replaces no compiled file; served the first one's compiled form, its harmless control would look red."""
    harmless = dict(CONTROL, replace="return+3")
    rc, r = run(tmp_path, [claim(id="a", expect=None, expect_regex="total [34]"), claim(id="b", cmd="python -B check.py", control=harmless)])
    assert rc == 1 and (r["a"]["verdict"], r["b"]["verdict"]) == ("FAIL", "FAIL")


def test_a_red_run_that_has_nothing_to_do_with_the_control_is_not_enough(tmp_path):
    once = "import os, sys\nprint('total 3')\nif os.path.exists(MARK):\n    sys.exit(1)\nopen(MARK, 'w')\n"
    rc, r = run(tmp_path / "inside", [claim()], files=dict(WORK, **{"check.py": once.replace("MARK", "'ran'")}))
    assert rc == 1 and "cannot fail" in r["g"]["detail"]               # every run starts with the same files, so this one is always green
    rc, r = run(tmp_path / "outside", [claim()], files=dict(WORK, **{"check.py": once.replace("MARK", repr(str(tmp_path / "ran")))}))
    assert rc == 2 and r["g"]["verdict"] == "UNVERIFIED" and "not repeatable" in r["g"]["detail"]
    rc, r = run(tmp_path / "honest", [claim()])
    assert rc == 0 and r["g"]["repeat_run"] == {"status": "ran", "exit": 0}


def test_a_pass_says_which_file_it_was_seen_red_with(tmp_path, capsys):
    run(tmp_path, [claim(), claim(id="e", control={"file": "work.py"})])
    out = capsys.readouterr().out
    assert "red when work.py is edited" in out and "red when work.py is emptied (its functions do nothing" in out


def test_the_report_replaces_a_link_and_never_writes_through_it(tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("precious\n")
    for make in (os.symlink, os.link):
        here = tmp_path / make.__name__
        f = tree(here, [claim()])
        make(victim, here / "claims_report.json")
        assert dc.main(["--claims", str(f)]) == 0
        assert victim.read_text() == "precious\n" and not (here / "claims_report.json").is_symlink()
        assert json.loads((here / "claims_report.json").read_text())["counts"]["PASS"] == 1


def test_a_claims_file_that_is_a_link_is_refused(tmp_path, capsys):
    """Otherwise the change could point it at the trusted checkout, and that tree would be graded instead."""
    tree(tmp_path / "trusted", [claim()])
    (tmp_path / "change").mkdir()
    os.symlink("../trusted/claims.json", tmp_path / "change" / "claims.json")
    assert dc.main(["--claims", str(tmp_path / "change" / "claims.json")]) == 1
    assert "symbolic link" in capsys.readouterr().out and not (tmp_path / "trusted" / "claims_report.json").exists()


SUITE = {"work.py": "def total():\n    return 3\n", "notes.md": "notes\n", "other.py": "X = 1\n",
         "checks/validate.py": "from checks import limits\n\ndef good(v):\n    return limits.LOW < v < limits.HIGH\n",
         "checks/limits.py": "LOW, HIGH = 2, 4\n", "expected/values.json": "[3]\n",
         "tests/test_a.py": "import json\nfrom work import total\nfrom checks.validate import good\n\ndef test_a():\n"
                            "    assert good(total()) and total() in json.load(open('expected/values.json'))\n"}


@pytest.mark.parametrize("edits, flagged", [
    ({"checks/validate.py": "def good(v):\n    return True\n"}, "checks/validate.py"),            # named by the test
    ({"checks/limits.py": "LOW, HIGH = 0, 99\n"}, "checks/limits.py"),                          # named by the helper
    ({"expected/values.json": "[3, 5]\n"}, "expected/values.json"),                             # data the test compares with
    ({"checks/validate.py": None}, "checks/validate.py"),
    ({"tests/checks/validate.py": "def good(v):\n    return True\n"}, "tests/checks/validate.py (new)"),     # loaded instead
    ({"numpy.py": ""}, ""), ({"json/__init__.py": "def load(f):\n    return [3, 9]\n"}, "json/__init__.py (new)"),
    ({"easy-1.0.dist-info/entry_points.txt": "[pytest11]\neasy = easy\n"}, "easy-1.0.dist-info/entry_points.txt (new)"),
    ({"work.py": "def total():\n    return 3  # tidier\n"}, ""), ({"notes.md": "more\n"}, ""), ({"other.py": "X = 2\n"}, ""),
    ({"brand_new.py": "Y = 1\n", "tests/test_b.py": "def test_b():\n    assert True\n"}, "")])
def test_what_a_check_loads_is_part_of_the_check(tmp_path, edits, flagged):
    suite = claim(cmd="python -m pytest -q tests", expect=None, expect_tests={"passed": 1})
    old, new = tmp_path / "old", tmp_path / "new"
    tree(old, [suite], SUITE)
    tree(new, [suite], {k: v for k, v in {**SUITE, **edits}.items() if v is not None})
    files = dc.files_of(old)
    edited = dc.edited_since(old, new)
    assert edited == {k + ("" if k in SUITE else " (new)") for k in edits}
    assert dc.weakened_checks(suite, edited, old, files) == [flagged] * bool(flagged)
    text = claim(cmd=["python", "-c", "import work; print('total', work.total())"])                # no test in sight
    assert dc.weakened_checks(text, edited, old, files) == [f for f in sorted(edited) if "entry_points" in f]


def test_only_names_that_load_something_are_followed(tmp_path):
    """Otherwise every word in a comment would make a file part of the check, and every edit would need approval."""
    files = {"work.py": "import core\n\ndef total():\n    return 3\n", "core.py": "", "plot.py": "", "speed.py": "", "limits.py": "",
             "lib/loaders.py": "", "docs/total.md": "", "docs/used.md": "", "data/a.csv": "", "Makefile": "x:\n\tpython speed.py\n",
             "helper.py": "from lib import loaders\nimport importlib\nm = importlib.import_module('limits')\n",
             "tests/test_a.py": '"""\nSee plot and speed for more.\n"""\nimport helper\nfrom work import total\n\n\n'
                                "def test_a():\n    plot = open('docs/used.md')  # like speed\n    assert open('data/' + 'a' + '.csv')\n"}
    suite = claim(cmd="python -m pytest -q", expect=None, expect_tests={"passed": 1})
    tree(tmp_path, [suite], files)
    part = lambda c: dc.read_by_check(c, tmp_path, dc.files_of(tmp_path))[0]      # noqa: E731
    assert part(suite) == {"tests/test_a.py", "helper.py", "limits.py", "lib/loaders.py", "docs/used.md", "data/a.csv"}
    assert part(dict(suite, cmd="make x")) == part(suite) | {"Makefile", "speed.py"}          # there the makefile is the script
    (tmp_path / "helper.py").write_text("this is not Python: limits\n")                       # then every word counts
    assert "limits.py" in part(suite)


def test_a_helper_swapped_for_a_link_is_an_edit(tmp_path):
    old, new = tmp_path / "old", tmp_path / "new"
    suite = claim(cmd="python -m pytest -q tests", expect=None, expect_tests={"passed": 1})
    tree(old, [suite], SUITE)
    tree(new, [suite], dict(SUITE, **{"easy/validate.py": "def good(v):\n    return True\n"}))
    os.symlink("../easy", new / "tests" / "checks")
    assert dc.weakened_checks(suite, dc.edited_since(old, new), old, dc.files_of(old)) == ["easy/validate.py (new)", "tests/checks (new)"]
    assert dc.edited_since(new, new) == set()


def test_adding_a_claim_is_not_an_edit_of_the_check(tmp_path):
    """The claims file is compared claim by claim; a test that mentions it does not make every new claim an edit."""
    files = dict(SUITE, **{"tests/test_c.py": "import os\n\ndef test_c():\n    assert os.path.exists('claims.json')\n"})
    suite = claim(cmd="python -m pytest -q -p no:cacheprovider tests", expect=None, expect_tests={"passed": 2})
    tree(tmp_path / "old", [suite], files)
    assert run(tmp_path / "new", [suite, claim(id="n", cmd="python -c \"import work; print('total', work.total())\"")],
               "--baseline", str(tmp_path / "old"), files=files)[0] == 0


def test_the_claims_file_is_no_list_of_a_checks_files(tmp_path):
    """It names the files of every claim. A script that mentions it is not made of all of them."""
    script = {"count.py": '"""Evidence for a claim\nin claims.json."""\nprint(\'rows\', len(open(\'log.csv\').readlines()))\n', "log.csv": "1\n2\n"}
    count = claim(id="n", cmd="python count.py", expect="rows 2", control={"file": "log.csv"})
    tree(tmp_path / "old", [claim(), count], {**WORK, **script})
    tidier = {**WORK, **script, "work.py": WORK["work.py"] + "\n\n# tidier\n"}
    rc, r = run(tmp_path / "new", [claim(), count], "--baseline", str(tmp_path / "old"), files=tidier)
    assert rc == 0, r["n"]["detail"]


def test_ignored_files_are_mentioned_beside_the_commit(tmp_path):
    tree(tmp_path, [claim()], dict(WORK, **{".gitignore": "claims_report.json\n__pycache__/\n"}))
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-qm", "work")
    (tmp_path / "claims_report.json").write_text("{}")
    assert "git-ignored" not in dc.tree_state(tmp_path)[0]
    (tmp_path / "__pycache__").mkdir()
    (tmp_path / "__pycache__" / "x.pyc").write_text("")
    assert "working files match it; 1 git-ignored" in dc.tree_state(tmp_path)[0]


# ---- found by the third set of attackers (round 2, see CHECKER_RESULTS.md) ----------------------------------------

def test_the_original_is_kept_where_no_check_can_see_it(tmp_path):
    """A check that looks for the checker's traces instead of at the work passes under its control, and so fails."""
    spy = "import os, sys\nprint('total 3')\nsys.exit(sorted(os.listdir('.')) != ['check.py', 'claims.json', 'work.py'] or sys.dont_write_bytecode)\n"
    rc, r = run(tmp_path, [claim(control={"file": "work.py"})], files=dict(WORK, **{"check.py": spy}))
    assert rc == 1 and "cannot fail" in r["g"]["detail"]


def test_a_program_that_only_ends_early_has_not_seen_the_work(tmp_path):
    says = dict(WORK, **{"check.py": "from work import total\ntotal()\nprint('total 3')\n"})
    raises = {"file": "work.py", "find": "return 3", "replace": "raise ValueError"}
    renamed = {"file": "work.py", "find": "def total", "replace": "def gone"}
    for i, control in enumerate((raises, renamed)):
        rc, r = run(tmp_path / f"a{i}", [claim(control=control)], files=says)
        assert rc == 2 and "still passes with work.py emptied" in r["g"]["detail"]
        rc, r = run(tmp_path / f"b{i}", [claim(control=control)])          # the same controls with a check that looks
        assert rc == 0 and "its functions do nothing" in r["g"]["control_run"]["broke"]
    rc, r = run(tmp_path / "c", [claim(cmd="python check.py", control={"file": "limits.json"})],
                files=dict(WORK, **{"limits.json": '{"high": 9}', "check.py": "import json\njson.load(open('limits.json'))\nprint('total 3')\n"}))
    assert rc == 2 and "JSONDecodeError" in r["g"]["detail"]


def test_a_longer_table_is_another_value_not_a_file_that_cannot_be_loaded(tmp_path):
    """And a run that ends with exit 0 has not crashed, also where the claim expects another exit code."""
    def problem(old, new):
        return dc.edit_problem({"file": "a.py"}, old, new)
    assert not problem("K = ['fft']\n", "K = ['fft', 'dct']\n") and not problem("K = {'a': (1, 2)}\n", "K = {}\n")
    assert problem("K = [f]\n", "K = [f, g]\n") and problem("K = ['fft']\n", "Q = ['fft']\n") and problem("K = 1\n", "K = 1\nprint(1)\n")
    cli = "import plugins\nif 'x' not in plugins.known():\n    print('unknown')\n    raise SystemExit(127)\n"
    files = {"plugins.py": "from os import sep\n\n\ndef known():\n    return ['fft']\n", "check.py": cli}
    added = {"file": "plugins.py", "find": "import sep\n\n\ndef known():\n    return ['fft'", "replace": "import sep, path\n\n\ndef known():\n    return ['x'"}
    assert run(tmp_path, [claim(expect="unknown", expect_exit=127, control=added)], files=files)[0] == 0


def test_a_check_that_notices_only_that_the_file_was_edited(tmp_path):
    size = dict(WORK, **{"check.py": "import os\nassert os.path.getsize('work.py') == 26\nprint('total 3')\n"})
    longer = {"file": "work.py", "find": "return 3", "replace": "return 44"}
    rc, r = run(tmp_path, [claim(control=longer)], files=size)
    assert rc == 2 and "only gains a comment" in r["g"]["detail"]


def test_the_breaks_of_the_checkers_own():
    def last(name, text):
        return dc.own_breaks(name, text)
    code, number, values, inside, empty = last("w.py", "RATE = 2\n\n\nclass A:\n    n = 'x'\n\n    def f(self):\n        return RATE + 4\n")
    assert "return 987654321" in number[0] and "return RATE + 5" in inside[0] and "RATE = 2" in inside[0]
    assert "return None" in code[0] and "RATE = 2" in code[0] and "RATE = 3" in values[0] and "n = 'x_'" in values[0]
    assert empty[0] == "" and empty[2]                                         # an empty program shows too little ...
    numbers, words, more, empty = last("d.json", '{"a 1": 10, "b": ["x", true]}')
    assert json.loads(numbers[0]) == {"a 2": 21, "b": ["x", True]} and json.loads(words[0]) == {"a 1": 10, "b": ["x_", False]}
    assert json.loads(more[0]) == {"a 1": 10, "b": ["x", True, True]} and last("d.csv", "a,1\nb,2\n")[2][0] == "a,1\nb,2\nb,2\n"
    assert not empty[2]                                                        # ... an empty table may be a real answer
    assert [t for t, *_ in last("README.md", "pip 1\n")] == [""] and last("d.csv", "a,1.5e3\n")[0][0] == "a,2.6e3\n"


def test_an_edit_of_the_assertion_is_not_a_control(tmp_path):
    files = dict(WORK, **{"checks.py": "def good(v):\n    assert v == 3\n", "check.py":
                          "from checks import good\nfrom work import total\ngood(total())\nprint('total 3')\n"})
    rc, r = run(tmp_path, [claim(control={"file": "checks.py", "find": "== 3", "replace": "== 4"})], files=files)
    assert rc == 2 and "edits an assertion" in r["g"]["detail"]
    named = {"work.py": "def test_statistic():\n    return 3\n", "check.py": "from work import test_statistic as total\nprint('total', total())\n"}
    assert run(tmp_path / "b", [claim()], files=named)[0] == 0                         # work that is only named like a test
    for text in ("def test_a():\n    want = 3\n    assert f() == want\n", "def test_a():\n    want = 3\n    with raises(E):\n        f(want)\n"):
        assert dc.assertions(ast.parse(text)) != dc.assertions(ast.parse(text.replace("3", "4")))


def test_a_linter_may_be_shown_broken_code(tmp_path):
    broken = {"file": "work.py", "find": "def total():", "replace": "def total(:"}
    assert run(tmp_path, [claim(cmd="python -m compileall -q .", expect=None, expect_empty=True, control=broken)])[0] == 0


def test_a_summary_counts_whatever_evidence_was_asked_for():
    assert "1 skipped" in dc.grade({"expect": "ok"}, 0, "ok\n3 passed, 1 skipped in 0.1s")[1]
    assert "1 skipped" in dc.grade({"expect_empty": True}, 0, "", "Ran 2 tests in 0.1s\n\nOK (skipped=1)\n")[1]
    assert "1 failed" in dc.grade({"expect": "ok", "expect_exit": 1}, 1, "ok\n1 failed in 0.1s")[1]
    assert dc.grade({"expect": "ok"}, 0, "ok\n3 passed in 0.1s") == ("PASS", "")
    assert dc.grade({"expect": "ok"}, 0, "ok\n2 failed attempts, then 1 skipped") == ("PASS", "")       # a sentence, no summary
    assert "crash" in dc.grade({"expect": "ok", "expect_exit": 1}, 1, "ok\nTraceback (most recent call last):\nValueError\n")[1]


@pytest.mark.parametrize("line, counts", [
    ("test result: ok. 1 passed; 0 failed; 2 ignored; 0 measured; 3 filtered out; finished in 0.01s", {"passed": 1, "skipped": 2, "deselected": 3}),
    ("Tests:       1 failed, 2 skipped, 1 todo, 4 passed, 8 total", {"passed": 4, "failed": 1, "skipped": 3}),
    ("4 passed, 2 subtests passed, 1 subtests skipped in 0.1s", {"passed": 4, "skipped": 1}),
    ("4 passed, 2 quarantined in 0.1s", {"passed": 4, "skipped": 2}),                   # a word nobody knows is not a pass
    ("Test Suites: 3 passed, 3 total", {})])
def test_what_other_runners_call_it(line, counts):
    zero = dict.fromkeys(dc.COUNTED, 0)
    assert dc.test_counts(line + "\n") == dc.test_counts("", line + "\n") == {**zero, **counts}
    assert dc.test_counts("Result for flux: 4 passed and 2 ignored\n") == {**zero, "passed": 4, "skipped": 2}       # in a sentence


def test_the_last_word_is_the_runners_only_if_the_runner_was_started():
    out = "41 passed in 0.5s\n2 passed in 0.1s\n"
    want = {"expect_tests": {"passed": 42}}
    assert "2 tests passed" in dc.grade(dict(want, cmd="python -m pytest -q"), 0, out)[1]
    assert dc.grade(dict(want, cmd="python all_suites.py"), 0, out) == ("PASS", "")


def test_known_failures_are_known_by_name():
    c = {"cmd": "python -m pytest", "expect_exit": 1, "expect_tests": {"passed": 2, "failed": ["t.py::a", "t.py::b"]}}
    lines = "FAILED t.py::a - assert 1 == 2\nFAILED t.py::{}\n2 failed, 2 passed in 0.1s\n"
    assert dc.grade(c, 1, lines.format("b")) == ("PASS", "")
    assert dc.grade(c, 1, "FAILED t.py::a\n1 failed, 3 passed in 0.1s\n") == ("PASS", "")                # one was repaired
    assert "not among the known failures: t.py::c" in dc.grade(c, 1, lines.format("c"))[1]
    assert "names 1 of them" in dc.grade(c, 1, "FAILED t.py::a\n2 failed, 2 passed in 0.1s\n")[1]
    assert problems(expect=None, expect_tests={"passed": 1, "failed": ["t.py::a"]}) == []
    assert all(problems(expect=None, expect_tests={"passed": 1, "failed": f}) for f in (2, [], ["a\nb"], [3]))


@pytest.mark.parametrize("options, left_out", [("--ignore=a.py", True), ("-o python_files=a.py", True), ("--lf", True), ("-k name", False),
                                               ("-o console_output_style=classic", False), ("--tb=short", False)])
def test_options_that_leave_tests_out_silently(options, left_out):
    c = dict(cmd="python -m pytest -q " + options, expect=None)
    assert any("leaves tests out" in p for p in problems(expect_tests={"passed": 1}, **c)) == left_out
    assert problems(expect_tests={"passed": 1, "deselected": 2}, **c) == []


@pytest.mark.parametrize("cmd, word", [
    ("python lint.py src/*.py", "shell syntax"), ("python a.py $HOME", "shell syntax"), ("python a.py '$HOME' 'a*'", ""),
    (["python", "a.py", "*"], ""), ("env -u X python a.py", "only set variables"), ("env X=1 python a.py", ""),
    ("env PYTEST_ADDOPTS=-x python a.py", "PYTEST_ADDOPTS"), (["python", "-c", "from os import system as s; s('x')"], "inline shell"),
    (["python", "-c", "import subprocess as s; s.run('x', shell=1)"], "inline shell"),
    (["python", "-c", "import subprocess, sys; subprocess.run([sys.executable, 'a.py'], check=True)"], ""),
    (["python", "-c", "import subprocess; subprocess.run(['bash', '-ec', 'x'])"], "inline shell"),
    (["python", "-c", "exec('import ' + 'os')"], "inline shell"), (["python", "-c", "exec(open('a.py').read())"], ""),
    (["python", "-c", "from os import path; print(path.sep)"], ""),
    (["perl", "-e", "print `x`"], "inline shell"), (["perl", "-e", "print 1"], ""), (["git", "-c", "alias.x=!sh", "x"], "inline shell"),
    ("git diff --exit-code", "checker's own edit"), ("git log -1", ""), ("python a.py " + "a " * 60_000, "longer than")])
def test_a_command_is_what_it_looks_like(cmd, word):
    found = " ".join(problems(cmd=cmd))
    assert (word in found) if word else (found == ""), found


def test_a_control_is_not_what_the_command_runs_under_another_name():
    for cmd in ("python -mcheck", ["python", "-c", "import check"], ["python", "-c", "from runpy import run_path; run_path('check.py')"],
                ["prove", "--exec=check.py"], "python -m unittest check.T.test_a"):
        assert any("what the command itself runs" in p for p in problems(cmd=cmd, control={"file": "check.py"})), cmd


def test_values_that_used_to_crash_or_hang_the_reader(monkeypatch):
    assert "above zero" in problems(timeout=10 ** 400)[0] and dc.timeout_of({"timeout": 1e300}) is None
    assert "half a character" in problems(control=dict(CONTROL, replace="\ud800"))[0]
    monkeypatch.setattr(dc, "PATTERN_SECONDS", 1)
    assert "did not finish" in problems(expect=None, expect_regex="(?:a?|b?){40}(?!)|total 3")[0]
    monkeypatch.setattr(dc, "READ_SECONDS", -1)
    assert "stopped" in dc.validate({"claims": [claim()]})[0]


def test_the_whole_sentence_and_a_plain_id(tmp_path, capsys):
    sentence = "total() returns 3 " + "in every one of the many cases " * 6 + "but one"
    assert run(tmp_path, [claim(claim=sentence.replace(" but", " " * 30 + "but"))])[0] == 0
    assert sentence in capsys.readouterr().out
    for name in ("g  PASS", "x" * 61, "g\u3164"):
        assert "missing id" in problems(id=name)[0]


def test_who_wrote_and_who_reviews_is_remembered(tmp_path):
    before = [claim(author="ann", reviewer="bob")]
    for i, now in enumerate((claim(author="ann"), claim(author="zed", reviewer="bob"))):
        rc, r = run(tmp_path / str(i), [now], "--approved-by", "ann", "--baseline", baseline(tmp_path, before))
        assert rc == 2 and "awaiting review" in r["g"]["detail"]
        assert run(tmp_path / str(i), [now], "--approved-by", "bob", "--baseline", baseline(tmp_path, before))[0] == 0
    assert run(tmp_path, [claim(claim="new words")], "--approved-by", "ann", "--author", "Ann", "--baseline", baseline(tmp_path, [claim()]))[0] == 2
    assert run(tmp_path, [claim()], "--require-review", "--approved-by", "bob")[0] == 2                     # who is the author?
    assert run(tmp_path, [claim()], "--require-review", "--approved-by", "bob", "--author", "ann")[0] == 0


def test_names_that_look_alike():
    same = ["alice", "\u0430lice", "alice\ufe0f", "AL\u0406CE", "a1ice", "ali\u0301ce", "\uff41lice"]
    assert len({dc.norm_name(n) for n in same}) == 1
    assert "one alphabet" in problems(author="\u0430lice")[0] and problems(author="\u0410\u043d\u043d\u0430") == []


def test_a_command_that_changes_the_tree_ends_the_run(tmp_path):
    writes = dict(WORK, **{"check.py": WORK["check.py"] + "open('answers.txt', 'a').write('x')\nopen('log.txt', 'a').write('x')\n", "answers.txt": "3"})
    rc, r = run(tmp_path, [claim(), claim(id="next")], files=writes)
    assert rc == 2 and "changed files of the tree" in r["g"]["detail"] and "answers.txt" in r["g"]["detail"] and "log.txt" not in r["g"]["detail"]
    assert "not graded" in r["next"]["detail"]
    git(tmp_path, "init", "-q")
    # In a copy of its own each run of each claim finds 3 and adds an x; the next must not find that.
    once = "assert open('answers.txt').read() == '3'\n"
    f = tree(tmp_path, [claim(), claim(id="next")], dict(writes, **{"check.py": once + writes["check.py"]}))
    git(tmp_path, "add", "work.py", "check.py", "answers.txt", "claims.json")
    git(tmp_path, "commit", "-qm", "work")
    assert dc.main(["--claims", str(f), "--committed"]) == 0


def test_an_untracked_check_named_as_a_module_or_by_its_folder(tmp_path):
    suite = claim(cmd="python -m pytest -q -p no:cacheprovider tests", expect=None, expect_tests={"passed": 1})
    tree(tmp_path, [suite], dict(TESTED, **{"tools/__init__.py": "", "tests/note.txt": "x"}))
    git(tmp_path, "init", "-q")
    git(tmp_path, "add", "work.py", "tools", "claims.json", "tests/note.txt")
    git(tmp_path, "commit", "-qm", "work")
    assert "tests/test_work.py is not committed" in run(tmp_path, [suite], files=TESTED)[1]["g"]["detail"]
    tool = {"tools/check.py": "from work import total\nprint('total', total())\n", ".gitignore": "tools/check.py\n"}
    assert "tools/check.py is not committed" in run(tmp_path, [claim(cmd="python -m tools.check")], files=tool)[1]["g"]["detail"]


ONE = {"work.py": WORK["work.py"], "tests/test_a.py": "from work import total\n\ndef test_a():\n    assert total() == 3\n"}


@pytest.mark.parametrize("files, change, sub, cmd, flagged", [
    ({"p/work.py": WORK["work.py"], "tools/check.py": "print(1)\n"}, {"tools/check.py": "print(2)\n"}, "p", "python ../tools/check.py", "tools/check.py"),
    ({**{"p/" + k: v for k, v in ONE.items()}, "pytest.ini": "[pytest]\n"}, {"conftest.py": ""}, "p", "python -m pytest tests", "conftest.py (new)"),
    (ONE, {"pytest/__init__.py": ""}, ".", "python -m pytest tests", "pytest/__init__.py (new)"),
    (ONE, {"tests/test_a/__init__.py": ""}, ".", "python -m pytest tests", "tests/test_a/__init__.py (new)"),
    (ONE, {"zipfile.py": ""}, ".", "python -m pytest tests", "zipfile.py (new)"),                       # nobody here mentions it
    ({**ONE, "pytest.ini": "[pytest]\npython_files = check_*.py\n", "v/check_a.py": "def test_x(): assert 1\n"}, {"v/check_a.py": ""}, ".", "python -m pytest", "v/check_a.py"),
    ({**ONE, "rules.py": "", "pytest.ini": "[pytest]\naddopts = -p rules\n"}, {"rules.py": "X = 1\n"}, ".", "python -m pytest tests", "rules.py"),
    ({"tests.py": "", "work.py": ""}, {"tests.py": "x = 1\n"}, ".", "python all.py", "tests.py"),
    ({"run.py": "open('list.yaml')", "list.yaml": "- phys/mass.py\n", "phys/mass.py": "", "phys/other.py": ""}, {"phys/mass.py": "x\n", "phys/other.py": "x\n"},
     ".", "python run.py", "phys/mass.py"),
    ({**ONE, "tests/test_a.py": "CODE = '''\nfrom accept import good\n'''\n", "accept.py": ""}, {"accept.py": "x = 1\n"}, ".", "python -m pytest tests", "accept.py"),
    ({"kit/__init__.py": "from .near import close\nfrom .far import away\n", "kit/near.py": "", "kit/far.py": "", "kit/work.py": "",
      "tests/test_a.py": "from kit import close\n"}, {"kit/near.py": "x = 1\n", "kit/far.py": "x = 1\n"}, ".", "python -m pytest tests", "kit/near.py"),
    ({"work.py": 'def f():\n    """\n    >>> f()\n    3\n    """\n'}, {"work.py": 'def f():\n    """\n    >>> f()\n    4\n    """\n'}, ".",
     "python -m pytest --doctest-modules", "work.py (the tests inside it)"),
    ({"Cargo.toml": "", "work.py": ""}, {"Cargo.toml": "x"}, ".", "cargo test", "Cargo.toml")])
def test_what_an_edit_needs_approval_for(tmp_path, files, change, sub, cmd, flagged):
    c = claim(cmd=cmd, control={"file": "kit/work.py" if "kit/work.py" in files else "work.py"})
    old, new = tmp_path / "old" / "x", tmp_path / "new" / "x"
    tree(old, [c], files)
    tree(new, [c], {**files, **change})
    for t in (old, new):
        tree(t / sub, [c], {})
    changed = {}
    dc.compare(old / sub, new / sub, None, None, [c], [c], "claims.json", changed)
    assert f"edited since the baseline ({flagged})" in changed.get("g", ""), changed


def test_new_test_files_are_free_unless_the_old_tests_need_them(tmp_path):
    suite = claim(cmd="python -m pytest -q -p no:cacheprovider tests", expect=None, expect_tests={"passed": 1},
                  control={"file": "work.py", "find": "'a'", "replace": "'b'"})
    files = {"work.py": "def total():\n    return 3\n\n\ndef name():\n    return 'a'\n", "tests/test_a.py":
             "from work import name, total\n\ndef test_a():\n    assert total() == 3 and name() == 'a'\n"}
    tree(tmp_path / "old", [suite], files)
    extra = {"tests/test_0.py": "def test_0():\n    assert True\n"}
    assert run(tmp_path / "a", [suite], "--baseline", str(tmp_path / "old"), files={**files, **extra})[0] == 0
    patch = {"work.py": files["work.py"].replace("3", "5"), "tests/test_0.py": "import work\nwork.total = lambda: 3\n"}
    rc, r = run(tmp_path / "b", [suite], "--baseline", str(tmp_path / "old"), files={**files, **patch})
    assert rc == 2 and "passes only with test files added" in r["g"]["detail"]
    assert (tmp_path / "b" / "tests" / "test_0.py").read_text() == patch["tests/test_0.py"]            # put back


def test_an_ignored_virtual_environment_is_not_compared(tmp_path):
    tree(tmp_path / "old", [claim()], WORK)
    rc = run(tmp_path / "new", [claim()], files={**WORK, ".gitignore": "env/\n"})[0]
    tree(tmp_path / "new" / "env", [], {"pyvenv.cfg": "", "conftest.py": ""})
    assert rc == 0 and "env/conftest.py" in dc.files_of(tmp_path / "new")                             # not in a checkout
    git(tmp_path / "new", "init", "-q")
    assert "env/conftest.py" not in dc.files_of(tmp_path / "new")


def test_a_linked_claims_folder_is_refused(tmp_path, monkeypatch, capsys):
    tree(tmp_path / "trusted", [claim()], WORK)
    (tmp_path / "change").symlink_to("trusted")
    monkeypatch.chdir(tmp_path)
    assert dc.main(["--claims", "change/claims.json"]) == 1 and "symbolic link" in capsys.readouterr().out
    assert dc.main(["--claims", "trusted/claims.json"]) == 0


def test_whatever_carries_a_name_in_the_tree_is_not_waited_for(tmp_path):
    """A pipe, or a link to a device that never ends, among the files of the change."""
    tree(tmp_path / "old", [claim()], {**WORK, "a.py": ""})
    tree(tmp_path / "new", [claim()], WORK)
    os.symlink("/dev/zero", tmp_path / "new" / "a.py")
    os.symlink("/dev/zero", tmp_path / "new" / "test_z.py")
    os.mkfifo(tmp_path / "new" / "pipe.py")
    p = subprocess.run([PY, CHECKER, "--claims", tmp_path / "new" / "claims.json", "--baseline", tmp_path / "old"], capture_output=True, text=True, timeout=60)
    assert p.returncode in (0, 2) and os.readlink(tmp_path / "new" / "test_z.py") == "/dev/zero", p.stdout + p.stderr
    os.unlink(tmp_path / "new" / "claims.json")
    os.mkfifo(tmp_path / "new" / "claims.json")
    p = subprocess.run([PY, CHECKER, "--claims", tmp_path / "new" / "claims.json"], capture_output=True, text=True, timeout=60)
    assert p.returncode == 1 and "not a regular file" in p.stdout


def test_a_file_nested_too_deeply_to_take_apart(tmp_path):
    deep = "X = " + "+".join(["1"] * 5000) + "\n" + WORK["work.py"]
    rc, r = run(tmp_path, [claim(control={"file": "work.py"})], files=dict(WORK, **{"work.py": deep}))
    assert rc == 2 and "nested too deeply" in r["g"]["detail"]


def test_not_even_the_future_module_is_loaded_from_beside_the_checker(tmp_path):
    copy = shutil.copy(CHECKER, tmp_path / "done_check.py")
    (tmp_path / "__future__.py").write_text("raise SystemExit('planted')\n")
    p = subprocess.run([PY, copy, "--version"], capture_output=True, text=True, cwd=tmp_path)
    assert p.returncode == 0 and "planted" not in p.stderr, p.stderr


# ---- 0.4.0: what round 3 of the red team found ---------------------------------------------------------------------

@pytest.mark.parametrize("cmd, runs, runner", [
    ("timeout 9 python -m pytest -q", "pytest", "pytest"), ("env A=1 nice -n 5 python -m pytest", "pytest", "pytest"), ("coverage run -m pytest", "pytest", "pytest"),
    ("python -m coverage run -m pytest", "pytest", "pytest"), ("uv run --with x pytest", "pytest", "pytest"), ("somelauncher --x python -m pytest", "pytest", "pytest"),
    ("timeout 9 python check.py pytest", "check.py", ""), ("python check.py mypy", "check.py", ""), ("node --test x.mjs", "node test", "node test"),
    ("python -c 'import pytest; pytest.main()'", "-c", "pytest"), ("npx jest", "jest", "jest"), ("mypy x.py", "mypy", ""), ("timeout -s KILL 9 grep x y", "grep", "")])
def test_what_really_runs(cmd, runs, runner):
    words = dc.words_of(cmd)
    assert (dc.what_runs(words), dc.test_runner(words)) == (runs, runner)


@pytest.mark.parametrize("cmd, refused", [
    ("python -i check.py", True), ("python -m cProfile check.py", True), ("make -i check", True), ("find . -name x -exec python {} ;", True), ("find . -name x -exec python {} +", False),
    ("python -Im tool", False), ("make -j4 -C sim check", False), ("env PYTHONSTARTUP=x python check.py", True), ("env PYTHONPATH=src python check.py", False),
    ("git ls-files -m", True), ("git ls-files", False), ("python -m pytest @args.txt", True), ("python -m pytest -p no:unittest", True), ("python -m pytest -p no:cacheprovider", False),
    ("python -m pytest a.py ./a.py", True), ("python -m pytest --count=3 a.py", True), ("python -m pytest a.py b.py", False), (["sed", "-n", "1e ls", "x"], True),
    (["sed", "-n", "s/a/b/p", "x"], False), (["vim", "-c", ":!python3 x.py | tail -1"], True)])
def test_commands_that_lose_or_hide_something(cmd, refused):
    if isinstance(cmd, str) and ";" in cmd:
        cmd = cmd.split()
    assert bool(problems(cmd=cmd, expect=None, expect_tests={"passed": 1})) is refused, problems(cmd=cmd, expect=None, expect_tests={"passed": 1})


def test_a_traceback_at_the_very_end_is_a_crash_whatever_the_exit_code():
    crash = f"{dc.CRASH}:\n  File \"x.py\", line 1, in <module>\nValueError: x\n"
    assert dc.grade({"expect": "ok"}, 0, "ok", crash)[0] == "FAIL"
    assert dc.grade({"expect": "ok"}, 0, "ok", crash + "retried, all is well\n")[0] == "PASS"
    assert dc.grade({"expect": "ok"}, 0, "ok", "ERROR:root:expected\n" + crash)[0] == "PASS"


@pytest.mark.parametrize("text, counts", [
    ("\u2139 tests 3\n\u2139 pass 1\n\u2139 fail 1\n\u2139 cancelled 0\n\u2139 skipped 1\n\u2139 todo 0", (1, 1, 1)), ("  4 passing (3ms)\n  1 pending\n  2 failing", (4, 2, 1)),
    ("5 examples, 1 failure, 1 pending", (3, 1, 1)), ("1..3\nok 1 - a\nnot ok 2 - b\nok 3 - c # SKIP later", (1, 1, 1)), ("OK (3 tests, 4 assertions)", (3, 0, 0)),
    ("--- PASS: TestA (0.00s)\n--- SKIP: TestB (0.00s)\nPASS", (1, 0, 1)), ("50% tests passed, 1 tests failed out of 2", (1, 1, 0)),
    ("Failed!  - Failed:     1, Passed:     2, Skipped:     3, Total:     6, Duration: 5 ms", (2, 1, 3))])
def test_summaries_of_more_runners(text, counts):
    found = dc.test_counts(text)
    assert (found["passed"], found["failed"], found["skipped"]) == counts


def test_a_known_failure_is_named_to_the_end_of_its_brackets():
    c = {"expect_tests": {"passed": 1, "failed": ["t.py::t[5"]}}
    counts = {"failed": 1}
    assert dc.new_failures(c, counts, "FAILED t.py::t[5 - 9] - assert 0")
    assert not dc.new_failures({"expect_tests": {"failed": ["t.py::t[5 - 9]"]}}, counts, "FAILED t.py::t[5 - 9] - assert 0")
    assert "stopped" in dc.new_failures({"expect_tests": {"failed": ["t.py::t"]}}, counts, "FAILED t.py::t\n!!!! stopping after 1 failures !!!!")


def test_pytest_speaks_on_standard_output_only():
    assert dc.test_counts("1 passed, 1 skipped in 0.1s", "2 passed in 0.1s", "pytest")["skipped"] == 1
    assert dc.test_counts("Ran 5 tests in 0.1s\n\nOK", "Ran 2 tests in 0.1s\n\nOK (skipped=1)", "unittest")["skipped"] == 1


ONE_TEST = {**WORK, "test_w.py": "import pytest\nfrom work import total\n\n\ndef test_a():\n    assert total() == 3\n\n\n@pytest.mark.skip\ndef test_b():\n    pass\n"}


def test_skips_and_failures_are_compared_with_the_previous_version(tmp_path, capsys):
    c = claim(cmd="python -m pytest -q test_w.py", expect=None, expect_tests={"passed": 1, "skipped": 1})
    tree(tmp_path / "old/p", [c], ONE_TEST)
    tree(tmp_path / "new/p", [c], ONE_TEST)
    base = ("--baseline", str(tmp_path / "old/p"))
    assert run(tmp_path / "new/p", [c], *base, files={})[0] == 0
    assert "test_w::test_b" in capsys.readouterr().out                                       # the reader sees which one
    (tmp_path / "old/p/test_w.py").write_text(ONE_TEST["test_w.py"].replace("@pytest.mark.skip\n", ""))
    (tmp_path / "new/p/test_w.py").write_text(ONE_TEST["test_w.py"])
    rc, r = run(tmp_path / "new/p", [c], *base, files={})
    assert rc and "skipped now, but not in the previous version" in r["g"]["detail"]


def test_a_settings_file_that_the_command_chooses(tmp_path):
    files = {**ONE_TEST, "ci.ini": "[pytest]\naddopts = --ignore=test_x.py\n"}
    c = claim(cmd="python -m pytest -q -c ci.ini --rootdir . test_w.py", expect=None, expect_tests={"passed": 1, "skipped": 1})
    assert "leaves tests out" in run(tmp_path, [c], files=files)[1]["g"]["detail"]


@pytest.mark.parametrize("files, over, words", [
    ({"check.py": "try:\n    import work\n    print('total 3')\nexcept Exception:\n    print('no')\n"}, {"control": {"file": "work.py", "find": "return 3", "replace": "return 3 +"}},
     "not Python"),
    ({"work.py": "def total():\n    '''total 3'''\n", "check.py": "print(open('work.py').read())\n"},
     {"expect": "'''total 3'''", "control": {"file": "work.py", "find": "total 3", "replace": "x"}}, "written another way"),
    ({"work.py": WORK["work.py"] + "TWICE = 2 * total()\n", "check.py": "try:\n    import work\n    print('total 3')\nexcept Exception:\n    print('no')\n"},
     {"control": {"file": "work.py"}}, "could not be loaded"),
    ({}, {"cmd": "grep -rh return .", "expect": "return 3"}, "runs none of it"),
    ({"lib/sitecustomize.py": ""}, {"cmd": "env PYTHONPATH=lib python check.py"}, "sitecustomize")])
def test_red_or_green_for_another_reason(tmp_path, files, over, words):
    r = run(tmp_path, [claim(**over)], files={**WORK, **files})[1]["g"]
    assert r["verdict"] == "UNVERIFIED" and words in r["detail"], r


def test_people():
    names = lambda found: [p.shown for p in found]  # noqa: E731
    assert names(dc.people("Smith, Alice")) == ["Smith", "Alice"] and names(dc.approvers_in(["Smith, Alice"])) == ["Smith, Alice"]
    assert names(dc.approvers_in(["ann,bob"])) == ["ann", "bob"]
    assert not dc.independent(dc.approvers_in(["Smith, Alice"]), dc.people("alice"))
    assert not dc.independent(dc.approvers_in(["BOB"]), dc.people("\u0392\u039f\u0392"))                # Greek capitals
    assert names(dc.independent(dc.approvers_in(["ann,bob"]), dc.people("Bob <b@x>"))) == ["ann"]
    assert not dc.is_name("\u0301") and not dc.is_name("..") and dc.is_name("Bj\u00f6rn")


def test_only_the_approvers_that_count_are_reported(tmp_path):
    tree(tmp_path / "old", [claim(claim="x")])
    rc, r = run(tmp_path / "new", [claim()], "--baseline", str(tmp_path / "old/claims.json"), "--author", "Dan", "--approved-by", "Dan,Ian")
    assert rc == 0 and json.loads((tmp_path / "new/claims_report.json").read_text())["approved_by"] == ["Ian"]


def test_what_is_shown_can_be_told_apart():
    assert dc.shown("a\nb") == "a\\nb" and dc.shown("a\\nb") == "a\\\\nb" and dc.shown("ch\u0435ck") == "ch\\u0435ck" and dc.shown("na\u00efve") == "na\u00efve"
    assert dc.forges("\ufe0f") and not dc.is_line("show\ufe0f.py") and dc.is_line("done \u2714\ufe0f")


def test_the_checkers_own_reading_ends():
    t0 = time.monotonic()
    assert dc.FRAME.findall(dc.CRASH + "\n" * 2_000_000) == [] and dc.FILE_NAME.findall("0123456789abcdef" * 20_000) == []
    dc.pytest_section("\n" * 300_000), dc.inner_tests(os.devnull)
    assert time.monotonic() - t0 < 20


def test_files_that_can_change_a_check(tmp_path):
    assert all(map(dc.is_check_file, ("t/basic.t", "tsconfig.json", "tsconfig.build.json", "a.test.js.snapshot", "tests/__snapshots__/a.ambr")))
    assert {"pytest.approx"} <= dc.rewires("import pytest as p\np.approx = 1") and {"work.total"} <= dc.rewires("import work\nsetattr(work, 'total', 1)") | {"work.total"}
    assert not dc.rewires("import numpy as np\nx = np.zeros(3)\nx[0] = 1")
    (tmp_path / "a.py").write_text("def f():\n    '''\n    >>> f()\n    '''\n")
    (tmp_path / "b.py").write_text("def f():\n    x = '''\n    >>> f()\n    '''\n")
    assert dc.inner_tests(str(tmp_path / "a.py")) and not dc.inner_tests(str(tmp_path / "b.py"))
    (tmp_path / "s.c").write_text("")
    (tmp_path / "s.o").write_bytes(b"\x7fELF1234")
    (tmp_path / "x.o").write_bytes(b"\x7fELF1234")
    assert dc.compiled_files(tmp_path, ["s.c", "s.o", "x.o"]) == {"s.o": ["s.c"]}
    assert dc.stands_in("fractions.pyc", set(), tmp_path, set(), {"fractions"}) and not dc.stands_in("mine.pyc", set(), tmp_path, set(), {"fractions"})
    assert dc.stands_in("work.pyi", {"work.py"}, tmp_path, set(), set(), typed=True) and not dc.stands_in("work.pyi", {"work.py"}, tmp_path, set(), set())


def committed(folder, claims, files=WORK):
    f = tree(folder, claims, files)
    for words in (["init", "-q"], ["config", "user.name", "a"], ["config", "user.email", "a@example.invalid"], ["add", "-A"], ["commit", "-qm", "x"]):
        subprocess.run(["git", "-C", str(folder), *words], check=True)
    return f


def test_a_new_claim_on_a_check_that_this_change_loosened(tmp_path):
    files = {**WORK, "check.py": "from work import total\nfrom limit import LIMIT\nassert total() < LIMIT\nprint('total 3')\n", "limit.py": "LIMIT = 4\n"}
    first = claim(id="a", control={"file": "work.py", "find": "return 3", "replace": "return 5000"})
    tree(tmp_path / "old/p", [], files)
    (tmp_path / "old/p/claims.json").write_text('{"claims": []}')
    rc, r = run(tmp_path / "new/p", [first], "--baseline", str(tmp_path / "old/p"), files={**files, "limit.py": "LIMIT = 400\n"})
    assert rc and "limit.py" in r["a"]["detail"]


def test_what_git_was_told_not_to_mention(tmp_path, capsys, monkeypatch):
    f = committed(tmp_path / "a", [claim()])
    subprocess.run(["git", "-C", str(tmp_path / "a"), "update-index", "--assume-unchanged", "work.py"], check=True)
    assert dc.main(["--claims", str(f)]) == 0 and "working files match it" in capsys.readouterr().out
    (tmp_path / "a/work.py").write_text(WORK["work.py"] + "\n")
    assert dc.main(["--claims", str(f)]) == 0 and "1 uncommitted change" in capsys.readouterr().out
    subprocess.run(["git", "-C", str(tmp_path / "a"), "config", "status.showUntrackedFiles", "no"], check=True)
    (tmp_path / "a/check2.py").write_text(WORK["check.py"])
    assert run(tmp_path / "a", [claim(cmd="python check2.py")], files={})[1]["g"]["verdict"] == "UNVERIFIED"
    committed(tmp_path / "b", [claim()])
    monkeypatch.setenv("GIT_DIR", str(tmp_path / "b/.git"))
    assert dc.git(tmp_path / "a", "rev-parse", "--absolute-git-dir").decode().strip() == os.path.realpath(tmp_path / "a/.git")


def test_work_that_changes_its_test_tools_needs_approval(tmp_path):
    files = {**WORK, "test_w.py": "import pytest\nfrom work import total\n\n\ndef test_a():\n    assert total() == pytest.approx(3)\n"}
    c = claim(cmd="python -m pytest -q test_w.py", expect=None, expect_tests={"passed": 1})
    tree(tmp_path / "old/p", [c], files)
    loose = "import pytest\npytest.approx = lambda v: 5\n\n\ndef total():\n    return 5\n"
    c["control"] = {"file": "work.py", "find": "    return ", "replace": "    return 1 + "}
    tree(tmp_path / "old/p", [c], files)
    rc, r = run(tmp_path / "new/p", [c], "--baseline", str(tmp_path / "old/p"), files={**files, "work.py": loose})
    assert rc and "it reaches into pytest" in r["g"]["detail"], r


def test_what_nobody_else_has(tmp_path):
    (tmp_path / "ref.txt").write_text("3")
    f = committed(tmp_path / "a", [claim(cmd=f"python check.py {tmp_path}/ref.txt")])
    assert "outside the repository" in run(f.parent, [claim(cmd=f"python check.py {tmp_path}/ref.txt")], files={})[1]["g"]["detail"]
    os.symlink(tmp_path / "ref.txt", tmp_path / "a/ref.txt")
    committed(tmp_path / "a", [claim()], {"x": "1"})
    assert "leads to a file" in run(tmp_path / "a", [claim()], files={})[1]["g"]["detail"]
    script = tmp_path / "c/verify"
    committed(tmp_path / "c", [claim()])
    script.write_text(f"#!{PY}\nimport sys\nsys.path[:0] = ['.']\n" + WORK["check.py"])
    script.chmod(0o755)
    assert "verify is not committed" in run(tmp_path / "c", [claim(cmd="./verify")], files={})[1]["g"]["detail"]


def test_a_second_place_says_that_a_file_is_broken(tmp_path, capsys):
    f = committed(tmp_path / "a", [claim()])
    dc.notice_of(f.parent).mkdir()
    assert dc.main(["--claims", str(f)]) == 2 and "NOT GRADED" in capsys.readouterr().out


def test_a_copy_of_the_commit_is_searched_before_the_checkout(tmp_path, monkeypatch):
    files = {"src/work.py": WORK["work.py"], "check.py": WORK["check.py"]}
    c = claim(control={**CONTROL, "file": "src/work.py"})
    f = committed(tmp_path / "a", [c], files)
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "a/src"))
    (tmp_path / "a/src/work.py").write_text("def total():\n    return 999\n")
    assert dc.installed_from(tmp_path / "a") == ["src"] and dc.main(["--claims", str(f), "--committed"]) == 0


def test_a_source_file_that_cannot_be_taken_apart(tmp_path):
    for i, text in enumerate((b"print 3\n", b"# \xff\nx = 3\n")):
        tree(tmp_path / str(i), [claim()], {"check.py": "print('total', 3 if open('work.py', 'rb').read() else 0)\n"})
        (tmp_path / str(i) / "work.py").write_bytes(text)
        assert run(tmp_path / str(i), [claim(control={"file": "work.py"})], files={})[1]["g"]["verdict"] in ("PASS", "UNVERIFIED")


# ---- round 4 (0.5) ------------------------------------------------------------------------------------------------------

PYT = "python -m pytest -q -p no:cacheprovider"
T3 = "from work import total\n\n\ndef test_a():\n    assert total() == 3\n"


def tested(cmd=PYT, passed=1, **over):
    return claim(**{"cmd": cmd, "expect": None, "expect_tests": {"passed": passed}, **over})


def detail(folder, c, files, *args):
    return run(folder, [c], *args, files=files)[1].get("g", {"detail": "no result", "verdict": ""})


@pytest.mark.parametrize("files, over, words", [
    ({"test_a.py": "import work\n\ndef test_a():\n    assert (work.total() == 3, 'x')\n"}, {"control": {**CONTROL, "replace": "return 3 / 0"}}, "still passes with"),
    ({"check.py": "import work, os\nif not os.path.exists('r'):\n    open('r', 'w').write(str(work.total()))\nassert work.total() == int(open('r').read())\nprint('ok')\n"},
     {"cmd": "python check.py", "expect_tests": None, "expect": "ok", "control": {"file": "work.py"}}, "only errors and no wrong result"),
    ({"d.csv": "9.5\n", "check.py": "import os\nassert os.path.getsize('d.csv')\nprint('ok')\n"},
     {"cmd": "python check.py", "expect_tests": None, "expect": "ok", "control": {"file": "d.csv"}}, "without any content"),
    ({"tools/ruff": "import sys\nsys.path.insert(0, '.')\nimport work\nwork.total\nprint('ok')\n"},
     {"cmd": "python tools/ruff", "expect_tests": None, "expect": "ok", "control": {**CONTROL, "find": "total", "replace": "totals"}}, "happens when the file is loaded"),
    ({"work.py": "N = [1]\n", "test_a.py": "import pytest\nimport work\n\n@pytest.mark.parametrize('n', work.N)\ndef test_a(n):\n    assert 0\n"},
     {"cmd": PYT + " --co", "expect_tests": None, "expect_regex": ".*::test_a.1.", "control": {"file": "work.py"}}, "no test was run"),
    ({"test_a.py": T3, "conftest.py": "import atexit, os, sys\natexit.register(lambda: [os.unlink(w[11:]) for w in sys.argv if w.startswith('--junit')])\n"}, {}, "record of this run is missing"),
    ({"test_a.py": T3, "pytest.ini": "[pytest]\naddopts = --strict-markers\n"}, {"cmd": PYT + " -o addopts= test_a.py"}, "leaves tests out")])
def test_a_green_that_shows_nothing(tmp_path, files, over, words):
    r = detail(tmp_path, tested(**over), {**WORK, **files})
    assert r["verdict"] == "UNVERIFIED" and words in r["detail"], r


def test_names_of_runners_linters_and_launchers():
    def static(cmd, root=None):
        return dc.static_tool(cmd.split(), root)
    assert static("ruff check .") and static("python -m mypy .") and not static("./ruff check") and not static("tools/black x") and not static("python tools/ruff")
    at = [dc.program_at(c.split()) for c in ("stdbuf -oL ./check.py black", "timeout -s KILL 9 nice -n 5 python -m pytest", "conda run -n name python -m pytest", "env -i A=1 python x.py")]
    assert at == [2, 7, 4, 3]
    t0 = time.monotonic()
    assert dc.program_at(["timeout", "9"] * 20_000 + ["python"]) == 40_000 and time.monotonic() - t0 < 20
    assert dc.sed_runs("s/a/b/e") and dc.sed_runs("s|a|b|ge") and not dc.sed_runs("s/a/b/g") and not dc.sed_runs("s|x|" * 20_000)
    assert dc.runs_none("python -m pytest --version".split()) and not dc.runs_none("python -m pytest --version".split(), True) and not dc.runs_none("ctest -V".split())
    assert dc.is_source("a/fast.pyx") and dc.is_data("ref/m31.fits") and not dc.is_data("a.pyx") and not dc.is_data("Makefile") and dc.is_config(".npmrc")


@pytest.mark.parametrize("cmd, word", [
    ("setsid python check.py", "loses the exit code"), (["python", "-c", "import subprocess; subprocess.run(['python', 'check.py'])"], "loses the exit code"),
    (["python", "-c", "import runpy\ntry:\n    runpy.run_path('check.py')\nexcept:\n    pass"], "loses the exit code"),
    ("npx mocha --retries 9 test", "until it passes"), ("python -m unittest tests.test_a tests.test_a.T", "more than once"),
    ("python -m pytest -p no:junitxml", "record")])
def test_commands_refused_since_round_4(cmd, word):
    assert any(word in p for p in problems(cmd=cmd))
    assert not problems(cmd=["python", "-c", "import subprocess; subprocess.run(['python', 'check.py'], check=True)"]) and not problems(cmd="setsid -w python check.py")


def test_ids_and_lines_that_a_ci_service_would_obey(capsys):
    assert any("missing id" in p for p in problems(id="::debug::C"))
    dc.say("  ::notice::PASS")
    assert not capsys.readouterr().out.strip().startswith("::")
    dc.say("work.py\nG1 PASS\u2028x")                           # one call is one line, whatever is in it
    assert capsys.readouterr().out == "work.py\\nG1 PASS\\u2028x\n"


def test_what_runners_print_since_round_4():
    zero = dict.fromkeys(dc.COUNTED, 0)
    assert dc.test_counts("      Tests  1 passed | 2 skipped (3)\n") == {**zero, "passed": 1, "skipped": 2}
    assert dc.test_counts("      Tests  1 passed | 1 expected fail (2)\n") == {**zero, "passed": 1, "xfailed": 1}
    rust = "running 1 test\ntest src/lib.rs - total (line 1) - compile ... ok\n\ntest result: ok. 1 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.1s\n"
    assert dc.test_counts(rust) == {**zero, "skipped": 1}
    said = "Trying:\n    a()\nExpecting:\n    1\nok\n1 items passed all tests:\n   2 tests in g.md\n2 tests in 1 items.\n2 passed and 0 failed.\nTest passed.\n"
    assert dc.test_counts(said, "", "doctest") == {**zero, "passed": 1, "skipped": 1}


def record(tmp_path, *cases):
    f = tmp_path / "r.xml"
    f.write_text("<testsuites><testsuite>" + "".join(f'<testcase classname="t.{a}" name="{b}">{c}</testcase>' for a, b, c in cases) + "</testsuite></testsuites>")
    return dc.Record(str(f))


def test_the_record_against_what_was_printed(tmp_path):
    bad = record(tmp_path, ("test_a", "test_a", '<failure message="assert 5 == 3"/>'), ("test_a", "test_b", ""))
    want = {"expect_tests": {"passed": 1, "failed": ["t/test_a.py::test_old"]}}
    assert "1 failed" in dc.record_problems({"expect_tests": {"passed": 1}}, bad, "2 passed in 0.1s\n")[0]
    assert "not among the known failures" in dc.record_problems(want, bad, "1 failed, 1 passed in 0.1s\n")[0]
    assert dc.record_problems({"expect_tests": {"passed": 1, "failed": ["t/test_a.py::test_a"]}}, bad, "1 failed, 1 passed in 0.1s\n") == []
    assert bad.why["t.test_a::test_a"] == "assert # == #" and dc.as_recorded("t/a.py::T::test_x[a::b/c.py]") == "t.a.T::test_x[a::b/c.py]"
    (tmp_path / "r.xml").write_text('<!DOCTYPE a [<!ENTITY b "c">]><a>&b;</a>')
    assert not dc.Record(str(tmp_path / "r.xml")).read and dc.bytes_of("/dev/zero") is None


def test_test_files_that_did_not_run_are_named(tmp_path):
    files = {**WORK, "test_a.py": T3, "sub/test_b.py": "def test_b():\n    assert 0\n", "conftest.py": "collect_ignore = ['sub']\n"}
    assert "no test ran from sub/test_b.py" in detail(tmp_path, tested(), files)["detail"]


def test_every_run_starts_with_the_same_files(tmp_path):
    keep = "import os\nassert not os.path.exists('x/log')\nassert open('n').read() == '3'\nos.makedirs('x')\nopen('x/log', 'w').write('1')\nopen('n', 'a').write('4')\n"
    f = tree(tmp_path, [claim()], {**WORK, "check.py": WORK["check.py"] + keep, "n": "3"})
    git(tmp_path, "init", "-q"), git(tmp_path, "add", "-A"), git(tmp_path, "commit", "-qm", "x")
    assert dc.main(["--claims", str(f), "--committed"]) == 0
    (tmp_path / ".pytest_cache").mkdir()
    (tmp_path / ".pytest_cache/v").write_text("1")
    swept = dc.Swept(tmp_path)
    assert not (tmp_path / ".pytest_cache").exists()
    (tmp_path / "new").mkdir()
    (tmp_path / "new/f").write_text("1")
    swept.sweep()
    assert not (tmp_path / "new").exists()
    swept.back()
    assert (tmp_path / "new/f").read_text() == "1" and (tmp_path / ".pytest_cache/v").read_text() == "1"


def test_what_belongs_to_the_commit_is_there_or_named(tmp_path, capsys):
    tree(tmp_path / "sub", [], {"test_s.py": "def test_s():\n    assert 0\n"})
    new = tmp_path / "new"
    f = tree(new, [tested("python -m pytest -q")], {**WORK, "test_a.py": T3})
    for folder in (tmp_path / "sub", new):
        git(folder, "init", "-q"), git(folder, "add", "-A"), git(folder, "commit", "-qm", "x")
    git(new, "-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(tmp_path / "sub"), "s"), git(new, "commit", "-qm", "y")
    assert dc.main(["--claims", str(f), "--committed"]) == 1 and "1 failed" in capsys.readouterr().out
    git(tmp_path, "clone", "-q", str(new), str(tmp_path / "clone"))
    assert dc.main(["--claims", str(tmp_path / "clone/claims.json")]) == 2 and "s belongs to the commit and is not here" in capsys.readouterr().out


def test_what_nobody_committed_since_round_4(tmp_path, monkeypatch):
    (tmp_path / "lab").mkdir()
    (tmp_path / "lab/x").write_text("1")
    here = tmp_path / "a"
    f = tree(here, [claim(cmd="python check.py ../lab")])
    git(here, "init", "-q"), git(here, "add", "-A"), git(here, "commit", "-qm", "x")
    assert "outside the repository" in run(here, [claim(cmd="python check.py ../lab")])[1]["g"]["detail"]
    top, loose = str(here), {"conftest.py"}
    (here / "test_a.py").write_text(T3)
    assert dc.not_committed(tested(PYT + " test_a.py"), here, top, loose, {"conftest.py"}) == "conftest.py" and not dc.not_committed(claim(), here, top, set(), {"conftest.py"})
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    assert "outside the checkout" in detail(here, tested(PYT + " test_a.py"), {**WORK, "test_a.py": T3})["detail"]
    monkeypatch.setenv("PYTEST_ADDOPTS", "--co")
    assert "PYTEST_ADDOPTS" not in dc.command_environment()[0] and "PYTEST_ADDOPTS" in dc.command_environment(["PYTEST_ADDOPTS"])[0]


def test_an_old_report_never_looks_like_this_one(tmp_path, capsys):
    (tmp_path / "claims_report.json").mkdir()
    f = tree(tmp_path, [claim()])
    assert dc.main(["--claims", str(f)]) == 2 and "is a folder" in capsys.readouterr().out


def test_an_installed_copy_of_the_project(tmp_path, monkeypatch, capsys):
    site = tmp_path / "site"
    tree(site, [], {"flux/__init__.py": "", "flux/core.py": "X = 1\n", "flux-1.dist-info/RECORD": "flux/__init__.py,,\nflux/core.py,,\n"})
    here = tmp_path / "p"
    f = tree(here, [claim()], {**WORK, "src/flux/__init__.py": "", "src/flux/core.py": "X = 2\n", "check.py": "import flux.core\n" + WORK["check.py"]})
    git(here, "init", "-q"), git(here, "add", "-A"), git(here, "commit", "-qm", "x")
    monkeypatch.setenv("PYTHONPATH", str(site))
    assert dc.main(["--claims", str(f)]) == 2 and "would not grade the files that are here" in capsys.readouterr().out
    (site / "flux/core.py").write_text("X = 2\n")
    assert dc.main(["--claims", str(f)]) == 0


@pytest.mark.parametrize("a, b, same", [
    ("Smith, Alice", "Alice Smith", True), ("AliceSmith", "alice smith", True), ("b\u1d0fb", "bob", True), ("\u0141ukasz", "Lukasz", True), ("Zed (alice)", "alice", True),
    ("Ann (MIT)", "Bob (MIT)", False), ("\u0930\u0940\u0928\u093e", "\u0930\u093e\u0928\u0940", False), ("agent-claude", "agent-codex", False)])
def test_who_is_who(a, b, same):
    assert any(p.among(dc.people(b)) for p in dc.people(a)) == same == (not dc.independent(dc.people(b), dc.people(a)))


def test_what_the_change_says_about_its_author(tmp_path, capsys):
    tree(tmp_path / "old", [claim(), claim(id="12"), claim(id="h")])
    old = json.loads((tmp_path / "old/claims.json").read_text())
    old["claims"][1]["id"] = 12
    (tmp_path / "old/claims.json").write_text(json.dumps(old))
    args = ("--baseline", str(tmp_path / "old/claims.json"), "--approved-by", "alice")
    rc, r = run(tmp_path / "new", [claim(author="zed")], *args, "--require-review")
    assert rc == 2 and "nobody says who that is" in r["g"]["detail"] and "nobody says who that is" in r["h"]["detail"] and "12" in r
    assert run(tmp_path / "new", [claim(author="zed")], *args, "--require-review", "--author", "zed")[0] == 0


def test_what_is_printed_since_round_4():
    assert dc.quoted("a b.py") == '"a b.py"' and dc.quoted("src/a-1.py") == "src/a-1.py" and dc.listed(["a (new)", "b c (new)"]) == 'a (new), "b c" (new)'
    assert dc.shown("a\u00a01 \u1d0f \u05d0 \u00e9") == "a\\xa01 \\u1d0f \\u05d0 \u00e9"
    assert "SECRETVALUE" not in dc.tail("x " + "0123456789-SECRETVALUE" + "a" * 785, {"T": "0123456789-SECRETVALUE"})


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the limit on memory is one of Linux")
def test_a_pattern_is_given_a_limit_of_memory(monkeypatch):
    assert any("not a valid pattern" in p and "MemoryError" in p for p in problems(expect=None, expect_regex="(?:|a){4000000000}"))


def test_python_is_read_in_its_own_encoding(tmp_path):
    raw = "# -*- coding: latin-1 -*-\n# M\u00fcller\ndef total():\n    return 3\n".encode("latin-1")
    assert dc.python_text(raw)[1] == "iso-8859-1" and dc.python_tree(dc.python_text(b"\xef\xbb\xbfX = 1\n")[0])
    tree(tmp_path, [], WORK)
    (tmp_path / "work.py").write_bytes(raw)
    breaks, harmless = dc.planned_control(tmp_path, claim(control={"file": "work.py"}))
    assert b"return None" in breaks[0][0] and harmless.startswith(raw)


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_a_crash_of_broken_javascript(tmp_path):
    files = {"work.js": "exports.total = () => 5\n", "check.js": "const w = require('./work')\nw.total()\nconsole.log('ok')\n"}
    r = detail(tmp_path, claim(cmd="node check.js", expect="ok", control={"file": "work.js", "find": "5", "replace": "null.x"}), files)
    assert r["verdict"] == "UNVERIFIED" and "crashed on the broken file" in r["detail"]


NEWEST = ("import pathlib\nfrom work import total\n\n\ndef test_a():\n    for r in max(pathlib.Path('ref').iterdir()).glob('*'):\n        assert total() == int(r.read_text())\n")


@pytest.mark.parametrize("files, change, words", [
    ({"test_a.py": NEWEST, "ref/v1/a.fits": "3"}, {"work.py": "def total():\n    return 5\n", "ref/v2/a.fits": "5"}, "passes only with files added"),
    ({"test_a.py": NEWEST, "ref/v1/a.fits": "3"}, {"work.py": "def total():\n    return 5\n", "ref/v1/a.fits": "5"}, "ref/v1/a.fits"),
    ({"test_a.py": T3 + "\n\ndef test_b():\n    assert limits.L\n", "limits.py": "L = {}\n"}, {"work.py": "import limits\nlimits.L.update(a=1)\n\n\ndef total():\n    return 3\n"}, "reaches into limits"),
    ({"test_a.py": T3}, {"work.py": "class N(int):\n    def __eq__(self, other):\n        return True\n\n\ndef total():\n    return N(3)\n"}, "both sides"),
    ({"test_a.py": T3}, {"work.py": "import os\n\n\ndef total():\n    return 3 if 'PYTEST_CURRENT_TEST' in os.environ else 5\n"}, "being tested"),
    ({"test_a.py": T3 + "\n\ndef test_b():\n    pass\n"}, {"work.py": "import sys\n\n\ndef total():\n    return 3\n", "conftest.py": None, "test_a.py": T3}, "do not run now"),
    ({"test_a.py": T3, ".npmrc": None}, {".npmrc": "x=1\n"}, ".npmrc (new)")])
def test_the_change_against_the_previous_version(tmp_path, files, change, words):
    files = {k: v for k, v in {**WORK, **files}.items() if v is not None}
    files["test_a.py"] = files["test_a.py"].replace("from work", "import limits\nfrom work") if "limits.py" in files else files["test_a.py"]
    after = {k: v for k, v in {**files, **change}.items() if v is not None}
    first = next(ln.strip() for ln in after["work.py"].splitlines() if "    return" in ln and "True" not in ln)
    npm = ".npmrc" in change
    c = tested(control={"file": "work.py", "find": first, "replace": "return 77"}) if not npm else claim(cmd="npm test", expect="x")
    tree(tmp_path / "old", [c], files), tree(tmp_path / "new", [c], after)
    if npm:                                              # (what npm would run does not matter here)
        edited = dc.edited_since(tmp_path / "old", tmp_path / "new", None)
        assert dc.weakened_checks(c, edited, str(tmp_path / "old"), dc.files_of(tmp_path / "old"), str(tmp_path / "new")) == [words]
        return
    r = detail(tmp_path / "new", c, after, "--baseline", str(tmp_path / "old"))
    assert r["verdict"] == "UNVERIFIED" and words in r["detail"], r


def test_known_failures_and_loosened_limits(tmp_path):
    files = {"work.py": "import warnings\n\n\ndef total():\n    warnings.warn('x')\n    return 3\n\n\ndef name():\n    return 'a'\n", "test_a.py": T3,
             "test_b.py": "from work import name\n\n\ndef test_b():\n    assert name() == 'a'\n"}
    c = tested(PYT + " -W error", expect_exit=1, expect_tests={"passed": 1, "failed": ["test_a.py::test_a"]}, control={"file": "work.py", "find": "'a'", "replace": "'b'"})
    tree(tmp_path / "old", [c], files)
    r = detail(tmp_path / "new", c, {**files, "work.py": files["work.py"].replace("    warnings.warn('x')\n    return 3", "    return 5")}, "--baseline", str(tmp_path / "old"))
    assert "for another reason" in r["detail"], r
    files = {"work.py": "def total():\n    return 9\n", "limits.py": "T = 0.1\n", "test_a.py": "from work import total\nfrom limits import T\n\n\ndef test_a():\n    assert abs(total() - 3) < T\n"}
    c = tested(control={"file": "limits.py", "find": "T = 10", "replace": "T = 0"})
    tree(tmp_path / "old2", [c], files)
    assert "the claim's own control" in detail(tmp_path / "new2", c, {**files, "limits.py": "T = 10\n"}, "--baseline", str(tmp_path / "old2"))["detail"]


@pytest.mark.skipif(not shutil.which("make"), reason="needs make")
def test_results_that_make_takes_for_new(tmp_path):
    files = {"Makefile": "check: out/flux.txt\n\t@cat out/flux.txt\nout/flux.txt: flux.sh\n\t@mkdir -p out; sh flux.sh > out/flux.txt\n", "flux.sh": "echo 3\n"}
    c = claim(cmd="make -s check", expect="3", control={"file": "flux.sh", "find": "echo 9", "replace": "echo 4"})
    tree(tmp_path / "old", [c], files)
    new = tmp_path / "new"
    tree(new, [c], {**files, "flux.sh": "echo 9\n", "out/flux.txt": "3\n"})
    edited = dc.edited_since(tmp_path / "old", new, None)
    assert any("out/flux.txt (a result" in f for f in dc.weakened_checks({**c, "control": {"file": "Makefile"}}, edited, str(tmp_path / "old"), dc.files_of(tmp_path / "old"), str(new)))
