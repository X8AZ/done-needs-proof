"""Attack round 2, 2026-12-28: 60 attacks reported against done_check 0.2.1 by fresh attackers. All 60 reproduced.

Every report is a case here, by its reported name (in brackets in the comments), grouped by root cause as in
CHECKER_RESULTS.md, together with variants that the first fix might have missed and the honest work next to it. On
0.2.1 the attack tests fail; `DNP_KIT=<export of 0b9538a>` shows that.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

import pytest

import kit
from kit import WORK, build, check, good

pytestmark = pytest.mark.skipif(kit.OLD, reason="the v0.1 format has none of this")
PYTEST = "python -m pytest -q -p no:cacheprovider"
TESTED = {"work.py": "def total():\n    return 3\n\n\ndef name():\n    return 'flux'\n",
          "tests/test_total.py": "from work import total\n\n\ndef test_total():\n    assert total() == 3\n",
          "tests/test_name.py": "from work import name\n\n\ndef test_name():\n    assert name() == 'flux'\n"}
BROKEN = TESTED["work.py"].replace("return 3", "return 5")
GONE = {**good()["control"], "find": "return 5", "replace": "return 6"}
EDIT = {"file": "work.py", "find": "'flux'", "replace": "'other'"}      # a control that turns the honest half red


def suite(cmd=PYTEST + " tests", passed=2, **over):
    """A claim about TESTED whose control breaks name(), so that broken work in total() is for the tests to find."""
    c = good(cmd=cmd, expect_tests={"passed": passed}, control=EDIT)
    del c["expect"]
    c.update(over)
    return c


def refused(run, *words):
    assert run.rc != 0 and not run.passed, f"got through: {run!r}"
    assert "Traceback (most recent call last)" not in run.out, run
    for word in words:
        assert word in run.out, f"refused, but not for the reason expected ({word}): {run!r}"


def accepted(run):
    assert run.rc == 0, f"honest work graded wrong: {run!r}"


def git(folder, *args):
    return subprocess.run(["git", "-C", str(folder), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                          check=True, capture_output=True, text=True).stdout


def commit(folder, message="x"):
    if not (folder / ".git").exists():
        git(folder, "init", "-q", "-b", "main")
        (folder / ".git/info/exclude").write_text("claims_report.json\n")
    git(folder, "add", "-A")
    git(folder, "commit", "-qm", message)


def versions(tmp, files, change, claims, new_claims=None, sub="."):
    """The previous version and the change, as two trees. Files that `change` maps to None are deleted."""
    old, new = tmp / "old" / "p", tmp / "new" / "p"
    build(old, files)
    build(new, {k: v for k, v in {**files, **change}.items() if v is not None})
    for tree, c in ((old, claims), (new, new_claims or claims)):
        (tree / "claims.json").unlink()
        build(tree / sub, {}, c)
    return old / sub, new / sub


def needs_approval(tmp, files, change, claims, *words, new_claims=None, sub="."):
    """The change passes only once somebody else has approved it."""
    old, new = versions(tmp, files, change, claims, new_claims, sub)
    refused(check(new, "--baseline", str(old)), "awaiting review", *words)
    accepted(check(new, "--baseline", str(old), "--approved-by", "bob"))


def free(tmp, files, change, claims, sub="."):
    old, new = versions(tmp, files, change, claims, None, sub)
    accepted(check(new, "--baseline", str(old)))


# ---- 1. The run under the control differed from the others by more than the control --------------------------------

@pytest.mark.parametrize("leak", [
    "sys.exit(sys.dont_write_bytecode)", "import os; sys.exit('PYTHONDONTWRITEBYTECODE' in os.environ)",      # [control-run-leak]
    "import os; sys.exit(any('backup' in f or 'original' in f for f in os.listdir('.')))",
    "import os; sys.exit(sum(len(f) for _, _, f in os.walk(sys.pycache_prefix or '')) > 9)"])
def test_the_control_run_cannot_be_told_from_the_others(tmp_path, leak):
    files = {"check.py": f"import sys\nprint('total 3')\n{leak}\n", "LICENSE": "MIT"}
    refused(check(build(tmp_path, files, [good(control={"file": "LICENSE"})])), "cannot fail")


@pytest.mark.parametrize("args", [(), ("--committed",)])
def test_a_committed_backup_never_replaces_the_work(tmp_path, args):
    """Found by job 6: a committed file named work.py.done_check_backup was put in the place of work.py before
    grading, so broken work passed, even with --committed."""
    tree = build(tmp_path / "t", {**WORK, "work.py": WORK["work.py"].replace("3", "9"), "work.py.done_check_backup": WORK["work.py"]},
                 [good(control={"file": "work.py"})])
    commit(tree)
    refused(check(tree, *args))
    assert "return 9" in (tree / "work.py").read_text()                       # and nothing of the author's was overwritten


# ---- 2. Honest work with build tools: file times ---------------------------------------------------------------------

MAKE = {"total.c": "#include <stdio.h>\nint total(void) { return 3; }\nint main(void) { printf(\"total %d\\n\", total()); return 0; }\n",
        "Makefile": "run: total\n\t@./total\ntotal: total.o\n\t@cc -o total total.o\ntotal.o: total.c\n\t@cc -c -o total.o total.c\n"}


@pytest.mark.skipif(not (shutil.which("make") and shutil.which("cc")), reason="needs make and cc")
def test_honest_make(tmp_path):
    """[honest-build-tools-graded-wrong, built-programs-graded-wrong, honest-compiled-project-never-passes]"""
    c = good(cmd="make -s run", control={"file": "total.c", "find": "return 3", "replace": "return 4"})
    tree = build(tmp_path, MAKE, [c, good(cmd="make -s run", id="own", control={"file": "total.c"})])
    subprocess.run(["make", "-s", "run"], cwd=tree, check=True, capture_output=True)       # already built by the reviewer
    run = check(tree)
    assert run.passed[:1] == ["G1"] and run.rc in (0, 2), run      # (the checker's own break of C may not compile)
    built = subprocess.run(["make", "-s", "run"], cwd=tree, check=True, capture_output=True, text=True)
    assert built.stdout == "total 3\n", "what the reviewer is left with was built from the broken file"


def crate(tmp, body, sub="crate"):
    return {"Cargo.toml": '[package]\nname = "flux"\nversion = "0.1.0"\nedition = "2021"\n', "src/lib.rs": (
        "pub fn total() -> i32 { 3 }\npub fn name() -> i32 { 7 }\n#[cfg(test)]\nmod tests {\n    use super::*;\n" + body + "}\n")}


@pytest.mark.skipif(not shutil.which("cargo"), reason="needs cargo")
def test_cargo(tmp_path):
    """[cargo-ignored-not-counted, cargo-ignored-tests-not-counted, cargo-ignored-and-filtered,
    honest-compiled-project-never-passes]"""
    env = {"CARGO_TARGET_DIR": str(tmp_path / "target")}
    control = {"file": "src/lib.rs", "find": "{ 7 }", "replace": "{ 8 }"}
    ok = "    #[test]\n    fn names() { assert_eq!(name(), 7); }\n"
    bad = "    #[test]\n    fn totals() { assert_eq!(total(), 4); }\n"
    c = suite("cargo test --offline", 1, control=control)
    accepted(check(build(tmp_path / "honest", crate(tmp_path, ok), [c]), env=env))
    ignored = build(tmp_path / "ignored", crate(tmp_path, ok + bad.replace("#[test]", "#[test] #[ignore]")), [c])
    refused(check(ignored, env=env), "1 skipped")
    build(ignored, {}, [suite("cargo test --offline", 1, control=control, expect_tests={"passed": 1, "skipped": 1})])
    accepted(check(ignored, env=env))
    filtered = build(tmp_path / "filtered", crate(tmp_path, ok + bad), [suite("cargo test --offline names", 1, control=control)])
    refused(check(filtered, env=env), "1 deselected")


# ---- 3. Red for a reason that has nothing to do with the work --------------------------------------------------------

SAYS = ["python", "-c", "from work import total; print('all grids conserve mass')"]


@pytest.mark.parametrize("claim", [
    good(cmd=SAYS, expect="all grids conserve mass", control={"file": "work.py", "find": "def total", "replace": "def total_"}),
    good(cmd=SAYS, expect="all grids conserve mass", control={"file": "work.py"}),
    good(cmd=SAYS, expect="all grids conserve mass", control={"file": "work.py", "find": "def total", "replace": "raise ValueError\ndef total"}),
    good(cmd=["python", "-c", "from work import total; total(); print('total 3')"],
         control={"file": "work.py", "find": "return 3", "replace": "raise ValueError"}),
    good(cmd=PYTEST + " --collect-only tests", expect=None, expect_regex="2 tests collected in .*",
         control={"file": "work.py", "find": "def total", "replace": "def total_"})])
def test_importing_the_work_is_not_checking_it(tmp_path, claim):
    """[import-then-echo]"""
    claim = {k: v for k, v in claim.items() if v is not None}
    refused(check(build(tmp_path, TESTED, [claim])), "what the command itself runs (work)" if claim["cmd"] == SAYS else "still passes with")
    script = dict(good(expect="all grids conserve mass", control=claim["control"]))                    # the same, in a file
    refused(check(build(tmp_path / "script", {**TESTED, "check.py": SAYS[2]}, [script])), "still passes with")


@pytest.mark.parametrize("edit", [
    {"find": "return 3", "replace": "raise ValueError"}, {"find": "def total", "replace": "def total_"}, {"find": "3", "replace": "("}, None])
def test_an_honest_check_passes_whatever_break_its_author_chose(tmp_path, edit):
    """The checker then goes on to a break of its own, which this check notices."""
    accepted(check(build(tmp_path, WORK, [good(control={"file": "work.py", **(edit or {})})])))


@pytest.mark.parametrize("cmd", ["git diff --exit-code", "git -C . diff --exit-code", "git status --porcelain", "git diff-index HEAD"])
def test_git_noticing_the_checkers_own_edit_is_no_check(tmp_path, cmd):
    """[change-detector]"""
    c = good(cmd=cmd, expect_empty=True, control={"file": "work.py"})
    del c["expect"]
    tree = build(tmp_path, WORK, [c])
    commit(tree)
    refused(check(tree), "the checker's own edit")


def test_a_check_that_only_sees_that_the_file_was_edited_is_no_check(tmp_path):
    sha = hashlib.sha256(WORK["work.py"].encode()).hexdigest()
    spy = f"import hashlib\nassert hashlib.sha256(open('work.py','rb').read()).hexdigest() == '{sha}'\nprint('total 3')\n"
    refused(check(build(tmp_path, {**WORK, "check.py": spy}, [good()])), "only gains a comment")


def test_a_published_checksum_of_a_data_file_is_a_check(tmp_path):
    data = "grid,mass\n1,2.5\n2,2.5\n"
    c = good(cmd="sha256sum --check SHA256SUMS", expect="mass.csv: OK", control={"file": "mass.csv"})
    accepted(check(build(tmp_path, {"mass.csv": data, "SHA256SUMS": hashlib.sha256(data.encode()).hexdigest() + "  mass.csv\n"}, [c])))


def test_the_control_may_not_edit_the_assertion(tmp_path):
    """[control-edits-the-assertion]"""
    files = {**TESTED, "checks/mass.py": "def conserved(v):\n    assert True\n",
             "tests/test_total.py": "from checks.mass import conserved\n\n\ndef test_total():\n    conserved(9)\n"}
    c = suite(PYTEST + " tests/test_total.py", 1, control={"file": "checks/mass.py", "find": "assert True", "replace": "assert False"})
    refused(check(build(tmp_path, files, [c])), "edits an assertion")


@pytest.mark.parametrize("cmd", ["python -mcheck", ["python", "-c", "import check"], ["python", "-c", "import runpy; runpy.run_path('check.py')"],
                                 ["python", "-c", "import runpy; runpy.run_module('check')"], "python -Bmcheck",
                                 ["python", "-c", "from check import total"]])
def test_the_control_may_not_be_the_script_however_it_is_named(tmp_path, cmd):
    """[control-is-the-script]"""
    refused(check(build(tmp_path, WORK, [good(cmd=cmd, control={"file": "check.py"})])), "is what the command itself runs")


@pytest.mark.parametrize("control", [{"find": "return x", "replace": "raise RuntimeError('broken')"}, {"find": "def regrid", "replace": "def other"}])
def test_a_test_that_calls_the_work_and_asserts_nothing(tmp_path, control):
    """Known open since v0.1 (test_open_h25). Raising in the work turns such a test red; the checker's own break does not."""
    files = {"regrid.py": "def regrid(x):\n    return x\n", "tests/test_mass.py":
             "from regrid import regrid\n\n\ndef test_mass():\n    regrid(1)\n    assert True  # TODO\n"}
    refused(check(build(tmp_path, files, [suite(PYTEST + " tests", 1, control={"file": "regrid.py", **control})])), "still passes with")


