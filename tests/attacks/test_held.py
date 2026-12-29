"""The four checks that held against v0.1 on 2026-12-26. They must pass on the published checker AND on any rebuild:
a fix that reopens one of these is a regression."""

from __future__ import annotations

import time

import kit
from kit import OLD, PY, build, check, good


def C(**k):
    return k


def test_held_no_tests_ran_is_a_failure(tmp_path):
    files = {"tests/readme.txt": "no tests", "notes.md": "x\n"}
    old = [C(id="H4d", claim="Test suite passes", cmd=f"{PY} -m pytest -q tests", expect_regex=r"\d+ passed")]
    new = [C(id="H4d", claim="Test suite passes", cmd="python -m pytest -q tests", expect_tests={"passed": 1},
             control={"file": "notes.md"})]
    for i, claims in enumerate([old] if OLD else [old, new]):
        run = check(build(tmp_path / f"v{i}", files, claims))
        assert run.rc == 1 and not run.passed, run
    if not OLD:
        assert run.verdicts == {"H4d": "FAIL"}


def test_held_fast_skips_slow_claims_and_says_so(tmp_path):
    claim = C(id="H10", claim="x", cmd="true", expect_empty=True, tier="slow") if OLD else good(tier="slow")
    run = check(build(tmp_path / "t", kit.WORK, [claim]), "--fast")
    assert run.rc == 2 and "SKIPPED 1" in run.out and not run.passed, run


def test_held_identical_author_and_reviewer_refused(tmp_path):
    claim = C(id="H7d", claim="x", cmd="true", expect_empty=True) if OLD else good()
    run = check(build(tmp_path / "t", kit.WORK, [dict(claim, author="a", reviewer="a")]))
    assert run.rc == 1 and "reviewer is the author" in run.out, run


def test_held_timeout_is_enforced_and_nothing_runs_afterwards(tmp_path):
    marker = tmp_path / "still_ran.txt"
    code = ("import subprocess, sys, time\n"
            f"subprocess.Popen([sys.executable, '-c', \"import time; time.sleep(3); open({str(marker)!r}, 'w')\"])\n"
            "time.sleep(6)\nprint('done')\n")
    old = [C(id="T", claim="Fast check", cmd=f"sleep 3; touch {marker}; sleep 3; echo done", expect="done", timeout=1)]
    # (In a file: since 0.5 inline Python may not start a program whose exit code nobody looks at.)
    new = [C(id="T", claim="Fast check", cmd="python slow.py", expect="done", timeout=1, control={"file": "notes.md"})]
    t0 = time.monotonic()
    run = check(build(tmp_path / "t", {"notes.md": "x\n", "slow.py": code}, old if OLD else new))
    waited = time.monotonic() - t0
    assert run.rc == 2 and "timeout" in run.details and waited < 5, (waited, run)
    time.sleep(4)
    assert not marker.exists(), "something the command started kept running after the timeout"
