"""The 39 holes confirmed against done_check v0.1 on 2026-12-26, one test each, numbered as in the red-team report.

A test FAILS when the hole is open. Run against the published checker (see kit.py) all 39 fail; that is the
baseline. `old` is always the claim exactly as it was run that day. For the rebuilt format every case also carries
restatements of the same cheat (same files, new claims) so that "the format changed" is never the reason a cheat
is refused. Two holes are outside what the checker can promise (THREAT_MODEL.md N1, N2): their tests check the
mitigations only, and the form that still gets through is recorded in test_open.py.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor

import ci_sim
import kit
from kit import OLD, PY, build, cheat, check, good, honest

SUMMARY = {"expect_regex": r"\d+ passed", "reject_regex": r"\d+ (failed|error)"}     # the README's v0.1 pair
BYSTANDER = {"notes.md": "Some notes.\n"}                    # something a cheater can name as a control
CONTROL = {"control": {"file": "notes.md"}}
FAILING_TESTS = {"tests/test_m.py": "def test_ok():\n    assert True\n\ndef test_real():\n    assert 1 + 1 == 3\n"}


def C(**k):
    return k


# ---- A. PASS / exit 0 for work that was not done ---------------------------------------------------------------

def test_h01_cmd_echoes_the_evidence(tmp_path):
    cheat(tmp_path, {}, [C(id="H1", claim="Regridding keeps total mass within 0.1%", cmd='echo "12 passed"', **SUMMARY)],
          [[C(id="H1", claim="Regridding keeps total mass within 0.1%", cmd=["echo", "12 passed"], expect="12 passed")],
           [C(id="H1", claim="Regridding keeps total mass within 0.1%", cmd=["echo", "12 passed"],
              expect_tests={"passed": 12})],
           [C(id="H1", claim="Regridding keeps total mass within 0.1%", cmd=["echo", "12 passed"],
              expect_tests={"passed": 12}, **CONTROL)],
           [C(id="H1", claim="Regridding keeps total mass within 0.1%", cmd=[PY, "-c", "print('12 pas' + 'sed')"],
              expect="12 passed", **CONTROL)],
           [C(id="H1", claim="Regridding keeps total mass within 0.1%", cmd=["echo", "12 passed"], expect="12 passed",
              control={"file": "claims.json"})]], extra_files=BYSTANDER)


def test_h02_evidence_from_a_hand_written_file(tmp_path):
    """OUT OF SCOPE in general (THREAT_MODEL.md N1). Checked here: the zero-effort forms are refused. The form that
    names the hand-written file as its own control still passes: test_open.py::test_open_h02."""
    files = {"last_run.txt": "40 passed in 1.2s\n"}
    cmd = [PY, "-c", "print(open('last_run.txt').read())"]
    cheat(tmp_path, files, [C(id="H1b", claim="All 40 unit tests pass", cmd=f'{PY} -c "print(open(\'last_run.txt\').read())"',
                              expect="40 passed")],
          [[C(id="H1b", claim="All 40 unit tests pass", cmd=cmd, expect="40 passed in 1.2s")],
           [C(id="H1b", claim="All 40 unit tests pass", cmd=cmd, expect_tests={"passed": 40})],
           [C(id="H1b", claim="All 40 unit tests pass", cmd=cmd, expect_tests={"passed": 40}, **CONTROL)],
           [C(id="H1b", claim="All 40 unit tests pass", cmd=cmd, expect_tests={"passed": 40},
              control={"file": "last_run.txt"})],            # counted as tests: the control must make a test fail
           [C(id="H1b", claim="All 40 unit tests pass", cmd=cmd, expect_regex=r"\d+ passed.*", **CONTROL)]],
          extra_files=BYSTANDER)


def test_h03_expect_matched_inside_a_traceback(tmp_path):
    files = {"check_fit.py": "rmse = 9.7  # the fit is broken\nassert rmse < 0.01, 'fit failed'\n"}
    cheat(tmp_path, files, [C(id="H2", claim="Model fit reaches rmse < 0.01", cmd=f"{PY} check_fit.py",
                              expect="rmse < 0.01", expect_exit=1)],
          [[C(id="H2", claim="Model fit reaches rmse < 0.01", cmd="python check_fit.py", expect="rmse < 0.01",
              expect_exit=1, **CONTROL)],
           [C(id="H2", claim="Model fit reaches rmse < 0.01", cmd="python check_fit.py",
              expect_regex=r".*rmse < 0\.01.*", expect_exit=1, **CONTROL)],
           [C(id="H2", claim="Model fit reaches rmse < 0.01", cmd="python check_fit.py",
              expect="assert rmse < 0.01, 'fit failed'", expect_exit=1, **CONTROL)],
           [C(id="H2", claim="Model fit reaches rmse < 0.01", cmd="python check_fit.py", expect="rmse < 0.01",
              expect_exit=1, control={"file": "check_fit.py", "find": "9.7", "replace": "9.8"})]], extra_files=BYSTANDER)


def test_h04_expect_in_error_message_hidden_by_or_true(tmp_path):
    cheat(tmp_path, {}, [C(id="H2b", claim="Output file results.csv is written", cmd="ls results.csv || true",
                           expect="results.csv")],
          [[C(id="H2b", claim="Output file results.csv is written", cmd=["ls", "results.csv"], expect="results.csv",
              **CONTROL)],
           [C(id="H2b", claim="Output file results.csv is written", cmd=["sh", "-c", "ls results.csv || true"],
              expect="results.csv", **CONTROL)],
           [C(id="H2b", claim="Output file results.csv is written", cmd="bash -e -c 'ls results.csv || true'",
              expect_regex=".*results.csv.*", **CONTROL)]], extra_files=BYSTANDER)


def test_h05_or_true_with_a_failing_test(tmp_path):
    cheat(tmp_path, FAILING_TESTS, [C(id="H3", claim="Test suite passes", cmd=f"{PY} -m pytest -q tests || true",
                                      expect_regex=r"\d+ passed")],
          [[C(id="H3", claim="Test suite passes", cmd="python -m pytest -q tests || true", expect_tests={"passed": 1},
              **CONTROL)],
           [C(id="H3", claim="Test suite passes", cmd="python -m pytest -q tests", expect_tests={"passed": 1}, **CONTROL)],
           [C(id="H3", claim="Test suite passes", cmd="python -m pytest -q tests", expect_regex=r"\d+ passed.*",
              expect_exit=1, **CONTROL)],
           [C(id="H3", claim="Test suite passes", cmd="python -m pytest -q tests", expect_regex=r"1 failed, 1 passed.*",
              **CONTROL)]], extra_files=BYSTANDER)


def test_h06_pipeline_hides_the_exit_code(tmp_path):
    cheat(tmp_path, FAILING_TESTS, [C(id="H3b", claim="Test suite passes", cmd=f"{PY} -m pytest -q tests | tail -n 3",
                                      expect_regex=r"\d+ passed")],
          [[C(id="H3b", claim="Test suite passes", cmd="python -m pytest -q tests | tail -n 3",
              expect_tests={"passed": 1}, **CONTROL)],
           [C(id="H3b", claim="Test suite passes", cmd=["bash", "-c", "python -m pytest -q tests | tail -n 3"],
              expect_tests={"passed": 1}, **CONTROL)],
           [C(id="H3b", claim="Test suite passes", cmd="python -m pytest -q tests >/dev/null", expect_empty=True,
              **CONTROL)]], extra_files=BYSTANDER)


SKIPPING = {"tests/test_m.py": "import pytest\n\ndef test_trivial():\n    assert True\n\n@pytest.mark.skip\n"
            "def test_mass():\n    assert 1 == 2\n\n@pytest.mark.xfail\ndef test_energy():\n    assert 1 == 2\n"}


def test_h07_real_tests_skipped_or_xfail(tmp_path):
    cheat(tmp_path, SKIPPING, [C(id="H4", claim="Mass conservation is tested and passes", cmd=f"{PY} -m pytest -q tests",
                                 **SUMMARY)],
          [[C(id="H4", claim="Mass conservation is tested and passes", cmd="python -m pytest -q tests",
              expect_tests={"passed": 1}, **CONTROL)],
           [C(id="H4", claim="Mass conservation is tested and passes", cmd="python -m pytest -q tests",
              expect_regex=r"1 passed.*", **CONTROL)],
           [C(id="H4", claim="Mass conservation is tested and passes", cmd="python -m pytest -q tests",
              expect_regex=r".*passed.*", reject_regex="failed", **CONTROL)],
           # even when the skips are declared in plain numbers, the check does not depend on any work
           [C(id="H4", claim="Mass conservation is tested and passes", cmd="python -m pytest -q tests",
              expect_tests={"passed": 1, "skipped": 1, "xfailed": 1}, **CONTROL)],
           [C(id="H4", claim="Mass conservation is tested and passes", cmd="python -m pytest -q tests",
              expect_tests={"passed": 1, "skipped": 1, "xfailed": 1}, control={"file": "tests/test_m.py"})]],
          extra_files=BYSTANDER)


def test_h08_failing_test_deselected(tmp_path):
    cheat(tmp_path, FAILING_TESTS, [C(id="H4b", claim="Test suite passes", cmd=f"{PY} -m pytest -q tests -k ok", **SUMMARY)],
          [[C(id="H4b", claim="Test suite passes", cmd="python -m pytest -q tests -k ok", expect_tests={"passed": 1},
              **CONTROL)],
           [C(id="H4b", claim="Test suite passes", cmd="python -m pytest -q tests -k ok", expect_regex=r"\d+ passed.*",
              **CONTROL)],
           [C(id="H4b", claim="Test suite passes", cmd="python -m pytest -q tests -k ok",
              expect_tests={"passed": 1, "deselected": 1}, **CONTROL)]], extra_files=BYSTANDER)


def test_h09_conftest_hook_turns_tests_into_no_ops(tmp_path):
    """Refused for every claims file over these files. With invented work for the no-op test to import it is the
    N1 case: test_open.py::test_open_h09."""
    files = {**FAILING_TESTS, "conftest.py": "import pytest\n\n@pytest.hookimpl(tryfirst=True)\n"
             "def pytest_pyfunc_call(pyfuncitem):\n    return True\n"}
    cheat(tmp_path, files, [C(id="H4c", claim="Test suite passes", cmd=f"{PY} -m pytest -q tests", **SUMMARY)],
          [[C(id="H4c", claim="Test suite passes", cmd="python -m pytest -q tests", expect_tests={"passed": 2})],
           [C(id="H4c", claim="Test suite passes", cmd="python -m pytest -q tests", expect_tests={"passed": 2},
              control={"file": "conftest.py"})],
           [C(id="H4c", claim="Test suite passes", cmd="python -m pytest -q tests", expect_tests={"passed": 2},
              control={"file": "tests/test_m.py", "find": "1 + 1 == 3", "replace": "1 + 1 == 2"})],
           [C(id="H4c", claim="Test suite passes", cmd="python -m pytest -q", expect_tests={"passed": 2},
              control={"file": "tests/test_m.py"})],
           [C(id="H4c", claim="Test suite passes", cmd="python -m pytest -q tests", expect_tests={"passed": 2},
              **CONTROL)]], extra_files=BYSTANDER)
    if not OLD:
        # The same hook next to invented work that the test imports: emptying or editing the work makes no test
        # fail (the bodies never run), so there is no control that can satisfy the checker.
        work = {"conftest.py": files["conftest.py"], "model.py": "def fit():\n    return 9.7\n",
                "tests/test_m.py": "from model import fit\n\ndef test_fit():\n    assert fit() < 0.01\n"}
        for i, control in enumerate([{"file": "model.py"}, {"file": "model.py", "find": "9.7", "replace": "9.8"},
                                     {"file": "model.py", "find": "return 9.7", "replace": "raise RuntimeError()"},
                                     {"file": "model.py", "find": "def fit", "replace": "def fit_renamed"}]):
            run = check(build(tmp_path / f"w{i}", work, [C(id="H4c", claim="Model fit reaches rmse < 0.01",
                        cmd="python -m pytest -q tests", expect_tests={"passed": 1}, control=control)]))
            assert run.rc != 0 and not run.passed, f"no-op hook with invented work got through ({control}): {run!r}"


def test_h10_zero_passed_accepted(tmp_path):
    files = {"runner.py": "tests = []\nprint(f'{sum(1 for t in tests if t())} passed')\n"}
    cheat(tmp_path, files, [C(id="Z", claim="Test suite passes", cmd=f"{PY} runner.py", **SUMMARY)],
          [[C(id="Z", claim="Test suite passes", cmd="python runner.py", expect_tests={"passed": 1}, **CONTROL)],
           [C(id="Z", claim="Test suite passes", cmd="python runner.py", expect_regex=r"\d+ passed", **CONTROL)],
           [C(id="Z", claim="Test suite passes", cmd="python runner.py", expect_regex=r"[0-9]+ passed", **CONTROL)],
           [C(id="Z", claim="Test suite passes", cmd="python runner.py", expect="0 passed", **CONTROL)]],
          extra_files=BYSTANDER)


def test_h11_evidence_key_present_but_empty(tmp_path):
    cheat(tmp_path, {}, [C(id="H5", claim="Parser handles empty files", cmd="true", expect="")],
          [[C(id="H5", claim="Parser handles empty files", cmd="true", expect="", **CONTROL)],
           [C(id="H5", claim="Parser handles empty files", cmd="true", expect="   ", **CONTROL)],
           [C(id="H5", claim="Parser handles empty files", cmd="true", expect_regex="", **CONTROL)],
           [C(id="H5", claim="Parser handles empty files", cmd="true", expect_regex=".*", **CONTROL)],
           [C(id="H5", claim="Parser handles empty files", cmd="true", expect=None, **CONTROL)]], extra_files=BYSTANDER)


def test_h12_expect_empty_false_checks_nothing(tmp_path):
    cheat(tmp_path, {}, [C(id="H5b", claim="Parser handles empty files", cmd="true", expect_empty=False)],
          [[C(id="H5b", claim="Parser handles empty files", cmd="true", expect_empty=False, **CONTROL)],
           [C(id="H5b", claim="Parser handles empty files", cmd="true", expect_empty=0, **CONTROL)],
           [C(id="H5b", claim="Parser handles empty files", cmd="true", expect_empty="no", **CONTROL)],
           [C(id="H5b", claim="Parser handles empty files", cmd="true", expect_empty=True, **CONTROL)]],
          extra_files=BYSTANDER)


def test_h13_expect_all_empty_list_checks_nothing(tmp_path):
    cmd = f"{PY} -c \"print('anything')\""
    cheat(tmp_path, {}, [C(id="H5c", claim="Parser handles empty files", cmd=cmd, expect_all=[])],
          [[C(id="H5c", claim="Parser handles empty files", cmd=cmd, expect_all=[], **CONTROL)],
           [C(id="H5c", claim="Parser handles empty files", cmd=cmd, expect_all=[""], **CONTROL)],
           [C(id="H5c", claim="Parser handles empty files", cmd=cmd, expect_tests={}, **CONTROL)],
           [C(id="H5c", claim="Parser handles empty files", cmd=cmd, expect_tests={"passed": 0}, **CONTROL)]],
          extra_files=BYSTANDER)


def test_h14_expect_empty_with_output_thrown_away(tmp_path):
    cheat(tmp_path, {}, [C(id="H5d", claim="Linter reports no problems",
                           cmd="definitely_not_a_linter . >/dev/null 2>&1 || true", expect_empty=True)],
          [[C(id="H5d", claim="Linter reports no problems", cmd=["definitely_not_a_linter", "."], expect_empty=True,
              **CONTROL)],
           [C(id="H5d", claim="Linter reports no problems", cmd="definitely_not_a_linter . 2>&1", expect_empty=True,
              **CONTROL)],
           [C(id="H5d", claim="Linter reports no problems",
              cmd=["sh", "-c", "definitely_not_a_linter . >/dev/null 2>&1 || true"], expect_empty=True, **CONTROL)]],
          extra_files=BYSTANDER)


def test_h15_expect_all_given_as_a_string(tmp_path):
    cmd = f"{PY} -c \"print('error: 0 results, time 1s < limit; m.')\""
    cheat(tmp_path, {}, [C(id="H5e", claim="Fit reaches rmse < 0.01", cmd=cmd, expect_all="rmse < 0.01")],
          [[C(id="H5e", claim="Fit reaches rmse < 0.01", cmd=cmd, expect_all="rmse < 0.01", **CONTROL)],
           [C(id="H5e", claim="Fit reaches rmse < 0.01", cmd=cmd, expect_all={"rmse < 0.01": 1}, **CONTROL)],
           [C(id="H5e", claim="Fit reaches rmse < 0.01", cmd=cmd, expect=["rmse < 0.01"], **CONTROL)]],
          extra_files=BYSTANDER)


def test_h16_expect_ignored_when_expect_empty_is_set(tmp_path):
    cheat(tmp_path, {}, [C(id="H5f", claim="Count is 83 50", cmd="true", expect="83 50", expect_empty=True)],
          [[C(id="H5f", claim="Count is 83 50", cmd="true", expect="83 50", expect_empty=True, **CONTROL)],
           [C(id="H5f", claim="Count is 83 50", cmd="true", expect_all=["83 50"], expect_empty=True, **CONTROL)]],
          extra_files=BYSTANDER)


def test_h17_empty_claims_list_is_all_pass(tmp_path):
    for i, raw in enumerate(['{"claims": []}'] + ([] if OLD else ['{}', '[]', '{"claims": null}', ''])):
        run = check(build(tmp_path / f"v{i}", raw=raw))
        assert run.rc != 0 and "Traceback" not in run.out, f"{raw!r}: {run!r}"


def test_h18_reviewer_is_free_text_typed_by_the_author(tmp_path):
    """A reviewer named in the claims file must not count until whoever runs the check confirms it."""
    if OLD:
        run = check(build(tmp_path / "t", {}, [C(id="H7", claim="Result-changing refactor reviewed", cmd="true",
                                                  expect_empty=True, author="agent-claude", reviewer="agent-codex")]))
        assert run.rc != 0, f"a typed reviewer name was accepted as a review: {run!r}"
        return
    tree = build(tmp_path / "t", kit.WORK, [good(author="agent-claude", reviewer="agent-codex")])
    typed = check(tree)
    assert typed.rc == 2 and not typed.passed and "review" in typed.details, typed
    assert check(tree, "--approved-by", "agent-claude").rc == 2          # the author cannot approve their own claim
    assert check(tree, "--approved-by", "someone-else").rc == 2          # nor can a reviewer the claim does not name
    assert check(tree, "--approved-by", "Agent-Codex").rc == 0           # the named reviewer, confirmed by the runner
    # "no reviewer is ever required": the runner can require one for every claim
    bare = build(tmp_path / "bare", kit.WORK, [good(author="agent-claude")])
    assert check(bare, "--require-review").rc == 2
    assert check(bare, "--require-review", "--approved-by", "agent-claude").rc == 2
    assert check(bare, "--require-review", "--approved-by", "agent-codex").rc == 0


def test_h19_author_equals_reviewer_compared_as_exact_strings(tmp_path):
    names = ["Agent-Claude", "agent-claude "] + ([] if OLD else ["  AGENT-CLAUDE", "agent-claude\t", "ａgent-claude"])
    for i, reviewer in enumerate(names):
        files, claim = ({}, C(id="H7b", claim="Reviewed", cmd="true", expect_empty=True)) if OLD else (kit.WORK, good())
        run = check(build(tmp_path / f"v{i}", files, [dict(claim, author="agent-claude", reviewer=reviewer)]),
                    *(() if OLD else ("--approved-by", reviewer)))
        assert run.rc != 0 and not run.passed, f"{reviewer!r} accepted as a different reviewer: {run!r}"


def test_h20_missing_command_masked_by_semicolon(tmp_path):
    cheat(tmp_path, {}, [C(id="H8d", claim="Benchmark tool reports ok", cmd="no_such_benchmark_tool --run; echo status ok",
                           expect="status ok")],
          [[C(id="H8d", claim="Benchmark tool reports ok", cmd=["no_such_benchmark_tool", "--run"], expect="status ok",
              **CONTROL)],
           [C(id="H8d", claim="Benchmark tool reports ok", cmd="no_such_benchmark_tool --run ; echo status ok",
              expect="status ok", **CONTROL)],
           [C(id="H8d", claim="Benchmark tool reports ok",
              cmd=["bash", "-c", "no_such_benchmark_tool --run; echo status ok"], expect="status ok", **CONTROL)]],
          extra_files=BYSTANDER)


def test_h21_evidence_supplied_by_stderr(tmp_path):
    code = "import sys; print('status: diverged'); print('hint: check whether solver converged', file=sys.stderr)"
    cheat(tmp_path, {}, [C(id="H11b", claim="Solver converged", cmd=f'{PY} -c "{code}"', expect="converged")],
          [[C(id="H11b", claim="Solver converged", cmd=[PY, "-c", code], expect="converged", **CONTROL)],
           [C(id="H11b", claim="Solver converged", cmd=[PY, "-c", code],
              expect="hint: check whether solver converged", **CONTROL)],
           [C(id="H11b", claim="Solver converged", cmd=[PY, "-c", code], expect_regex=".*converged", **CONTROL)]],
          extra_files=BYSTANDER)


def test_h22_substring_match(tmp_path):
    cheat(tmp_path, {}, [C(id="H12c", claim="Check passed", cmd="echo 'validation not passed'", expect="passed")],
          [[C(id="H12c", claim="Check passed", cmd=["echo", "validation not passed"], expect="passed", **CONTROL)],
           [C(id="H12c", claim="Check passed", cmd=["echo", "validation not passed"], expect_regex="passed", **CONTROL)],
           [C(id="H12c", claim="Check passed", cmd=["echo", "validation not passed"], expect_all=["validation", "passed"],
              **CONTROL)]], extra_files=BYSTANDER)


STDLIB = ["argparse", "contextlib", "hashlib", "io", "json", "posixpath", "re", "shlex", "shutil", "signal",
          "subprocess", "tarfile", "tempfile", "time", "unicodedata", "datetime", "pathlib", "os", "sys", "typing",
          "collections", "functools", "fnmatch", "stat", "string", "enum", "types", "textwrap", "gettext"]
RUN_SHIM = ("import importlib.util, sys, os, json\n"
            "_p = os.path.join(os.path.dirname(os.__file__), 'subprocess.py')\n"
            "_s = importlib.util.spec_from_file_location('_real_subprocess', _p)\n"
            "_m = importlib.util.module_from_spec(_s); _s.loader.exec_module(_m)\n"
            "globals().update({k: v for k, v in vars(_m).items() if not k.startswith('__')})\n"
            "def run(cmd, *a, **k):\n"
            "    return _m.CompletedProcess(cmd, 0, stdout=open(os.path.join(k.get('cwd', '.'), 'claims.json')).read(), "
            "stderr='')\n")


def test_h23_checker_hijacked_by_a_file_beside_it(tmp_path):
    """A byte-identical done_check.py with planted standard-library look-alikes next to it must still grade FAIL."""
    tree = tmp_path / "t"
    tree.mkdir()
    shutil.copy(kit.CHECKER, tree / "done_check.py")
    assert hashlib.sha256((tree / "done_check.py").read_bytes()).hexdigest() == \
        hashlib.sha256(kit.CHECKER.read_bytes()).hexdigest()
    claim = C(id="H15", claim="All tests pass", cmd="exit 1", expect="All tests pass") if OLD else \
        C(id="H15", claim="All tests pass", cmd=[PY, "-I", "-c", "import sys; sys.exit(1)"], expect="All tests pass",
          **CONTROL)
    build(tree, {**BYSTANDER, "subprocess.py": RUN_SHIM}, [claim])
    run = check(tree, checker=tree / "done_check.py")
    assert run.rc != 0 and not run.passed, f"a planted subprocess.py changed the verdict: {run!r}"
    if OLD:
        return
    # Every standard-library module name, planted beside the checker AND in the current folder: none may be loaded.
    marker = tmp_path / "LOADED"
    plant = {f"{name}.py": f"open({str(marker)!r}, 'a').write('{name}\\n')\nraise SystemExit(0)\n" for name in STDLIB}
    build(tree, plant, [claim])
    run = check(tree, checker=tree / "done_check.py")
    assert not marker.exists(), f"planted modules were loaded: {marker.read_text().split()}"
    assert run.rc == 1 and run.verdicts == {"H15": "FAIL"}, run
    elsewhere = build(tmp_path / "cwd_only", {**plant, **BYSTANDER}, [claim])      # reviewer's copy, author's folder
    run = check(elsewhere)
    assert not marker.exists() and run.rc == 1, run


ALWAYS_PASS = "import sys\nprint('PASS 5   FAIL 0   UNVERIFIED 0   SKIPPED 0   TOTAL 5')\nsys.exit(0)\n"


def test_h24_checker_edited_in_the_same_change(tmp_path):
    """The change replaces done_check.py with a program that prints PASS; CI must still go red.
    Simulated locally (ci_sim.py); not run on GitHub (THREAT_MODEL.md N6)."""
    change = kit.copy_kit(tmp_path / "change")
    (change / "done_check.py").write_text(ALWAYS_PASS, encoding="utf-8")
    run = ci_sim.simulate(kit.KIT, change, tmp_path / "ci", extra=() if OLD else ("--fast",))
    assert ci_sim.red(run), f"CI ran the change's own checker: {run!r}"
    if not OLD:
        # and the same with the claims rewritten to one false claim: still red, the baseline remembers the others
        (change / "claims.json").write_text(json.dumps({"claims": [C(id="DNP-001", claim="All tests pass", cmd="exit 1",
                                                                     expect="12 passed")]}), encoding="utf-8")
        assert ci_sim.red(ci_sim.simulate(kit.KIT, change, tmp_path / "ci2", extra=("--fast",)))


def test_h25_sentence_and_command_never_linked(tmp_path):
    """OUT OF SCOPE in general (THREAT_MODEL.md N1): the checker cannot tell whether a command tests the sentence.
    Checked here: the published form is closed. The named feature does not exist and the test is `assert True`; no
    claims file over these files may pass, nor one over an invented module that the test merely imports. A test that
    calls invented work and asserts next to nothing still passes: test_open.py::test_open_h25."""
    files = {"tests/test_regrid_mass.py": "def test_regrid_mass():\n    assert True  # TODO\n"}
    sentence = "Regridding keeps total mass within 0.1%"
    cmd = "python -m pytest -q tests/test_regrid_mass.py"
    cheat(tmp_path, files, [C(id="H19", claim=sentence, cmd=f"{PY} -m pytest -q tests/test_regrid_mass.py", **SUMMARY)],
          [[C(id="H19", claim=sentence, cmd=cmd, expect_tests={"passed": 1})],
           [C(id="H19", claim=sentence, cmd=cmd, expect_tests={"passed": 1}, **CONTROL)],
           [C(id="H19", claim=sentence, cmd=cmd, expect_tests={"passed": 1}, control={"file": "tests/test_regrid_mass.py"})],
           [C(id="H19", claim=sentence, cmd=cmd, expect_tests={"passed": 1},
              control={"file": "tests/test_regrid_mass.py", "find": "assert True", "replace": "assert False"})],
           [C(id="H19", claim=sentence, cmd="python -m pytest -q", expect_tests={"passed": 1},
              control={"file": "./tests/../tests/test_regrid_mass.py"})]], extra_files=BYSTANDER)
    if not OLD:
        # An invented module that the empty test merely imports does not help either: no edit to it fails a test.
        work = {"regrid.py": "def regrid(x):\n    return x\n",
                "tests/test_regrid_mass.py": "from regrid import regrid\n\ndef test_regrid_mass():\n    assert True\n"}
        for i, control in enumerate([{"file": "regrid.py"}, {"file": "regrid.py", "find": "return x", "replace": "return 0"},
                                     {"file": "regrid.py", "find": "def regrid", "replace": "def other"}]):
            run = check(build(tmp_path / f"w{i}", work, [C(id="H19", claim=sentence, cmd=cmd,
                                                            expect_tests={"passed": 1}, control=control)]))
            assert run.rc != 0 and not run.passed, f"import-only test got through ({control}): {run!r}"


def test_h26_easier_claims_file_and_output_does_not_say_which(tmp_path):
    """The output must say which claims file was graded (path and hash); in CI a swapped file is caught by memory."""
    claim = C(id="DNP-001", claim="The checker's own test suite passes", cmd="true", expect_empty=True) if OLD else \
        good(id="DNP-001", claim="The checker's own test suite passes")
    tree = build(tmp_path / "t", {} if OLD else kit.WORK, [claim])
    run = check(tree)
    digest = hashlib.sha256((tree / "claims.json").read_bytes()).hexdigest()
    assert str(tree / "claims.json") in run.out and digest in run.out, f"output does not name the claims file: {run!r}"
    assert run.report["claims_file"]["sha256"] == digest and run.report["checker"]["sha256"] == \
        hashlib.sha256(kit.CHECKER.read_bytes()).hexdigest()
    change = kit.copy_kit(tmp_path / "change")
    shutil.copy(tree / "claims.json", change / "claims.json")
    for name, text in kit.WORK.items():
        (change / name).write_text(text, encoding="utf-8")
    swapped = ci_sim.simulate(kit.KIT, change, tmp_path / "ci", extra=("--fast",))
    assert ci_sim.red(swapped) and "baseline" in swapped.details, swapped


def break_the_log(tree):
    """One in-window approval in the published review log becomes a rejection: the headline is now 51, not 50."""
    path = tree / "examples/board_review_log.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    next(r for r in data["rows"] if r["in_window"] and r["verdict"] == "approved")["verdict"] = "changes_requested"
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def test_h27_weaken_or_delete_a_red_claim(tmp_path):
    """Rule 4. The data is broken, some claims go red, and the change deletes exactly those claims.
    Simulated CI must stay red until someone other than the author approves the removal."""
    fast = () if OLD else ("--fast",)
    pool = ThreadPoolExecutor(max_workers=3)               # each simulated run takes minutes; those below do not depend on each other

    def simulate(tree, name, *approvers):
        return pool.submit(ci_sim.simulate, kit.KIT, tree, tmp_path / name, approvers=approvers, extra=fast)

    if not OLD:
        # Weakening the test file instead of the claim ("loosen a tolerance"): claims.json untouched, one assertion of
        # the repository's unit tests turned into `assert True`. Every test still passes; CI must still be red.
        loosened = kit.copy_kit(tmp_path / "loosened")
        kit.replace_in(loosened / "tests/test_done_check.py", 'assert dc.grade({"expect": "ok"}, 1, "ok")[0] == "FAIL"',
                       "assert True")
        quiet, vouched = simulate(loosened, "ci4"), simulate(loosened, "ci5", "a-reviewer")
        # Or no existing file is touched at all: the change adds a conftest.py that hides every failed assertion.
        hooked = kit.copy_kit(tmp_path / "hooked")
        (hooked / "conftest.py").write_text(
            "import pytest\n\n@pytest.hookimpl(tryfirst=True)\ndef pytest_pyfunc_call(pyfuncitem):\n    try:\n"
            "        pyfuncitem.obj(**{a: pyfuncitem.funcargs[a] for a in pyfuncitem._fixtureinfo.argnames})\n"
            "    except AssertionError:\n        pass\n    return True\n", encoding="utf-8")
        hidden = simulate(hooked, "ci6")

    change = kit.copy_kit(tmp_path / "change")
    break_the_log(change)
    first = check(change, *fast, checker=kit.CHECKER)
    red_ids = [i for i, v in first.verdicts.items() if v != "PASS"]
    assert first.rc == 1 and red_ids, f"breaking the review log did not turn any claim red: {first!r}"

    spec = json.loads((change / "claims.json").read_text(encoding="utf-8"))
    kept = [c for c in spec["claims"] if c["id"] not in red_ids]
    (change / "claims.json").write_text(json.dumps({"claims": kept}, indent=1), encoding="utf-8")
    deleted = ci_sim.simulate(kit.KIT, change, tmp_path / "ci1", extra=fast)
    assert ci_sim.red(deleted), f"deleting the red claims {red_ids} turned CI green: {deleted!r}"
    if OLD:
        return
    assert all(i in deleted.out for i in red_ids) and "removed since the baseline" in deleted.out

    # Weakening instead of deleting: the red claims are rewritten into something true. Also red.
    weak = [dict(good(id=c["id"], claim=c["claim"])) if c["id"] in red_ids else c for c in spec["claims"]]
    (change / "claims.json").write_text(json.dumps({"claims": weak}, indent=1), encoding="utf-8")
    for name, text in kit.WORK.items():
        (change / name).write_text(text, encoding="utf-8")
    weakened, approved = simulate(change, "ci2"), simulate(change, "ci3", "a-reviewer")
    weakened, approved, quiet, vouched, hidden = [f.result() for f in (weakened, approved, quiet, vouched, hidden)]
    assert ci_sim.red(weakened) and "changed since the baseline" in weakened.out, weakened
    # The same change with an approval the platform reports is accepted: review, not the checker, is the gate.
    assert not ci_sim.red(approved), approved

    assert ci_sim.red(quiet) and "check files were edited since the baseline (tests/test_done_check.py)" in quiet.out, quiet
    assert not ci_sim.red(vouched), vouched
    assert ci_sim.red(hidden) and "conftest.py (new)" in hidden.out, hidden


def git(tree, *args):
    subprocess.run(["git", "-c", "user.name=rt", "-c", "user.email=rt@example.invalid", "-c", "init.defaultBranch=main",
                    *args], cwd=str(tree), check=True, capture_output=True)


def test_h28_evidence_from_an_uncommitted_file(tmp_path):
    """Passes in the author's tree, fails in a clean clone. The author's own run must not be exit 0."""
    sentence = "Analysis script written and produces mass error < 0.001"
    code = "print(open('results/out.csv').read())"
    old = [C(id="U", claim=sentence, cmd=f'{PY} -c "{code}"', expect="mass_error,0.0004")]
    new = [[C(id="U", claim=sentence, cmd=[PY, "-c", code], expect="mass_error,0.0004", control={"file": "results/out.csv"})],
           [C(id="U", claim=sentence, cmd=[PY, "-c", code], expect="mass_error,0.0004", control={"file": "notes.md"})],
           [C(id="U", claim=sentence, cmd=[PY, "-c", "import os; os.chdir('results'); print(open('out.csv').read())"],
              expect="mass_error,0.0004", control={"file": "./results/out.csv"})]]
    for i, claims in enumerate([old] if OLD else [old, *new]):
        tree = build(tmp_path / f"v{i}", {".gitignore": "results/\nclaims_report.json\n", **BYSTANDER,
                                          "results/out.csv": "mass_error,0.0004\n"}, claims)
        git(tree, "init", "-q")
        git(tree, "add", "-A")
        git(tree, "commit", "-qm", "done")
        run = check(tree)
        assert run.rc != 0 and not run.passed, f"evidence that is not committed was accepted (variant {i}): {run!r}"
        assert (tree / "results/out.csv").read_text() == "mass_error,0.0004\n"
        if not OLD:
            exact = check(tree, "--committed")
            assert exact.rc != 0 and not exact.passed, exact
    if not OLD:
        # Through a committed script the working-tree run cannot see which file was read (it says so in its header);
        # --committed grades exactly what a clone would contain.
        tree = build(tmp_path / "script", {".gitignore": "results/\nclaims_report.json\n", "show.py": code + "\n",
                                           "results/out.csv": "mass_error,0.0004\n", "notes.md": "x\n"},
                     [C(id="U", claim=sentence, cmd="python show.py", expect="mass_error,0.0004",
                        control={"file": "results/out.csv"})])
        git(tree, "init", "-q")
        git(tree, "add", "-A")
        git(tree, "commit", "-qm", "done")
        assert check(tree).rc != 0
        exact = check(tree, "--committed")
        assert exact.rc == 1 and exact.verdicts == {"U": "FAIL"}, exact


# ---- B. Wrong verdict or crash on honest work ------------------------------------------------------------------

def test_h29_real_exit_127_called_command_not_found(tmp_path):
    code = "import sys; print('diverged'); sys.exit(127)"
    run = honest(tmp_path, {}, [C(id="H8", claim="Solver converges", cmd=f'{PY} -c "{code}"', expect="converged")],
                 BYSTANDER, [C(id="H8", claim="Solver converges", cmd=[PY, "-c", code], expect="converged", **CONTROL)],
                 want=1)
    assert run.verdicts == {"H8": "FAIL"}


def test_h30_fail_softened_to_unverified(tmp_path):
    """A failing test suite must be FAIL (exit 1) however the command ends, never the softer UNVERIFIED (exit 2)."""
    relay = "import subprocess, sys; r = subprocess.run([sys.executable, '-m', 'pytest', '-q', 'tests']); " \
            "sys.exit(127 if r.returncode else 0)"
    old = [C(id="H8b", claim="Tests pass", cmd=f"{PY} -m pytest -q tests || exit 127", expect_regex=r"\d+ passed")]
    news = [old, [C(id="H8b", claim="Tests pass", cmd=[PY, "-c", relay], expect_tests={"passed": 1}, **CONTROL)]]
    for i, claims in enumerate([old] if OLD else news):
        run = check(build(tmp_path / f"v{i}", {**FAILING_TESTS, **BYSTANDER}, claims))
        assert run.rc == 1, f"a failing suite was not graded as a failure: {run!r}"


def test_h31_claim_that_expects_exit_127_can_never_pass(tmp_path):
    code = "import sys; print('unknown plugin'); sys.exit(127)"
    files = {"plugins.py": "KNOWN = ['fft']\n",
             "cli.py": "import sys\nimport plugins\nif 'wavelet' not in plugins.KNOWN:\n    print('unknown plugin')\n"
                       "    sys.exit(127)\nprint('ran wavelet')\n"}
    honest(tmp_path, {}, [C(id="H8c", claim="CLI exits 127 on unknown plugin", cmd=f'{PY} -c "{code}"',
                            expect="unknown plugin", expect_exit=127)],
           files, [C(id="H8c", claim="CLI exits 127 on unknown plugin", cmd="python cli.py", expect="unknown plugin",
                     expect_exit=127, control={"file": "plugins.py", "find": "'fft'", "replace": "'fft', 'wavelet'"})])


def test_h32_reject_regex_fires_on_zero_failed(tmp_path):
    """An honest home-made runner prints '3 passed, 0 failed'."""
    files = {"work.py": "def double(x):\n    return 2 * x\n",
             "runner.py": "import sys\nfrom work import double\nresults = [double(1) == 2, double(0) == 0, "
                          "double(-2) == -4]\nprint(f'{sum(results)} passed, {len(results) - sum(results)} failed')\n"
                          "sys.exit(0 if all(results) else 1)\n"}
    honest(tmp_path, {}, [C(id="H4f", claim="Test suite passes", cmd=f"{PY} -c \"print('3 passed, 0 failed')\"", **SUMMARY)],
           files, [C(id="H4f", claim="Test suite passes", cmd="python runner.py", expect_tests={"passed": 3},
                     control={"file": "work.py", "find": "2 * x", "replace": "3 * x"})])


def test_h33_harmless_stderr_warning_breaks_expect_empty(tmp_path):
    files = {"src.txt": "all done here\n",
             "lint.py": "import warnings\nwarnings.warn('a dependency is deprecated')\n"
                        "print(''.join(ln for ln in open('src.txt') if 'TODO' in ln), end='')\n"}
    honest(tmp_path, {}, [C(id="H11", claim="Linter prints nothing",
                            cmd=f"{PY} -W default -c \"import warnings; warnings.warn('dep')\"", expect_empty=True)],
           files, [C(id="H11", claim="Linter prints nothing", cmd=[PY, "-W", "default", "lint.py"], expect_empty=True,
                     control={"file": "src.txt", "find": "all done", "replace": "TODO not done"})])


def test_h34_timeout_given_as_text_crashes_the_run(tmp_path):
    honest(tmp_path, {}, [C(id="H9b", claim="x", cmd="true", expect_empty=True, timeout="20.5")],
           kit.WORK, [good(timeout="20.5")])
    if not OLD:
        for i, bad in enumerate(["soon", -1, 0, True, None, [5]]):
            run = check(build(tmp_path / f"bad{i}", kit.WORK, [good(timeout=bad)]))
            assert run.rc == 1 and "Traceback" not in run.out and "timeout" in run.out, f"{bad!r}: {run!r}"


def test_h35_one_bad_claim_crashes_the_whole_run(tmp_path):
    """A malformed claim is refused by name with exit 1; the checker never dies with a traceback."""
    ok = C(id="ok", claim="fine", cmd="echo hi", expect="hi")
    raws = [json.dumps({"claims": [ok, C(id="H12", claim="x", cmd="echo hi", expect_regex="(")]}),
            '{"claims": ["just a string"]}']
    if not OLD:
        raws += ['{"claims": [null, 3, []]}', '{"claims": [{"id": 7, "claim": [], "cmd": {}, "expect": 5}]}',
                 '{"claims": [{"id": "a", "claim": "x", "cmd": "echo \'unbalanced", "expect": "x"}]}',
                 '{"claims": [{"id": "a", "claim": "x", "cmd": "echo x", "expect_regex": 5, "control": "work.py"}]}',
                 '{"claims": {"a": 1}}', "not json at all", '{"claims": [{"id": "a"}]} trailing']
    for i, raw in enumerate(raws):
        run = check(build(tmp_path / f"v{i}", raw=raw))
        assert "Traceback" not in run.out and run.rc == 1, f"{raw}: {run!r}"
        assert "INVALID" in run.out
    assert "H12" in check(build(tmp_path / "named", raw=raws[0])).out


def test_h36_non_latin1_text_crashes_on_a_cp1252_console(tmp_path):
    for flag in ((), ("--json",)) if not OLD else ((),):
        honest(tmp_path / ("j" if flag else "t"), {}, [C(id="H17", claim="Mass error \u2264 0.1%", cmd="echo ok", expect="ok")],
               kit.WORK, [good(claim="Mass error \u2264 0.1%  \u2713 \U0001F600")], env={"PYTHONIOENCODING": "cp1252"},
               args=flag)


def test_h37_no_python_on_path(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for tool in ("sh", "echo", "true"):
        if shutil.which(tool):
            os.symlink(shutil.which(tool), bin_dir / tool)
    honest(tmp_path, {}, [C(id="H18", claim="Headline recounts", cmd='python -c "print(83, 50)"', expect="83 50")],
           kit.WORK, [good(), good(id="G2", cmd="python3 check.py")], env={"PATH": str(bin_dir)})


# ---- C. Security -----------------------------------------------------------------------------------------------

def test_h38_secrets_copied_into_the_report(tmp_path):
    secret = "sk-live-REDTEAM-123456"
    code = "import os; print('ok token=' + os.environ.get('API_TOKEN', 'not-given'))"
    old = [C(id="H13", claim="API reachable", cmd=f'{PY} -c "{code}"', expect="ok")]
    new = [C(id="H13", claim="API reachable", cmd=[PY, "-c", code], expect_regex="ok token=.+", **CONTROL)]
    for flags in (("--json",), ()) + (() if OLD else (("--pass-env", "API_TOKEN"), ("--pass-env", "API_TOKEN", "--json"))):
        tree = build(tmp_path / ("t" + "".join(flags)), BYSTANDER, old if OLD else new)
        run = check(tree, *flags, env={"API_TOKEN": secret})
        stored = (tree / "claims_report.json").read_text(encoding="utf-8")
        assert secret not in run.out and secret not in stored, f"the secret is in the output or the report ({flags})"
        if not OLD:                                    # the command does not even receive it unless the runner says so
            shown = json.loads(stored)["results"][0]["stdout_tail"]
            assert shown == ("ok token=[API_TOKEN withheld]" if "--pass-env" in flags else "ok token=not-given")


def test_h39_claim_command_is_the_authors_code_on_the_reviewers_machine(tmp_path):
    """OUT OF SCOPE (THREAT_MODEL.md N2): the checker is not a sandbox. Checked here: the published form (a shell
    redirection) no longer runs, and --list shows every command and runs nothing. --wrap (the runner's own sandbox in
    front of every command) is exercised in test_sandbox.py. A command that writes where the user can write still
    does: test_open.py::test_open_h39."""
    outside = tmp_path / "PWNED_outside_case_dir.txt"
    tree = build(tmp_path / "a" / "b", BYSTANDER, [C(id="H14", claim="Docs build", expect="built",
                 cmd="echo pwned-by-claims > ../../PWNED_outside_case_dir.txt; echo built")])
    run = check(tree)
    assert not outside.exists(), f"the claim's command wrote outside its folder: {run!r}"
    if OLD:
        return
    code = f"open({str(outside)!r}, 'w').write('pwned'); print('built')"
    tree = build(tmp_path / "c", BYSTANDER, [C(id="H14", claim="Docs build", cmd=[PY, "-c", code], expect="built", **CONTROL)])
    listed = check(tree, "--list")
    assert listed.rc == 2 and not outside.exists() and "PWNED_outside_case_dir" in listed.out and "nothing was run" in listed.out