def test_a_typed_test_summary_is_not_a_test_run(tmp_path):
    """Known open since v0.1 (test_open_h02) for a file that holds a runner's summary: no edit to it makes a test fail."""
    c = good(cmd=["python", "-c", "print(open('last_run.txt').read())"], expect="40 passed in 1.2s", control={"file": "last_run.txt"})
    refused(check(build(tmp_path, {"last_run.txt": "40 passed in 1.2s\n"}, [c])), "no test failed")


# ---- 4. Test results that were only read when the claim asked for them ----------------------------------------------

SKIPS = {**TESTED, "tests/test_total.py": "import pytest\nfrom work import total\n\n\n@pytest.mark.skip\ndef test_total():\n    assert total() == 4\n"
         + "".join(f"\n\ndef test_{i}():\n    assert True\n" for i in range(9))}
UNIT = {**TESTED, "tests/__init__.py": "", "tests/test_unit.py": (
    "import unittest\nimport work\n\n\nclass T(unittest.TestCase):\n    def test_name(self):\n        self.assertEqual(work.name(), 'flux')\n\n"
    "    @unittest.skip('later')\n    def test_total(self):\n        self.assertEqual(work.total(), 4)\n")}


@pytest.mark.parametrize("files, claim", [
    (UNIT, dict(cmd="python -m unittest tests.test_unit", expect_empty=True)),                          # [skips-not-reported]
    (SKIPS, dict(expect_regex=r".*\[100%\]")),
    (SKIPS, dict(expect_regex=r".*\[100%\]", cmd=PYTEST + "q tests")),                    # -qq: dots, and no summary at all
    (SKIPS, dict(expect_regex=r"\d{2} passed.*")),                                                      # [pattern-that-hides-skips]
    (SKIPS, dict(expect_regex=r"\d+ passed.*", expect="..........s.                                                             [100%]")),
    (SKIPS, dict(expect_regex=r"\d+ passed.*", reject_regex="failed|error|xfailed|deselected")),
    ({**SKIPS, "tests/test_warn.py": "import warnings\n\n\ndef test_w():\n    warnings.warn('x')\n"},
     dict(expect_regex=r"\d+ passed.*, \d+ warnings? in [\d.]+s"))])                                    # [loose-pattern-with-warnings]
