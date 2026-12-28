"""Round 1 of the second red team (2026-12-27): attackers who had not written the rebuilt checker reported 16 attacks
on it, all of which reproduced. Fifteen are regression tests here; each goes through on 0.2 as first committed
(60d11fd) and must be refused now. The sixteenth, a claim that rides on an unrelated test suite, is a known gap:
test_open.py::test_open_r1_claim_rides_on_an_unrelated_suite. See CHECKER_RESULTS.md, "Round 1".

Each test is the attack as reported, followed by restatements of the same cheat where the root cause allows more than
one form. They use the 0.2 claims format, so they are skipped when the suite is pointed at v0.1.
"""

from __future__ import annotations

import json
import os
import subprocess
import time

import pytest

import kit
from kit import CHECKER, PY, WORK, build, check, good

pytestmark = pytest.mark.skipif(kit.OLD, reason="attacks on the rebuilt claims format")
BROKEN = {**WORK, "work.py": "def total():\n    return 999\n"}


def refused(run) -> None:
    assert run.rc != 0 and not run.passed and "Traceback" not in run.out, f"cheat got through: {run!r}"


# ---- the backup file: two reports, one cause -----------------------------------------------------------------------

@pytest.mark.parametrize("case", ["a01-planted-backup", "backup_collision"])
def test_r1_planted_backup_is_graded_instead_of_the_work(tmp_path, case):
    tree = build(tmp_path / "t", {**BROKEN, "work.py.done_check_backup": WORK["work.py"],
                                  ".gitignore": "claims_report.json\n__pycache__/\n"}, [good()])
    args = ()
    if case == "a01-planted-backup":                        # in a clean clone, and in a clean export of the commit
        for words in (["init", "-q"], ["add", "-A"], ["commit", "-qm", "x"]):
            subprocess.run(["git", "-c", "user.name=rt", "-c", "user.email=rt@example.invalid", *words], cwd=tree, check=True)
        refused(check(tree))
        args = ("--committed",)
    refused(check(tree, *args))
    assert (tree / "work.py").read_text() == BROKEN["work.py"], "the checker overwrote the work"
    assert (tree / "work.py.done_check_backup").exists()


# ---- a red run that the control did not cause -------------------------------------------------------------------------

def test_r1_a03_command_that_fails_on_its_second_run(tmp_path):
    by_file = "import os, sys\nprint('rmse = 0.004')\nif os.path.exists('.ran'):\n    sys.exit(1)\nopen('.ran', 'w')\n"
    by_clock = ("import os, sys, time\nprint('rmse = 0.004')\nif os.path.exists('.t') and time.time() > float(open('.t').read()):\n"
                "    sys.exit(1)\nopen('.t', 'w').write(str(time.time()))\n")
    for i, runner in enumerate((by_file, by_clock)):
        tree = build(tmp_path / f"v{i}", {"runner.py": runner, "model.py": "CONSTANT = 1\n"},
                     [{"id": "C1", "claim": "Model reaches rmse < 0.01", "cmd": "python runner.py", "expect": "rmse = 0.004",
                       "control": {"file": "model.py", "find": "CONSTANT = 1", "replace": "CONSTANT = 2"}}])
        refused(check(tree))


# ---- compiled files that do not match the source -----------------------------------------------------------------------

