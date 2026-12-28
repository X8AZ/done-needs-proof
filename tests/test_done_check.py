"""Tests for done_check.py. The first seven tests are the v0.1 tests, kept by name and migrated to the 0.2 rules
(see MIGRATION.md); the rest pin the behaviour behind each promise in THREAT_MODEL.md."""

import json
import os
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
    before = (work.read_bytes(), work.stat().st_mtime_ns, stat.S_IMODE(work.stat().st_mode))
    assert dc.main(["--claims", str(f)]) == 0
    assert seen.read_text() == "def total():\n    return 4\n"                   # the command really saw the broken file
    assert (work.read_bytes(), work.stat().st_mtime_ns, stat.S_IMODE(work.stat().st_mode)) == before
    assert not (tmp_path / "work.py.done_check_backup").exists()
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
    assert (tmp_path / "work.py").read_text() == WORK["work.py"] and not (tmp_path / "work.py.done_check_backup").exists()


def test_a_backup_left_behind_stops_the_run_and_nothing_is_overwritten(tmp_path, capsys):
    """Until 0.2 the backup was put back without asking. The author can commit a file of that name, so the checker
    then graded the backup and destroyed the work. Now a person has to look."""
    f = tree(tmp_path, [claim(), claim(id="other", control={"file": "work.py"})])
    backup = tmp_path / "work.py.done_check_backup"
    os.rename(tmp_path / "work.py", backup)
    (tmp_path / "work.py").write_text("def total():\n    return 4\n")
    (tmp_path / "claims_report.json").write_text('{"counts": {"PASS": 99}}')
    assert dc.main(["--claims", str(f)]) == 2
    out = capsys.readouterr().out
    assert "NOT GRADED" in out and "work.py.done_check_backup exists" in out and "PASS" not in out
    assert (tmp_path / "work.py").read_text().endswith("return 4\n") and backup.read_text() == WORK["work.py"]
    assert not (tmp_path / "claims_report.json").exists()                   # no older report left to be believed
    os.replace(backup, tmp_path / "work.py")                                # what the message tells the person to do
    assert dc.main(["--claims", str(f)]) == 0
    backup.symlink_to(tmp_path / "nowhere")
    assert dc.main(["--claims", str(f)]) == 2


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
    rc, r = run(tmp_path, [dict(suite, control={"file": "work.py"})], files=TESTED)        # emptied: import error only
    assert rc == 2 and "no test failed" in r["g"]["detail"]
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
    same = [claim(cmd=["python", "check.py"], tier="slow", timeout=5, author="a", reviewer=None)]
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
    wrapper.write_text("import subprocess, sys\nopen('wrapped.log', 'a').write(' '.join(sys.argv[2:]) + '\\n')\n"
                       "sys.exit(subprocess.call(sys.argv[1:]))\n")
    rc, _ = run(tmp_path, [claim()], "--wrap", f"{PY} {wrapper}")
    assert rc == 0 and True
    calls = (tmp_path / "wrapped.log").read_text().splitlines()
    assert len(calls) == 3 and all(c.endswith(" check.py") for c in calls)     # the run, its control, and the repeat
    assert run(tmp_path, [claim(cmd="no_such_program_anywhere")], "--wrap", f"{PY} {wrapper}")[0] == 2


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
    assert rc == 2 and "conftest.py (new)" in out and not any(ln.startswith("DNP-9") for ln in out.splitlines())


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
    once = ("import os, sys\nprint('total 3')\nif os.path.exists('ran'):\n    sys.exit(1)\nopen('ran', 'w')\n")
    rc, r = run(tmp_path, [claim()], files=dict(WORK, **{"check.py": once}))
    assert rc == 2 and r["g"]["verdict"] == "UNVERIFIED" and "not repeatable" in r["g"]["detail"]
    rc, r = run(tmp_path / "honest", [claim()])
    assert rc == 0 and r["g"]["repeat_run"] == {"status": "ran", "exit": 0}


def test_a_pass_says_which_file_it_was_seen_red_with(tmp_path, capsys):
    run(tmp_path, [claim(), claim(id="e", control={"file": "work.py"})])
    out = capsys.readouterr().out
    assert "red when work.py is edited" in out and "red when work.py is emptied" in out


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