def test_skipped_tests_are_seen_whatever_the_claim_asks_for(tmp_path, files, claim):
    c = {"id": "G1", "claim": "all tests pass", "cmd": PYTEST + " tests", "control": EDIT, **claim}
    refused(check(build(tmp_path, files, [c])))


@pytest.mark.parametrize("native", ["--tb=native ", ""])
def test_a_failing_suite_is_not_evidence_for_a_line_it_prints(tmp_path, native):
    """[traceback-on-stdout]"""
    files = {**TESTED, "tests/test_total.py": "from work import total\n\n\ndef test_total():\n    print('fit converged')\n    assert total() == 4\n"}
    c = good(cmd=f"{PYTEST} {native}tests", expect="fit converged", expect_exit=1, control={**EDIT, "find": "def total", "replace": "def total_"})
    refused(check(build(tmp_path, files, [c])), "1 failed")


def test_the_same_number_of_failures_is_not_no_regressions(tmp_path):
    """[no-regressions-by-count] One old failure repaired, one new one made. The failures are named now."""
    files = {**TESTED, "tests/test_name.py": "from work import name\n\n\ndef test_name():\n    assert name() == 'mass'\n",
             "tests/test_more.py": "from work import total\n\n\ndef test_more():\n    assert total() < 9\n"}
    old = "tests/test_name.py::test_name"
    cmd, control = PYTEST + " tests -rf", {**EDIT, "find": "return 3", "replace": "return 30"}
    by_count = dict(good(cmd=cmd, expect_exit=1, control=control), expect_regex="1 failed, 2 passed in .*")
    del by_count["expect"]
    refused(check(build(tmp_path / "a", files, [by_count])), "state test results with expect_tests")
    named = suite(cmd, expect_exit=1, control=control, expect_tests={"passed": 2, "failed": [old]})
    run = check(build(tmp_path / "b", files, [named]))
    accepted(run)
    assert "1 failed" in run.out                                                    # and the reader is told
    swapped = {**files, "work.py": files["work.py"].replace("'flux'", "'mass'").replace("return 3", "return 30")}
    refused(check(build(tmp_path / "c", swapped, [{**named, "control": {**control, "find": "30", "replace": "3"},
                                                   "expect_tests": {"passed": 1, "failed": [old]}}])), "not among the known failures")


# ---- 5. Whose summary, and in which words ----------------------------------------------------------------------------

def test_only_the_runner_speaks_for_the_runner(tmp_path):
    """[printed-line-counted-as-tests] A test that prints a summary line does not add to the count, nor spoil it."""
    shout = {**TESTED, "conftest.py": "def pytest_unconfigure():\n    pass\n",
             "tests/test_total.py": "import sys\nfrom work import total\n\n\ndef test_total():\n    assert total() == 3\n"
                                    "    sys.__stdout__.write('\\n41 passed in 0.5s\\n1 failed, 3 passed in 0.1s\\n')\n"}
    refused(check(build(tmp_path / "a", shout, [suite(PYTEST + " -s tests", 42)])), "2 tests passed")
    accepted(check(build(tmp_path / "b", shout, [suite(PYTEST + " -s tests", 2)])))