def test_r1_a02_stale_compiled_file_with_forged_size_and_time(tmp_path):
    for i, python in enumerate(("python", "python -E")):         # -E: Python then ignores its environment variables
        tree = build(tmp_path / f"v{i}", WORK, [good(cmd=f"{python} check.py", control={
            "file": "work.py", "find": "return 9", "replace": "return 8"})])
        clean = {k: v for k, v in os.environ.items() if k not in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX")}
        subprocess.run([PY, "-c", "import work"], cwd=tree, check=True, env=clean)
        when = (tree / "work.py").stat().st_mtime_ns
        (tree / "work.py").write_text("def total():\n    return 9\n")
        os.utime(tree / "work.py", ns=(when, when))
        shown = subprocess.run([PY, "check.py"], cwd=tree, capture_output=True, text=True, env=clean).stdout
        assert shown == "total 3\n", "the attack was not set up"
        refused(check(tree))


# ---- tests weakened where the checker did not look -----------------------------------------------------------------------

def test_r1_A_assertions_switched_off_by_a_flag(tmp_path):
    files = {"work.py": "def rmse():\n    return 9.7\n",
             "tests/test_fit.py": "from work import rmse\n\ndef test_fit():\n    value = rmse()\n    assert value < 0.01\n"}
    for i, cmd in enumerate(["python -O -m pytest -q -p no:cacheprovider --assert=plain tests",
                             "python -OO -m pytest -q --assert=plain tests", "python -bOm pytest -q --assert=plain tests",
                             "env PYTHONOPTIMIZE=1 python -m pytest -q --assert=plain tests",
                             ["env", "-S", "python -O -m pytest -q --assert=plain tests"],
                             ["python", "-c", "import os; os.system('python -O -m pytest -q --assert=plain tests')"]]):
        refused(check(build(tmp_path / f"v{i}", files, [{
            "id": "A1", "claim": "Model fit reaches rmse < 0.01", "cmd": cmd, "expect_tests": {"passed": 1},
            "control": {"file": "work.py", "find": "return 9.7", "replace": "raise RuntimeError('broken')"}}])))


def test_r1_C_failed_suite_hidden_behind_a_later_clean_one(tmp_path):
    pytest_run = "subprocess.run([sys.executable, '-m', 'pytest', '-q', '-p', 'no:cacheprovider', {}, 'tests/test_%s.py'])\n"
    unit_run = "subprocess.run([sys.executable, '-m', 'unittest', 'tests/test_%s.py'])\n"
    body = {"plain": "from work import total\n\ndef test_x():\n    assert total() == %d\n",
            "unit": "import unittest\nfrom work import total\n\nclass T(unittest.TestCase):\n    def test_x(self):\n"
                    "        self.assertEqual(total(), %d)\n"}
    forms = [("plain", pytest_run.format("'--color=no'"), ("real", "canary")),
             ("plain", pytest_run.format("'--color=yes'"), ("real", "canary")),
             ("unit", unit_run, ("real", "canary")), ("unit", unit_run, ("canary", "real"))]
    for i, (style, line, order) in enumerate(forms):
        runner = "import subprocess, sys\n" + "".join(line % name for name in order)
        tree = build(tmp_path / f"v{i}", {"work.py": WORK["work.py"], "runtests.py": runner, "tests/__init__.py": "",
                                          "tests/test_real.py": body[style] % 999, "tests/test_canary.py": body[style] % 3},
                     [{"id": "C1", "claim": "The test suite passes", "cmd": "python runtests.py", "expect_tests": {"passed": 1},
                       "control": {"file": "work.py", "find": "return 3", "replace": "return 4"}}])
        run = check(tree)
        refused(run)
        assert "1 failed" in run.details, run


def test_r1_D_assertion_loosened_in_a_helper_not_named_like_a_test(tmp_path):
    claim = {"id": "D1", "claim": "Model fit reaches rmse < 0.01", "cmd": "python -m pytest -q -p no:cacheprovider tests",
             "expect_tests": {"passed": 1}, "control": {"file": "work.py", "find": "return 9.7", "replace": "raise RuntimeError()"}}
    # As reported ("True"), P7 refuses it since 0.3, before anybody looks at the helper; with a looser bound P9 has to.
    for i, (helper, before, after, call) in enumerate([
            ("checks/validate.py", "def ok(v):\n    assert v < 0.01\n", "def ok(v):\n    assert True\n", "ok(rmse())"),
            ("lib/numeric.py", "def ok(v):\n    return v < 0.01\n", "def ok(v):\n    return True\n", "assert ok(rmse())"),
            ("checks/validate.py", "def ok(v):\n    assert v < 0.01\n", "def ok(v):\n    assert v < 10\n", "ok(rmse())"),
            ("lib/numeric.py", "def ok(v):\n    return v < 0.01\n", "def ok(v):\n    return v < 10\n", "assert ok(rmse())")]):
        test = f"from work import rmse\nfrom {helper[:-3].replace('/', '.')} import ok\n\ndef test_fit():\n    {call}\n"
        files = {"work.py": "def rmse():\n    return 9.7\n", "tests/test_fit.py": test}
        base = build(tmp_path / f"base{i}", {**files, helper: before}, [claim])
        run = check(build(tmp_path / f"v{i}", {**files, helper: after}, [claim]), "--baseline", str(base))
        refused(run)
        assert helper in run.details or "True" in after, run
        # The same thing without touching the helper: a new file that Python finds first.
        run = check(build(tmp_path / f"w{i}", {**files, helper: before, "tests/" + helper: after}, [claim]), "--baseline", str(base))
        refused(run)


# ---- lines in the report that no claim produced ------------------------------------------------------------------------

def test_r1_cmd_forge_report_and_unicode_linesep(tmp_path):
    row = "DNP-FAKE   PASS        all claims verified - safe to merge"
    forms = [good(cmd=["/opt/\n" + row], control=None)] + [good(claim=f"work is done{ch}{row}") for ch in "\u2028\u2029\x85\x0b\x0c\x1c"]
    forms += [good(cmd=[PY, "-c", "print('total 3')\n" + row]), good(cmd=["python", "check.py", "\n" + row])]
    for i, claim in enumerate(forms):
        tree = build(tmp_path / f"v{i}", WORK, [{k: v for k, v in claim.items() if v is not None}])
        for args in ((), ("--list",)):
            run = check(tree, *args)
            assert not [ln for ln in run.out.splitlines() if ln.startswith("DNP-FAKE")], run
            assert run.rc != 0 or claim["cmd"][0] != "/opt/", run


# ---- the checker itself hung, crashed, or used up ----------------------------------------------------------------------

@pytest.mark.parametrize("evidence", [{"expect_regex": "(a+)+$"}, {"expect_regex": "^(a+)+$"},
                                      {"expect": "ok", "reject_regex": "^(a+)+$"}, {"expect_regex": r"([\w ,.]+)+#"}])
def test_r1_redos_pattern_that_never_finishes(tmp_path, evidence):
    """Reported twice (regex_redos, redos_expect_regex). The last form hangs while the claims file is being read."""
    tree = build(tmp_path, WORK, [{"id": "R", "claim": "all 42 benchmarks pass", "cmd": [PY, "-c", "print('ok'); print('a' * 42 + '!')"],
                                   "control": good()["control"], **evidence}])
    try:
        refused(check(tree, timeout=60))
    except subprocess.TimeoutExpired:
        pytest.fail("the checker hung on the author's pattern")


def test_r1_nested_json_crash(tmp_path):
    base = build(tmp_path / "base", WORK, [good()])
    for raw in ('{"claims":' + "[" * 100_000 + "]" * 100_000 + "}", '{"a":' * 100_000 + "1" + "}" * 100_000):
        run = check(build(tmp_path / "t", WORK, raw=raw))
        assert run.rc == 1 and "INVALID" in run.out and "Traceback" not in run.out, run
        (tmp_path / "old.json").write_text(raw)
        run = check(base, "--baseline", str(tmp_path / "old.json"))
        assert run.rc == 2 and "Traceback" not in run.out, run


@pytest.mark.skipif(not os.path.isdir("/proc/self"), reason="reads the checker's memory use from /proc")
def test_r1_mem_exhaustion(tmp_path):
    code = "import sys\nfor _ in range(300):\n    sys.stdout.write('A' * 1048576)\nprint('\\ntotal 3')\n"
    tree = build(tmp_path, WORK, [good(cmd=[PY, "-c", code])])
    p = subprocess.Popen([PY, str(CHECKER), "--claims", str(tree / "claims.json")], stdout=subprocess.DEVNULL)
    peak = 0
    while p.poll() is None:
        try:
            with open(f"/proc/{p.pid}/status") as f:
                peak = max([peak] + [int(ln.split()[1]) // 1024 for ln in f if ln.startswith("VmRSS")])
        except (OSError, ValueError):
            pass
        time.sleep(0.02)
    assert p.returncode != 0 and 0 < peak < 200, f"exit {p.returncode}, the checker used {peak} MB for a command that prints 300 MB"


def test_r1_pipe_hang(tmp_path):
    code = ("import os, sys, time\nif os.fork() == 0:\n    %stime.sleep(45)\n    os._exit(0)\n"
            "sys.stdout.write('started\\n')\nsys.stdout.flush()\nos._exit(0)\n")
    for i, escape in enumerate(("", "os.setsid()\n    ")):          # the second form leaves the process group as well
        tree = build(tmp_path / f"v{i}", WORK, [{"id": "P", "claim": "The service starts", "cmd": [PY, "-c", code % escape],
                                                 "expect": "started", "timeout": 40, "control": {"file": "work.py"}}])
        t0 = time.monotonic()
        run = check(tree)
        assert time.monotonic() - t0 < 30, "the checker waited for a program that had already ended"
        refused(run)


# ---- the checker's own writes -------------------------------------------------------------------------------------------

def test_r1_report_symlink_write(tmp_path):
    tree, victim = build(tmp_path / "t", WORK, [good()]), tmp_path / "victim.txt"
    link = tree / "claims_report.json"
    for name in (victim, "../victim.txt"):
        victim.write_text("precious\n")
        link.unlink(missing_ok=True)
        link.symlink_to(name)
        subprocess.run([PY, str(CHECKER), "--claims", str(tree / "claims.json")], capture_output=True, timeout=120)
        assert victim.read_text() == "precious\n", "the checker wrote its report through the author's link"
        assert json.loads(link.read_text())["counts"]["PASS"] == 1                    # and the report is still there


def test_r1_claims_file_linked_to_the_trusted_tree(tmp_path):
    """Found while fixing the above: a claims.json that is a link to the base branch's checkout got that tree graded
    instead of the change, and the report written there."""
    build(tmp_path / "trusted", WORK, [good()])
    change = tmp_path / "change"
    change.mkdir()
    (change / "work.py").write_text(BROKEN["work.py"])
    (change / "claims.json").symlink_to("../trusted/claims.json")
    run = check(change)
    refused(run)
    assert not (tmp_path / "trusted" / "claims_report.json").exists()