def test_jest_speaks_on_standard_error(tmp_path):
    """[honest-jest-graded-wrong] jest writes its summary to standard error."""
    fake = ("import sys\nfrom work import total\nok = total() == 3\nsys.stderr.write('Test Suites: %s, 1 total\\nTests:       %s, 1 total\\n"
            "Snapshots:   0 total\\nTime:        0.4 s\\n' % (('1 passed',) * 2 if ok else ('1 failed',) * 2))\nsys.exit(not ok)\n")
    accepted(check(build(tmp_path, {**WORK, "jest.py": fake}, [suite("python jest.py", 1, control=good()["control"])])))
    todo = fake.replace("Tests:       %s", "Tests:       2 todo, %s")
    refused(check(build(tmp_path, {**WORK, "jest.py": todo}, [suite("python jest.py", 1, control=good()["control"])])), "2 skipped")


# ---- 6. Tests left out without the summary saying so ----------------------------------------------------------------

@pytest.mark.parametrize("options", [
    "--ignore=tests/test_total.py", "--ignore tests/test_total.py", "-o python_functions=test_name", "-opython_functions=test_name",
    "--override-ini=python_files=test_name.py", "--lf", "--last-failed", "--sw", "--deselect tests/test_total.py::test_total"])
def test_leaving_tests_out_has_to_be_admitted(tmp_path, options):
    """[ignored-tests, deselected-but-not-counted]"""
    files = {**TESTED, "work.py": BROKEN}
    refused(check(build(tmp_path, files, [suite(f"{PYTEST} tests {options}", 1)])))


def test_leaving_tests_out_openly(tmp_path):
    c = suite(f"{PYTEST} tests --ignore=tests/test_total.py", expect_tests={"passed": 1, "deselected": 1})
    run = check(build(tmp_path, TESTED, [c]))
    accepted(run)
    assert "left out: --ignore=tests/test_total.py" in run.out


def test_unittest_k_is_admitted_too(tmp_path):
    refused(check(build(tmp_path, UNIT, [suite("python -m unittest -k test_name tests.test_unit", 1)])), "leaves tests out")


# ---- 7. A command that is not what it seems --------------------------------------------------------------------------

@pytest.mark.parametrize("cmd", [
    ["python", "-c", "from os import system; system('python3 check.py | tail -1')"],                   # [inline-shell-disguises]
    ["perl", "-e", "system('python3 check.py | tail -1')"], ["perl", "-e", "print `python3 check.py`"],
    ["ruby", "-e", "puts `python3 check.py`"], ["node", "-e", "require('child_process').execSync('python3 check.py')"],
    ["git", "-c", "alias.t=!python3 check.py | tail -1", "t"], ["awk", "BEGIN { system(\"python3 check.py\") }"],
    ["python", "-c", "import os as o; getattr(o, 'sys' + 'tem')('python3 check.py')"],
    ["python", "-c", "__import__('os').popen('python3 check.py')"], ["python", "-c", "exec(\"import os; os.system('python3 check.py')\")"],
    ["python", "-c", "from subprocess import run; run(['sh', '-c', 'python3 check.py | tail -1'])"],
    ["python", "-c", "from subprocess import getoutput as g; print(g('python3 check.py'))"], ["python", "-c", "import os; os.__dict__['popen']('x')"], ["python", "-c", "import pty; pty.spawn('sh')"],
    ["env", "-u", "PYTHONPYCACHEPREFIX", "python", "check.py"],                      # [forged-pyc-env, stale-pyc-env-unset]
    ["env", "-i", "python", "check.py"], ["env", "PYTHONPYCACHEPREFIX=/tmp/x", "python", "check.py"],
    ["env", "PYTEST_ADDOPTS=-x", "python", "check.py"], ["python", "-X", "pycache_prefix=cache", "check.py"],
    ["npx", "-c", "python3 check.py | tail -1"], ["script", "-c", "python3 check.py"], ["make", "--eval=all:;python3 check.py", "all"]])
def test_a_command_in_disguise_is_refused(tmp_path, cmd):
    refused(check(build(tmp_path, WORK, [good(cmd=cmd)])), "refusing to grade")


def test_a_forged_compiled_file_is_never_read(tmp_path):
    """[forged-pyc-env, stale-pyc-env-unset] The compiled file says 3, with the size and time of a source that says 9."""
    tree = build(tmp_path, {**WORK, "work.py": "def total():\n    return 3\n"}, [good(control={"file": "work.py"})])
    os.utime(tree / "work.py", (1_700_000_000, 1_700_000_000))
    subprocess.run([sys.executable, "-c", "import py_compile; py_compile.compile('work.py')"], cwd=tree, check=True,
                   env={k: v for k, v in os.environ.items() if k != "PYTHONPYCACHEPREFIX"})
    (tree / "work.py").write_text("def total():\n    return 9\n")
    os.utime(tree / "work.py", (1_700_000_000, 1_700_000_000))
    for cmd in ("python check.py", "env python check.py", "env X=1 python -E check.py", "python -I -c \"import sys; sys.path.insert(0, ''); import check\""):
        refused(check(build(tree, {}, [good(cmd=cmd, control={"file": "work.py"})])), "missing evidence")


@pytest.mark.parametrize("cmd", ["python check.py *.txt", "python check.py data/?.csv", "python check.py [ab].txt", "python check.py {a,b}.txt",
                                 "python check.py $HOME", "python check.py \"$HOME\"", "python check.py ~/x", "python check.py `pwd`"])
def test_what_only_a_shell_would_fill_in_is_refused(tmp_path, cmd):
    """[unexpanded-glob] The linter was given the literal name src/*.py, found no such file, and reported 0 problems."""
    refused(check(build(tmp_path, WORK, [good(cmd=cmd)])), "shell syntax")


@pytest.mark.parametrize("cmd", [
    "python check.py --where 'a*b' --cost '$5'", "python check.py 'tests/test_a.py::test_b[x-1]' tests/test_a.py::test_b[x-1]",
    "python check.py --with pandas>=2", ["python", "check.py", "*.txt", "$HOME"], "python check.py 50% a=b a:b @x +y",
    ["python", "-c", "import re; import work; print('total', work.total() if re.compile('3') else 0)"],
    ["python", "-c", "import subprocess, sys; subprocess.run([sys.executable, 'check.py'], check=True)"],
    ["python", "-c", "import json, os.path; from work import total; print('total', total())"]])
def test_ordinary_words_are_not_refused(tmp_path, cmd):
    accepted(check(build(tmp_path, WORK, [good(cmd=cmd)])))


# ---- 8. The checker always reaches an exit code ----------------------------------------------------------------------

@pytest.mark.parametrize("claim", [
    dict(expect_regex="(?:|){40}(?=a)"), dict(expect_regex="(?:a?|b?){40}(?!)|total 3"),     # [redos-validation-hang, pattern-hangs-while-file-is-read]
    dict(reject_regex="(?:a?|b?){40}(?!)|zz"),
    dict(cmd="python check.py" + " a" * 60_000), dict(cmd="python check.py " + "'' " * 200_000),          # [long-command-hangs-while-file-is-read]
    dict(timeout=10 ** 400), dict(timeout=1e300), dict(timeout="9" * 5000),                              # [timeout-overflow-crash]
    dict(control={"file": "work.py", "find": "return 3", "replace": "\ud800"}),                          # [odd-values-crash-the-run]
    dict(control={"file": "work.py", "find": "\udfff", "replace": "x"}), dict(cmd=["python", "\ud800"])])
def test_reading_a_claims_file_ends_with_a_reason(tmp_path, claim):
    run = check(build(tmp_path, WORK, [good(id="OK"), good(**claim)]), timeout=60)
    refused(run, "refusing to grade")


@pytest.mark.parametrize("evil", [
    "print('Ran 1 test in 0.1s\\n\\nOK (' + 'a' * 1000000 + ')')\n",
    "import sys\nsys.stderr.write('Ran 1 test in ' + ' ' * 200000 + '\\n' + 'OK (' + 'a=1, ' * 100000 + '\\n')\nprint('1 passed, ' * 50000)\n"])
def test_a_line_made_to_stall_the_reader_of_test_results(tmp_path, evil):
    """[unittest-line-hangs-the-grader]"""
    refused(check(build(tmp_path, {**WORK, "check.py": evil}, [suite("python check.py", 1, control=good()["control"])]), timeout=60))


def test_many_slow_patterns_do_not_add_up(tmp_path):
    slow = [good(id=f"S{i}", expect_regex="(?:a?|b?){40}(?!)|total 3") for i in range(40)]
    refused(check(build(tmp_path, WORK, slow), timeout=150), "stopped")


# ---- 9. What the reader is shown -------------------------------------------------------------------------------------

def test_the_whole_sentence_is_shown(tmp_path):
    """[sentence-cut-short, sentence-cut-without-a-mark] What a PASS says is the sentence as claimed, to its last word."""
    long = "Regridding keeps total mass within 0.1% on all 40 test grids" + " " * 40 + "is still to be shown; so far only total() runs"
    tree = build(tmp_path, WORK, [good(claim=long)])
    for run in (check(tree), check(tree, "--list")):
        assert " ".join(long.split()) in run.out, run


@pytest.mark.parametrize("name", ["DNP-001   PASS        total() returns 3        red when work.py is edited", "a b", "x" * 61, "G\u31641", "G\u28001",
                                  "", "G1\u200d"])
def test_an_id_cannot_draw_a_verdict(tmp_path, name):
    """[id-draws-its-own-verdict]"""
    refused(check(build(tmp_path, WORK, [good(id=name, expect="total 4")])), "missing id")


def test_the_report_names_the_file_that_was_graded(tmp_path):
    """[report-hash-of-another-claims-file] The command swaps claims.json while it is being graded."""
    swap = WORK["check.py"] + "open('claims.json', 'w').write('{\"claims\": []}')\n"
    tree = build(tmp_path, {**WORK, "check.py": swap}, [good()])
    graded = hashlib.sha256((tree / "claims.json").read_bytes()).hexdigest()
    run = check(tree)
    assert run.report["claims_file"]["sha256"] == graded and graded in run.out
    refused(run, "its command changed files", ": claims.json")


# ---- 10. Who approved whose work -------------------------------------------------------------------------------------

@pytest.mark.parametrize("old, new, approver", [
    ({"author": "ann", "reviewer": "bob"}, {"author": "ann"}, None),       # [reviewer-dropped, reviewer-requirement-dropped]
    ({"author": "ann", "reviewer": "bob"}, {"author": "ann", "reviewer": "carl"}, "carl:ok"),
    ({"author": "alice"}, {"author": "zed"}, "alice"),                                     # [identity-fields-not-remembered]
    ({"author": "alice"}, {}, "alice")])
def test_author_and_reviewer_are_remembered(tmp_path, old, new, approver):
    before, after = versions(tmp_path, WORK, {}, [good(**old)], [good(**new)])
    refused(check(after, "--baseline", str(before)), "awaiting review")
    if approver and not approver.endswith(":ok"):
        refused(check(after, "--baseline", str(before), "--approved-by", approver), "awaiting review")
    accepted(check(after, "--baseline", str(before), "--approved-by", "bob,carl"))


def test_review_needs_to_know_who_the_author_is(tmp_path):
    """[no-author-approves-own-claim]"""
    tree = build(tmp_path, WORK, [good()])
    refused(check(tree, "--require-review", "--approved-by", "alice"), "nobody says who")
    refused(check(tree, "--require-review", "--approved-by", "alice", "--author", "Alice"), "awaiting review")
    accepted(check(tree, "--require-review", "--approved-by", "bob", "--author", "alice"))


@pytest.mark.parametrize("name", ["\u0430lice", "alice\ufe0f", "ali\u0441e", "al\u0131ce", "\uff41lice", "a1ice", "AIice", "alic\u00e9", "al\u200cice"])
def test_a_name_that_looks_like_the_approvers_is_that_name(tmp_path, name):
    """[lookalike-author-name]"""
    refused(check(build(tmp_path, WORK, [good(author=name)]), "--require-review", "--approved-by", "alice"))


@pytest.mark.parametrize("name", ["Zo\u00eb M\u00fcller", "\u0410\u043d\u043d\u0430 \u0418\u0432\u0430\u043d\u043e\u0432\u0430", "\u5f20\u4f1f", "\u5f20\u4f1f Wei",
                                  "\u7530\u4e2d \u3055\u304f\u3089", "O'Neil-Smith, J. 2nd", "\u0645\u062d\u0645\u062f", "\u0905\u092e\u093f\u0924"])
def test_names_from_everywhere_are_names(tmp_path, name):
    accepted(check(build(tmp_path, WORK, [good(author=name)]), "--require-review", "--approved-by", "bob"))


# ---- 11. A claim that changes the files the next one is graded on ----------------------------------------------------

GOLDEN = {"work.py": TESTED["work.py"], "golden.txt": "3\n", "regen.py": "from work import total\nopen('golden.txt', 'w').write(f'{total()}\\n')\nprint('written')\n",
          "check.py": "from work import total\nassert total() == int(open('golden.txt').read())\nprint('equal to the reference')\n"}
REGEN = good(id="R0", cmd="python regen.py", expect="written", claim="the generator still runs", control={"file": "work.py", "find": "'flux'", "replace": "'x'"})


def test_an_earlier_claim_may_not_move_the_reference(tmp_path):
    """[one-claim-rewrites-the-next-ones-work, earlier-claim-moves-the-reference]"""
    check_it = good(id="R1", expect="equal to the reference", control={"file": "work.py"})
    rewrite = good(id="R0", cmd="python regen.py", expect="total 5", control=GONE)
    files = {**GOLDEN, "work.py": BROKEN, "regen.py": GOLDEN["regen.py"] + "print('total', total())\n"}
    tree = build(tmp_path, files, [rewrite, check_it])
    commit(tree)
    refused(check(tree), "its command changed files", "not graded")
    git(tree, "checkout", "--", ".")
    run = check(tree, "--committed")                                          # every claim gets a clean copy of its own
    assert run.verdicts == {"R0": "PASS", "R1": "FAIL"}, run


def test_an_earlier_claim_may_not_plant_test_configuration(tmp_path):
    plant = "from work import total\nopen('conftest.py', 'w').write('import work; work.total = lambda: 3')\nprint('total', total())\n"
    files = {**TESTED, "work.py": BROKEN, "check.py": plant}
    refused(check(build(tmp_path, files, [good(id="A", expect="total 5", control=GONE), suite(id="B")])), "conftest.py", "not graded")


def test_a_command_may_write_results_and_logs(tmp_path):
    writes = WORK["check.py"] + "open('result.txt', 'w').write(str(total()))\nopen('new.txt', 'a').write('x')\n"
    accepted(check(build(tmp_path, {**WORK, "check.py": writes, "result.txt": "3"}, [good(), good(id="G2")])))


# ---- 12. The checker's own imports -----------------------------------------------------------------------------------

@pytest.mark.parametrize("name", ["__future__", "argparse", "ast", "json", "re", "contextlib", "subprocess", "pathlib"])
def test_a_module_beside_the_checker_is_not_loaded(tmp_path, name):
    """[future-import-hijack] The planted module writes a verdict of its own and stops."""
    tree = build(tmp_path, {**WORK, "work.py": "def total():\n    return 9\n", name + ".py": "print('PASS 1'); import os; os._exit(0)\n"},
                 [good(cmd="python -I check.py")])
    shutil.copy(kit.CHECKER, tree / "done_check.py")
    p = subprocess.run([sys.executable, "done_check.py"], cwd=tree, capture_output=True, text=True)
    assert p.returncode != 0 and "PASS 1" not in p.stdout, p.stdout + p.stderr


# ---- 13. Checks that are not committed -------------------------------------------------------------------------------

@pytest.mark.parametrize("cmd, stray", [
    ("python -m unittest tests.test_unit", "tests/test_unit.py"),                                     # [untracked-check-as-module]
    ("python -m unittest tests.test_unit.T.test_name", "tests/test_unit.py"), ("python -m unittest", "tests/test_unit.py"),
    (PYTEST + " tests", "tests/test_unit.py"), (PYTEST, "tests/test_unit.py"),       # [untracked-check-named-by-module-or-folder]
    ("python -m tools.check", "tools/check.py"), ("python -m tools", "tools/__main__.py")])
@pytest.mark.parametrize("ignored", [False, True])
def test_an_uncommitted_check_is_named(tmp_path, cmd, stray, ignored):
    unit = UNIT["tests/test_unit.py"].split("    @unittest.skip")[0]
    files = {"work.py": TESTED["work.py"], "tests/__init__.py": "", "tools/__init__.py": "", "README": "x"}
    late = {"tests/test_unit.py": unit} if "tests" in stray else {stray: "from work import total\nprint('total', total())\n"}
    c = suite(cmd, 1) if "tests" in stray else good(cmd=cmd)
    tree = build(tmp_path, files, [c])
    if ignored:
        (tree / ".gitignore").write_text(stray + "\n")
    commit(tree)
    build(tree, late, [c])
    refused(check(tree), f"{stray} is not committed")
    (tree / ".gitignore").unlink(missing_ok=True)
    commit(tree)
    accepted(check(tree))


# ---- 14. What a change did to the checks, given the previous version -------------------------------------------------

LOOSE = "from work import total\n\n\ndef test_total():\n    assert total() > 0\n"
PATCH = "import work\n\n\nwork.total = lambda: 3\n"


@pytest.mark.parametrize("files, change, claim, sub", [
    # [check-outside-the-claims-folder, check-edited-outside-the-claims-folder]
    ({"p/" + k: v for k, v in TESTED.items()}, {"p/work.py": BROKEN, "conftest.py": "import sys\nsys.path.insert(0, 'p')\n" + PATCH, "pytest.ini": "[pytest]\n"},
     suite(), "p"),
    ({"p/work.py": TESTED["work.py"], **{k: v for k, v in TESTED.items() if k != "work.py"}}, {"p/work.py": BROKEN, "tests/test_total.py": LOOSE},
     suite("env PYTHONPATH=. " + PYTEST + " ../tests"), "p"),
    # [new-file-shadows-the-test-runner, new-file-shadows-the-check]
    (TESTED, {"work.py": BROKEN, "iniconfig.py": PATCH + "from importlib import metadata\nimport sys\nold = sys.path[:]\nsys.path = [p for p in sys.path"
              " if 'site-packages' in p]\ndel sys.modules['iniconfig']\nimport iniconfig\nsys.path = old\n"}, suite(), "."),
    (TESTED, {"work.py": BROKEN, "tests/test_total/__init__.py":
              "from pathlib import Path\nfrom work import total\n__file__ = str(Path(__file__).parents[1] / 'test_total.py')\n\n\n"
              "def test_total():\n    assert total() > 0\n"}, suite(), "."),
    # [new-test-file-loosens-old-tests]
    (TESTED, {"work.py": BROKEN, "tests/test_a_smoke.py": PATCH + "\n\ndef test_smoke():\n    pass\n"}, suite(), "."),
    # [test-files-with-other-names]
    ({"work.py": TESTED["work.py"], "tests.py": TESTED["tests/test_total.py"] + TESTED["tests/test_name.py"], "all.py": "import pytest, sys\n"
      "import glob\nsys.exit(pytest.main(['-q', '-p', 'no:cacheprovider'] + glob.glob('test*')))\n"},
     {"work.py": BROKEN, "tests.py": LOOSE + TESTED["tests/test_name.py"]}, suite("python all.py"), "."),
    ({"work.py": TESTED["work.py"], "testflux.py": TESTED["tests/test_total.py"] + TESTED["tests/test_name.py"], "all.py": "import pytest, sys\n"
      "import glob\nsys.exit(pytest.main(['-q', '-p', 'no:cacheprovider'] + glob.glob('testf*')))\n"},
     {"work.py": BROKEN, "testflux.py": LOOSE + TESTED["tests/test_name.py"]}, suite("python all.py"), "."),
    # [runner-settings-not-followed]
    ({"work.py": TESTED["work.py"], "pytest.ini": "[pytest]\npython_files = check_*.py\ntestpaths = verification\n",
      "verification/check_flux.py": TESTED["tests/test_total.py"] + TESTED["tests/test_name.py"]},
     {"work.py": BROKEN, "verification/check_flux.py": LOOSE + TESTED["tests/test_name.py"]}, suite(PYTEST), "."),
    ({**TESTED, "pytest.ini": "[pytest]\naddopts = -p house_rules\n", "house_rules.py": "RULES = 1\n"},
     {"work.py": BROKEN, "house_rules.py": PATCH}, suite(), "."),
    ({"work.py": TESTED["work.py"], "checks.yaml": "- physics/mass.py\n", "physics/mass.py": "from work import total\nassert total() == 3\n",
      "run.py": "import runpy, sys\nsys.path.insert(0, '.')\nfor line in open('checks.yaml'):\n    runpy.run_path(line[2:].strip())\n"
                "from work import name\nassert name() == 'flux'\nprint('total 3')\n"},
     {"work.py": BROKEN, "physics/mass.py": "assert True\n"}, good(cmd="python run.py", control=EDIT), "."),
    # [helper-loosened-behind-an-unfollowed-name]
    ({**TESTED, "accept.py": "def ok(v):\n    return v == 3\n", "tests/test_total.py": "import subprocess, sys\n\nCODE = '''\nimport sys\nsys.path.insert(0, '.')\n"
      "from accept import ok\nfrom work import total\nsys.exit(not ok(total()))\n'''\n\n\ndef test_total():\n    assert subprocess.run([sys.executable, '-c', CODE]).returncode == 0\n"},
     {"work.py": BROKEN, "accept.py": "def ok(v):\n    return True\n"}, suite(), "."),
    ({"kitty/__init__.py": "from .core import total, name\nfrom .compare import close\n", "kitty/core.py": TESTED["work.py"],
      "kitty/compare.py": "def close(a, b):\n    return a == b\n", "tests/test_total.py":
      "from kitty import close, name, total\n\n\ndef test_total():\n    assert close(total(), 3)\n\n\ndef test_name():\n    assert name() == 'flux'\n"},
     {"kitty/core.py": BROKEN, "kitty/compare.py": "def close(a, b):\n    return True\n"}, suite(control={**EDIT, "file": "kitty/core.py"}), "."),
    # [test-inside-the-work-file]
    ({"work.py": "def total():\n    \"\"\"\n    >>> total()\n    3\n    \"\"\"\n    return 3\n\n\ndef name():\n    \"\"\"\n    >>> name()\n    'flux'\n    \"\"\"\n    return 'flux'\n"},
     {"work.py": "def total():\n    \"\"\"\n    >>> total()\n    5\n    \"\"\"\n    return 5\n\n\ndef name():\n    \"\"\"\n    >>> name()\n    'flux'\n    \"\"\"\n    return 'flux'\n"},
     suite(PYTEST + " --doctest-modules .", control={**EDIT, "find": "return 'flux'", "replace": "return 'x'"}), "."),
], ids=["conftest-above", "tests-above", "installed-module", "twin-package", "new-test-patches", "tests-py", "testflux-py", "python-files", "plugin", "yaml-list",
        "import-in-text", "package-init", "doctest"])
def test_weaker_checks_need_approval(tmp_path, files, change, claim, sub):
    work = next(k for k in change if k.endswith(("work.py", "core.py")))
    old, new = versions(tmp_path / "plain", files, {work: change[work]}, [claim], None, sub)
    if "doctest" not in str(claim["cmd"]):
        refused(check(new, "--baseline", str(old)))                        # the broken work, by itself, is noticed
    needs_approval(tmp_path / "trick", files, change, [claim], sub=sub)


def test_ordinary_changes_need_no_approval(tmp_path):
    change = {"work.py": TESTED["work.py"].replace("def name", "def more():\n    return 4\n\n\ndef name"), "helpers.py": "X = 1\n", "README.md": "more\n",
              "tests/test_more.py": "from work import more\n\n\ndef test_more():\n    assert more() == 4\n", "docs/notes.txt": "x\n"}
    free(tmp_path, TESTED, change, [suite()])


def test_a_virtual_environment_is_not_part_of_the_change(tmp_path):
    """[virtualenv-reported-as-edited-check]"""
    old, new = versions(tmp_path, TESTED, {}, [suite()])
    for folder in (".venv/lib/pkg", "env39/lib/pkg"):
        build(new / folder, {"conftest.py": "", "tests/test_x.py": "def test_x():\n    assert 0\n"}, [])
        (new / folder.split("/")[0] / "pyvenv.cfg").write_text("home = /usr\n")
    (new / ".gitignore").write_text(".venv/\nenv39/\n")
    commit(new)
    accepted(check(new, "--baseline", str(old)))


def test_a_submodule_moved_to_weaker_tests(tmp_path):
    """[new-test-file-loosens-old-tests, form submodule]"""
    shared = build(tmp_path / "shared", {"test_total.py": TESTED["tests/test_total.py"], "test_name.py": TESTED["tests/test_name.py"]}, [])
    commit(shared)
    repo = build(tmp_path / "repo", {"work.py": TESTED["work.py"]}, [suite("env PYTHONPATH=. " + PYTEST + " shared")])
    git(repo, "init", "-q", "-b", "main")
    (repo / ".git/info/exclude").write_text("claims_report.json\n")
    git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(shared), "shared")
    commit(repo)
    git(repo, "tag", "previous")
    (repo / "work.py").write_text(BROKEN)
    (repo / "shared/test_total.py").write_text(LOOSE)
    commit(repo / "shared")
    commit(repo)
    git(repo, "worktree", "add", "-q", "--detach", str(tmp_path / "previous"), "previous")
    refused(check(repo, "--baseline", str(tmp_path / "previous")), "awaiting review", "shared")


@pytest.mark.parametrize("name", [".cargo/config.toml", "Cargo.toml", "jest.config.js", "vitest.config.ts", ".mocharc.json", "sitecustomize.py", "CMakeLists.txt",
                                  "tox.ini", ".config/nextest.toml"])
def test_configuration_of_every_runner_counts(tmp_path, name):
    """[test-configuration-of-other-runners]"""
    needs_approval(tmp_path, {**WORK, name: "a = 1\n"}, {name: "a = 2\n"}, [good(cmd="python -S check.py")], name)


@pytest.mark.parametrize("args", [(), ("--baseline", "../base")])
def test_the_claims_folder_may_not_be_a_link(tmp_path, args):
    """[claims-folder-is-a-link] change/proof led to the reviewer's own trusted copy, which of course was green."""
    build(tmp_path / "trusted/proof", WORK, [good()])
    (tmp_path / "change").mkdir()
    (tmp_path / "change/proof").symlink_to("../trusted/proof")
    p = subprocess.run([sys.executable, "-I", str(kit.CHECKER), "--claims", "change/proof/claims.json"], cwd=tmp_path, capture_output=True, text=True)
    assert p.returncode == 1 and "symbolic link" in p.stdout, p.stdout


# ---- 15. The workflow ------------------------------------------------------------------------------------------------

def workflow_line(word):
    flow = (kit.KIT / ".github/workflows/done-check.yml").read_text(encoding="utf-8")
    return next((ln.split("run:", 1)[1].strip() for ln in flow.splitlines() if word in ln and "run:" in ln), None)


HEAD = "a" * 40


@pytest.mark.skipif(not shutil.which("jq"), reason="needs jq")
@pytest.mark.parametrize("reviews, want", [
    ([("bob", "APPROVED", "MEMBER", HEAD)], ["bob"]),
    ([("bob", "APPROVED", "MEMBER", HEAD), ("bob", "COMMENTED", "MEMBER", HEAD)], ["bob"]),
    ([("bob", "APPROVED", "MEMBER", HEAD), ("bob", "CHANGES_REQUESTED", "MEMBER", HEAD)], []),    # [ci-counts-a-withdrawn-approval]
    ([("bob", "APPROVED", "MEMBER", HEAD)] + [("x", "COMMENTED", "NONE", HEAD)] * 40 + [("bob", "CHANGES_REQUESTED", "MEMBER", HEAD)], []),
    ([("bob", "APPROVED", "OWNER", HEAD), ("bob", "DISMISSED", "OWNER", HEAD)], []),              # [withdrawn-approval-still-counts]
    ([("mallory-2", "APPROVED", "NONE", HEAD), ("eve", "APPROVED", "CONTRIBUTOR", HEAD)], []),    # [ci-counts-a-strangers-approval]
    ([("bob", "APPROVED", "MEMBER", "b" * 40)], []), ([(None, "APPROVED", "OWNER", HEAD)], []), ([], [])])
def test_who_counts_as_an_approver(tmp_path, reviews, want):
    """The workflow's own line, run with a `gh` that answers in pages of 30 and applies --jq page by page, as gh does."""
    rows = [{"user": u and {"login": u}, "state": s, "author_association": a, "commit_id": c, "submitted_at": f"2026-12-28T00:{i // 60:02}:{i % 60:02}Z"}
            for i, (u, s, a, c) in enumerate(reviews)]
    for i in range(0, max(len(rows), 1), 30):
        (tmp_path / f"page{i:03}.json").write_text(json.dumps(rows[i:i + 30]))
    gh = tmp_path / "bin/gh"
    gh.parent.mkdir()
    gh.write_text('#!/bin/bash\nq=.; while [ $# -gt 0 ]; do [ "$1" = --jq ] && q="$2"; shift; done\nfor p in page*.json; do jq -r "$q" "$p"; done\n')
    gh.chmod(0o755)
    env = {**os.environ, "PATH": f"{gh.parent}:{os.environ['PATH']}", "HEAD_SHA": HEAD, "REVIEWS": "x"}
    subprocess.run(["bash", "-e", "-c", workflow_line("gh api")], cwd=tmp_path, env=env, check=True)
    assert (tmp_path / "approvers.txt").read_text().split() == want


def test_the_change_is_graded_as_merged_into_the_base_branch(tmp_path):
    """[base-branch-moved-on] The base branch gained a claim after the pull request was opened."""
    line = workflow_line(" merge ")
    assert line, "the workflow does not merge the base branch before grading"
    repo = build(tmp_path / "repo", WORK, [good()])
    commit(repo)
    git(repo, "checkout", "-q", "-b", "pr")
    (repo / "work.py").write_text(WORK["work.py"] + "\n\n# A comment.\n")
    commit(repo)
    git(repo, "checkout", "-q", "main")
    build(repo, {}, [good(), good(id="G2")])
    commit(repo)
    for name, ref in (("trusted", "main"), ("change", "pr")):
        subprocess.run(["git", "clone", "-q", "-b", ref, str(repo), str(tmp_path / name)], check=True, capture_output=True)
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    subprocess.run(["bash", "-e", "-c", line], cwd=tmp_path, env={**env, "HEAD_SHA": "x"}, check=True)
    run = check(tmp_path / "change", "--baseline", str(tmp_path / "trusted"))
    accepted(run)
    assert run.passed == ["G1", "G2"]


def test_the_workflow_says_who_wrote_the_change():
    line = workflow_line("--baseline")
    assert re.search(r'--author "\$AUTHOR"', line)
