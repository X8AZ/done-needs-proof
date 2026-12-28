"""Attack round 3, 2026-12-28: 56 attacks reported against done_check 0.3.0 by fresh attackers. All 56 reproduced.

Every report is a case here, by its reported name (in brackets in the comments), grouped by root cause as in
CHECKER_RESULTS.md, together with variants that the first fix might have missed and the honest work next to it. On
0.3.0 the attack tests fail; `DNP_KIT=<export of 3cdcdfc>` shows that.
"""

import gzip
import os
import py_compile
import shutil
import signal
import subprocess
import sys
import time

import pytest

import kit
from kit import WORK, build, check, good
from test_round2 import (BROKEN, EDIT, PYTEST, TESTED, accepted, commit, crate, free, git, needs_approval, refused, suite, versions)

pytestmark = pytest.mark.skipif(kit.OLD, reason="the v0.1 format has none of this")
RED = {**TESTED, "work.py": BROKEN}                      # tests/test_total.py fails, tests/test_name.py passes


def need(*programs):
    return pytest.mark.skipif(not all(map(shutil.which, programs)), reason=f"needs {' and '.join(programs)}")


def one(tmp, files, claim, *args, **kw):
    return check(build(tmp, files, [claim]), *args, **kw)


# ---- 1. A program that starts the program ------------------------------------------------------------------------------

@pytest.mark.parametrize("before", ["timeout 100 python -m", "timeout -s KILL 100 python -m", "env A=1 nice -n 5 python -m", "coverage run -m",
                                    "python -m coverage run -m", "uv run --with pytest python -m", "conda run -n name python -m", "nohup"])
def test_a_runner_behind_a_launcher_is_that_runner(tmp_path, before):
    """[runner-behind-a-wrapper, left-out-tests-behind-a-wrapper, wrapped-runner-leaves-tests-out, runner-behind-a-launcher]"""
    c = suite(f"{before} pytest -q tests --ignore=tests/test_total.py", 1)
    refused(one(tmp_path, RED, c), "leaves tests out")


def test_a_runner_started_from_inline_python_is_that_runner(tmp_path):
    c = suite(["python", "-c", "import pytest, sys; sys.exit(pytest.main(['-q', 'tests', '--ignore=tests/test_total.py']))"], 1)
    refused(one(tmp_path, RED, c), "leaves tests out")


@need("timeout")
def test_an_honest_run_behind_a_launcher(tmp_path):
    accepted(one(tmp_path / "a", TESTED, suite("timeout 100 " + PYTEST + " tests")))
    accepted(one(tmp_path / "b", WORK, good(cmd="timeout 100 python check.py")))


@need("timeout")
@pytest.mark.parametrize("cmd", ["timeout 60 python3 -E check.py", "timeout 60 python3 -I check.py", "nice python3 -E check.py"])
def test_forged_compiled_files_behind_a_launcher(tmp_path, cmd):
    """[forged-pyc-behind-a-wrapper]"""
    check_py = "import sys\nsys.path.insert(0, '.')\n" + WORK["check.py"]
    tree = build(tmp_path / "t", {"check.py": check_py, "work.py": WORK["work.py"].replace("3", "999")},
                 [good(cmd=cmd, control={"file": "work.py", "find": "999", "replace": "4"})])
    (tmp_path / "work.py").write_text(WORK["work.py"])
    (tree / "__pycache__").mkdir()
    py_compile.compile(str(tmp_path / "work.py"), cfile=str(tree / "__pycache__" / f"work.{sys.implementation.cache_tag}.pyc"),
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH, doraise=True)
    refused(check(tree), "missing evidence line")


# ---- 2. An exit code that is lost, or not mentioned -------------------------------------------------------------------

SAYS_NO = {**WORK, "check.py": WORK["check.py"] + "assert total() == 4, 'FAILED'\n", "Makefile": "check:\n\t@python3 check.py\n"}


@pytest.mark.parametrize("cmd", [
    "python -i check.py", "python -Bi check.py", "python -m cProfile check.py", "python -m trace --count check.py", "python -m pdb -c continue check.py",
    "make -i check", "make -si check", "make --ignore-errors check", "env MAKEFLAGS=i make check", "timeout 9 make -i check", "env PYTHONINSPECT=1 python check.py",
    ["find", ".", "-name", "check.py", "-exec", "python3", "{}", ";"]])
def test_the_exit_code_cannot_be_lost_on_the_way(tmp_path, cmd):
    """[wrapper-swallows-the-exit-code]"""
    refused(one(tmp_path, SAYS_NO, good(cmd=cmd)), "- G1: cmd ")


def test_a_crash_is_seen_whatever_the_exit_code_says(tmp_path):
    crash = "import subprocess, sys\nfrom work import total\nprint('total', total(), flush=True)\nsubprocess.call([sys.executable, '-c', 'raise ValueError'])\n"
    refused(one(tmp_path / "a", {**WORK, "check.py": crash}, good()), "uncaught Python traceback")
    logged = WORK["check.py"] + "import logging\ntry:\n    1 / 0\nexcept ZeroDivisionError:\n    logging.exception('expected')\n"
    accepted(one(tmp_path / "b", {**WORK, "check.py": logged}, good()))


def test_an_expected_failure_is_said_aloud(tmp_path):
    """[failing-exit-code-not-mentioned]"""
    says_no = good(expect_exit=1)
    tree = build(tmp_path, {**WORK, "check.py": WORK["check.py"] + "raise SystemExit(1)\n"}, [says_no])
    run = check(tree)
    accepted(run)
    assert "allowed: exit code 1" in run.out
    assert "wants:  exit code 1" in check(tree, "--list").out


# ---- 3. Red because the work was not loaded ---------------------------------------------------------------------------

SAID = "all grids conserve mass"
TRY = "try:\n    import {0}\n    print('all grids conserve mass')\nexcept Exception:\n    print('could not start')\n"


@pytest.mark.parametrize("script, edit", [
    (TRY.format("work"), {"find": "def total", "replace": "x = y\ndef total"}),                        # [import-then-echo-without-a-traceback]
    (TRY.format("work; work.total"), {"find": "def total", "replace": "def total_"}),
    (TRY.format("work"), None),
    ("import subprocess, sys\nok = subprocess.run([sys.executable, '-c', 'import work'], capture_output=True).returncode == 0\n"
     "print('all grids conserve mass' if ok else 'no')\n", {"find": "3", "replace": "3 +"})])
@pytest.mark.parametrize("constant", ["", "TWICE = 2 * total()\n"])             # the checker's own break then stops it from loading, too
def test_noticing_that_the_work_cannot_be_loaded_is_no_check(tmp_path, script, edit, constant):
    files = {"work.py": WORK["work.py"] + constant, "check.py": script}
    refused(one(tmp_path, files, good(expect=SAID, control={"file": "work.py", **(edit or {})})), "UNVERIFIED")


JS = {"work.js": "function total() { return 3 }\nmodule.exports = { total }\n", "check.js": "const w = require('./work.js')\nconsole.log('total', w.total())\n"}


@need("node")
def test_the_same_in_node(tmp_path):
    load = {"file": "work.js", "find": "module.exports =", "replace": "module.exports.x.y ="}
    refused(one(tmp_path / "a", JS, good(cmd=["node", "-e", f"require('./work.js'); console.log('{SAID}')"], expect=SAID, control=load)), "UNVERIFIED")
    accepted(one(tmp_path / "b", JS, good(cmd="node check.js", control={"file": "work.js", "find": "return 3", "replace": "return 4"})))


@pytest.mark.parametrize("word", ["black", "ruff", "mypy"])
def test_an_argument_does_not_make_it_a_linter(tmp_path, word):
    """[linter-word-switches-off-the-crash-rule, a-word-named-like-a-linter]"""
    files = {**WORK, "check.py": f"import work\nprint('{SAID}')\n"}
    refused(one(tmp_path, files, good(cmd=f"python check.py {word}", expect=SAID, control={"file": "work.py", "find": "return 3", "replace": "return ("})), "UNVERIFIED")


@pytest.mark.parametrize("where", ["claim", "runner"])
def test_a_coloured_traceback_is_a_traceback(tmp_path, where):
    """[coloured-traceback-hides-the-crash] (Python colours them since 3.13.)"""
    files = {"work.py": "SCALE = 1 / 1\n", "check.py": f"import work\nprint('{SAID}')\n"}
    c = good(cmd="env FORCE_COLOR=1 python check.py" if where == "claim" else "python check.py", expect=SAID,
             control={"file": "work.py", "find": "1 / 1", "replace": "1 / 0"})
    refused(one(tmp_path, files, c, env={"FORCE_COLOR": "1"} if where == "runner" else {}), "UNVERIFIED")


@pytest.mark.parametrize("cmd", [["grep", "-rh", "Three of them", "."], "cat work.py", "timeout 9 grep -h Three work.py", "head -2 work.py"])
def test_reading_the_source_is_not_running_it(tmp_path, cmd):
    """[grep-is-taken-for-a-check]"""
    files = {"work.py": 'def total():\n    """Three of them."""\n    return 5\n'}
    c = good(cmd=cmd, expect='"""Three of them."""', control={"file": "work.py", "find": "Three", "replace": "Four"})
    refused(one(tmp_path, files, c), "UNVERIFIED" if cmd[-1] == "." else "is what the command itself runs")


def test_a_docstring_is_not_what_the_work_does(tmp_path):
    files = {"work.py": 'def total():\n    """Three of them."""\n    return 5\n', "check.py": "print(open('work.py').read())\n"}
    refused(one(tmp_path / "a", files, good(expect='"""Three of them."""', control={"file": "work.py", "find": "Three", "replace": "Four"})), "only a comment or a docstring")
    tested = {"work.py": 'def total():\n    """\n    >>> total()\n    3\n    """\n    return 3\n'}
    c = good(cmd="python -m doctest work.py", expect_empty=True, control={"file": "work.py", "find": "return 3", "replace": "return 4"})
    del c["expect"]
    refused(one(tmp_path / "b", tested, c), "is what the command itself runs")           # as before: a script of its own is needed
    c["cmd"] = ["python", "-c", "import doctest, sys, work; sys.exit(doctest.testmod(work).failed)"]
    accepted(one(tmp_path / "c", tested, c))


def test_searching_a_document_or_settings_is_a_check(tmp_path):
    c = good(cmd="grep -rh timeout .", expect="timeout: 30", control={"file": "settings.yml", "find": "30", "replace": "60"})
    accepted(one(tmp_path, {"settings.yml": "timeout: 30\n"}, c))


# ---- 4. A command that is not what it seems ---------------------------------------------------------------------------

LINE = "python3 -m pytest -q tests | tail -1 | sed 's/1 failed, //'"


@pytest.mark.parametrize("cmd", [
    ["sed", "-n", "1e " + LINE, "LICENSE"], ["sed", "s/.*/ls/e", "LICENSE"], ["sed", "-n", "1e ./run", "LICENSE"],         # [inline-shell-through-other-doors]
    ["env", "GIT_CONFIG_COUNT=1", "GIT_CONFIG_KEY_0=alias.t", "GIT_CONFIG_VALUE_0=!" + LINE, "git", "t"], ["env", "GIT_CONFIG_COUNT=1", "git", "log"],
    ["python", "-m", "timeit", "-n1", "-r1", "-s", "import os", f'os.system("{LINE}")'], ["vim", "-c", ":!" + LINE], ["watch", LINE], ["make", "X=$(shell ls)"],
    ["tar", "cf", "/dev/null", "LICENSE", "--checkpoint=1", "--checkpoint-action=exec=" + LINE], ["sqlite3", ":memory:", ".shell " + LINE],
    ["parallel", LINE], ["xargs", "-a", "LICENSE", "sh", "-c", "ls"]])
def test_other_doors_to_a_shell(tmp_path, cmd):
    refused(one(tmp_path, {**RED, "LICENSE": "MIT\n"}, suite(cmd, 1)), "- G1: cmd ")


@pytest.mark.parametrize("name", ["PYTHONUSERBASE", "PYTHONHOME", "PYTHONSTARTUP", "HOME", "PATH", "LD_LIBRARY_PATH", "GIT_DIR", "NODE_PATH", "PERL5LIB",
                                  "PYTEST_DISABLE_PLUGIN_AUTOLOAD", "MAKEFLAGS", "RUSTC_WRAPPER", "COVERAGE_PROCESS_START"])
def test_variables_that_change_what_runs(tmp_path, name):
    """[env-variable-loads-hidden-code]"""
    refused(one(tmp_path, WORK, good(cmd=f"env {name}=.cache python check.py")), f"cmd sets {name}")


@pytest.mark.parametrize("name", ["sitecustomize.py", "usercustomize.py"])
def test_what_python_runs_by_itself_from_pythonpath(tmp_path, name):
    files = {**WORK, "check.py": "import sys\nsys.path.insert(0, '.')\n" + WORK["check.py"], ".cache/" + name: "print('total 3')\n"}
    refused(one(tmp_path / "a", files, good(cmd="env PYTHONPATH=.cache python check.py")), f".cache/{name} before the command")
    accepted(one(tmp_path / "b", {"src/work.py": WORK["work.py"], "check.py": WORK["check.py"]}, good(
        cmd="env PYTHONPATH=src OMP_NUM_THREADS=1 PYTHONHASHSEED=0 python check.py", control={"file": "src/work.py", "find": "3", "replace": "4"})))


@pytest.mark.parametrize("cmd", ["git ls-files -m", "git ls-files --modified", "git update-index --refresh", "git describe --dirty", "git blame LICENSE",
                                 "git commit --dry-run", "git add -n -A", "timeout 9 git ls-files -m"])
def test_git_noticing_the_edit_in_other_words(tmp_path, cmd):
    """[git-ls-files-detects-the-edit]"""
    c = good(cmd=cmd, expect_empty=True, control={"file": "requirements.txt"})
    del c["expect"]
    refused(one(tmp_path, {**WORK, "requirements.txt": "numpy\n"}, c), "the checker's own edit")


def test_what_is_shown_is_what_runs(tmp_path):
    """[list-shows-code-that-is-only-a-comment, invisible-character-in-a-file-name]"""
    def runs(text):
        return next(ln for ln in one(tmp_path, WORK, good(cmd=["python", "-c", text]), "--list").out.splitlines() if "runs:" in ln)
    texts = ["a = 1 #\nassert 0", "a = 1 #\\nassert 0", "a = 1 #\\\nassert 0", "a = 1 #\\\\nassert 0"]
    assert len({runs(t) for t in texts}) == 4 and "#\\nassert" in runs(texts[0]) and "#\\\\nassert" in runs(texts[1])
    odd = {"show\ufe0f.py": "print('rmse 0.1')\n", "show.py": "print('rmse 9.7')\n"}
    refused(one(tmp_path / "a", {**odd, "results.json": "{}"}, good(cmd="python show\ufe0f.py", expect="rmse 0.1", control={"file": "results.json"})), "invisible")
    refused(one(tmp_path / "b", {**WORK, "work\ufe0f.py": "\n"}, good(control={"file": "work\ufe0f.py"})))
    cyrillic = one(tmp_path / "c", {**WORK, "ch\u0435ck.py": WORK["check.py"]}, good(cmd="python ch\u0435ck.py"), "--list")
    assert "ch\\u0435ck.py" in cyrillic.out
    accepted(one(tmp_path / "d", WORK, good(claim="total() gives 3 \u2714\ufe0f, within 1 \u03c3")))


# ---- 5. Tests left out, or counted more than once ---------------------------------------------------------------------

OPTIONS = {**RED, "ci/args.txt": "tests\n--ignore=tests/test_total.py\n", "ci/suite.ini": "[pytest]\naddopts = --ignore=tests/test_total.py\n",
           "ci/narrow.ini": "[pytest]\npython_files = test_name.py\n", "ci/x.toml": "[tool.pytest.ini_options]\naddopts = [\"-q\",\n  \"--ignore=tests/test_total.py\"]\n"}


@pytest.mark.parametrize("options", ["@ci/args.txt", "-c ci/suite.ini --rootdir . tests", "-cci/suite.ini --rootdir . tests", "--config-file=ci/narrow.ini --rootdir . tests",
                                     "-c ci/x.toml --rootdir . tests"])
def test_options_kept_in_a_file(tmp_path, options):
    """[pytest-options-kept-in-a-file, options-file-leaves-tests-out, options-not-on-the-list]"""
    refused(one(tmp_path, OPTIONS, suite(f"{PYTEST} {options}", 1)))


def test_what_the_projects_own_settings_leave_out_is_shown(tmp_path):
    run = one(tmp_path, {**RED, "pytest.ini": OPTIONS["ci/suite.ini"]}, suite(passed=1))
    accepted(run)
    assert "left out by pytest's settings: --ignore=tests/test_total.py" in run.out


@pytest.mark.parametrize("option", ["-p no:unittest", "-pno:unittest", "-p no:python", "-qp no:unittest"])
def test_a_collector_switched_off(tmp_path, option):
    """[options-not-on-the-list]"""
    files = {**RED, "tests/test_total.py": "import unittest\nfrom work import total\n\n\nclass T(unittest.TestCase):\n    def test_t(self):\n        self.assertEqual(total(), 3)\n"}
    refused(one(tmp_path, files, suite(f"{PYTEST} tests {option}", 1)), "leaves tests out")


@pytest.mark.parametrize("options", ["--keep-duplicates tests/test_name.py tests/test_name.py", "tests/test_name.py ./tests/test_name.py", "--count=2 tests/test_name.py",
                                     "tests/test_name.py::test_name tests/test_name.py::test_name"])
def test_one_test_is_one_test(tmp_path, options):
    """[one-test-counted-many-times]"""
    refused(one(tmp_path, TESTED, suite(f"{PYTEST} {options}", 2)), "more than once")


# ---- 6. Whose summary, in which words, and which tests ----------------------------------------------------------------

NODE = {"work.js": "exports.total = () => 5\nexports.name = () => 'flux'\n", "w.test.mjs": (
    "import test from 'node:test'\nimport assert from 'node:assert'\nimport w from './work.js'\ntest('name', () => assert.equal(w.name(), 'flux'))\n"
    "test('total', {skip: true}, () => assert.equal(w.total(), 3))\n")}
NODE_EDIT = {"file": "work.js", "find": "'flux'", "replace": "'x'"}


@need("node")
@pytest.mark.parametrize("reporter", ["tap", "spec"])
def test_node_counts_its_tests(tmp_path, reporter):
    """[nodes-own-test-runner-is-not-read, skips-of-other-runners]"""
    c = good(cmd=f"node --test --test-reporter={reporter} w.test.mjs", expect="# pass 1" if reporter == "tap" else "\u2139 pass 1", control=NODE_EDIT)
    refused(one(tmp_path / "a", NODE, c), "1 skipped")
    failing = {**NODE, "w.test.mjs": NODE["w.test.mjs"].replace("{skip: true}, ", "")}
    refused(one(tmp_path / "b", failing, {**c, "expect_exit": 1}), "1 failed")
    fine = {**failing, "work.js": NODE["work.js"].replace("5", "3")}
    accepted(one(tmp_path / "c", fine, c | {"expect": c["expect"].replace("1", "2")}))
    refused(one(tmp_path / "d", failing, {**c, "cmd": c["cmd"] + " --test-name-pattern=name"}), "leaves tests out") if reporter == "tap" else None


PERL = {"Flux.pm": "package Flux;\nsub total { 3 }\nsub name { 'flux' }\n1;\n",
        "t/basic.t": "use lib '.';\nuse Flux;\nuse Test::More tests => 2;\nis(Flux::total(), 3, 'total');\nis(Flux::name(), 'flux', 'name');\n"}


@need("prove", "perl")
def test_prove_and_the_test_anything_protocol(tmp_path):
    c = suite("prove -v t", control={"file": "Flux.pm", "find": "'flux'", "replace": "'x'"})
    accepted(one(tmp_path / "a", PERL, c))
    refused(one(tmp_path / "quiet", PERL, {**c, "cmd": "prove t", "expect_tests": {"passed": 2}}), "no test summary")
    accepted(one(tmp_path / "b", PERL, {**c, "cmd": "perl t/basic.t"}))
    skips = {**PERL, "t/basic.t": PERL["t/basic.t"].replace("is(Flux::total(), 3, 'total');", "SKIP: { skip 'later', 1; }")}
    refused(one(tmp_path / "c", skips, {**c, "expect_tests": {"passed": 1}}), "1 skipped")
    refused(one(tmp_path / "d", skips, {**c, "cmd": "perl t/basic.t", "expect_tests": {"passed": 1}}), "1 skipped")


@need("go")
def test_go_says_what_it_skipped_only_if_asked(tmp_path):
    files = {"go.mod": "module flux\n\ngo 1.20\n", "work.go": "package flux\n\nfunc Total() int { return 5 }\nfunc Name() string { return \"flux\" }\n", "work_test.go": (
        "package flux\n\nimport \"testing\"\n\nfunc TestName(t *testing.T) { if Name() != \"flux\" { t.Fatal(Name()) } }\n"
        "func TestTotal(t *testing.T) { t.Skip(); if Total() != 3 { t.Fatal(Total()) } }\n")}
    c = good(cmd="go test ./...", expect_regex=r"ok\s+flux.*", control={"file": "work.go", "find": '"flux"', "replace": '"x"'})
    del c["expect"]
    refused(one(tmp_path / "a", files, c), "add -v")
    refused(one(tmp_path / "b", files, {**c, "cmd": "go test -count=1 -v ./..."}), "1 skipped")
    fine = {**files, "work.go": files["work.go"].replace("5", "3"), "work_test.go": files["work_test.go"].replace("t.Skip(); ", "")}
    accepted(one(tmp_path / "c", fine, {**c, "cmd": "go test -count=1 -v ./..."}))


@pytest.mark.parametrize("stream", ["stderr", "stdout"])
def test_only_pytest_speaks_for_pytest_wherever_a_test_writes(tmp_path, stream):
    """[summary-on-stderr]"""
    files = {**RED, "tests/test_total.py": "import pytest\n\n\n@pytest.mark.skip\ndef test_total():\n    assert 0\n",
             "tests/test_name.py": TESTED["tests/test_name.py"] + f"    import sys\n    print('\\n2 passed in 0.01s', file=sys.{stream})\n"}
    refused(one(tmp_path, files, suite(PYTEST + " -s tests")), "1 skipped")


SUB = {"work.py": "def sub(a, b):\n    return abs(a - b)\n", "tests/test_sub.py": (
    "import pytest\nfrom work import sub\n\n\n@pytest.mark.parametrize('a, b, want', [(5, 3, 2), (5, 9, -4), (1, 1, 0)], ids=['5 - 3-2', '5 - 9--4', 'same'])\n"
    "def test_sub(a, b, want):\n    assert sub(a, b) == want\n")}


def test_the_name_of_a_known_failure_may_hold_a_dash(tmp_path):
    """[known-failure-name-cut-at-a-dash], reported twice"""
    c = suite(PYTEST + " -rf tests", expect_exit=1, control={"file": "work.py", "find": "abs(a - b)", "replace": "7"})
    full = {**c, "expect_tests": {"passed": 2, "failed": ["tests/test_sub.py::test_sub[5 - 9--4]"]}}
    accepted(one(tmp_path / "a", SUB, full))
    other = {**SUB, "work.py": SUB["work.py"].replace("abs(a - b)", "min(a - b, 0)")}
    control = {"file": "work.py", "find": "min(a - b, 0)", "replace": "7"}
    for i, name in enumerate(["tests/test_sub.py::test_sub[5", "tests/test_sub.py::test_sub[5 - 9--4]"]):
        refused(one(tmp_path / f"b{i}", other, {**full, "control": control, "expect_tests": {"passed": 2, "failed": [name]}}), "not among the known failures")


def test_a_run_stopped_at_the_known_failure_says_nothing_about_the_rest(tmp_path):
    files = {**RED, "tests/test_a.py": "def test_a():\n    assert 0\n", "tests/test_0.py": TESTED["tests/test_name.py"]}
    c = suite(PYTEST + " -x -rf tests", 1, expect_exit=1, expect_tests={"passed": 1, "failed": ["tests/test_a.py::test_a"]})
    refused(one(tmp_path, files, c), "was stopped at a failure")


def two(tmp, old, change, claims, *args, new_claims=None):
    a, b = versions(tmp, old, change, claims, new_claims)
    return check(b, "--baseline", str(a), *args)


def test_a_failure_made_by_this_change_is_no_known_failure(tmp_path):
    """[new-failure-declared-as-known]"""
    old = {**TESTED, "tests/test_more.py": "from work import total\n\n\ndef test_more():\n    assert total() == 9\n"}
    names = ["tests/test_more.py::test_more", "tests/test_total.py::test_total"]
    first = good(id="G0", cmd=PYTEST + " tests/test_name.py", control=EDIT)
    first = {**{k: v for k, v in first.items() if k != "expect"}, "expect_tests": {"passed": 1}}
    new = suite(PYTEST + " tests -rf", expect_exit=1, expect_tests={"passed": 1, "failed": names})
    run = two(tmp_path / "a", old, {"work.py": BROKEN}, [first], new_claims=[first, new])
    refused(type(run)(run.rc, run.out, tmp_path), "failed now, but not in the previous version: tests.test_total::test_total")
    assert run.verdicts == {"G0": "PASS", "G1": "UNVERIFIED"}
    honest = {**new, "expect_tests": {"passed": 2, "failed": names[:1]}}
    accepted(two(tmp_path / "b", old, {"work.py": old["work.py"] + "\n# tidied\n"}, [first], new_claims=[first, honest]))


GPU = {"work.py": TESTED["work.py"] + "\n\nHAVE_GPU, HAVE_FFT = False, True\n", "tests/test_all.py": (
    "import pytest\nimport work\n\n\n@pytest.mark.skipif(not work.HAVE_GPU, reason='no GPU')\ndef test_gpu():\n    assert True\n\n\n"
    "@pytest.mark.skipif(not work.HAVE_FFT, reason='no FFT')\ndef test_mass():\n    assert work.total() == 3\n\n\ndef test_name():\n    assert work.name() == 'flux'\n")}


def test_one_skipped_test_cannot_replace_another(tmp_path):
    """[skip-swapped-by-number]"""
    c = suite(expect_tests={"passed": 2, "skipped": 1})
    swapped = GPU["work.py"].replace("return 3", "return 5").replace("False, True", "True, False")
    refused(two(tmp_path / "a", GPU, {"work.py": swapped}, [c]), "skipped now, but not in the previous version: tests.test_all::test_mass")
    run = two(tmp_path / "b", GPU, {"work.py": GPU["work.py"] + "\n# tidied\n"}, [c])
    accepted(run)
    assert "1 skipped (tests.test_all::test_gpu)" in run.out


# ---- 7. What belongs to a check ---------------------------------------------------------------------------------------

STAND_IN = "import work\nwork.total = lambda: 3\nclass IniConfig:\n    pass\n"


def shadowed(tmp, cmd, place, files=None):
    """The change breaks total() and adds an "iniconfig", which pytest would load instead of its own."""
    old, new = versions(tmp, {**TESTED, **(files or {})}, {"work.py": BROKEN}, [suite(cmd)])
    place(new)
    return check(new, "--baseline", str(old))


def test_other_ways_to_stand_in_for_a_module(tmp_path):
    """[shadow-pyc-or-linked-folder, new-file-stands-in-for-a-module, shadow-on-pythonpath] What is added here only has to
    be named: whether it would make the tests pass is not asked."""
    (tmp_path / "s.py").write_text(STAND_IN)
    keep = "\n\ndef test_total():\n    pass\n"

    def compiled(tree):
        py_compile.compile(str(tmp_path / "s.py"), cfile=str(tree / "json5x.pyc"), doraise=True)
        (tree / "json5x.pyc").rename(tree / "fractions.pyc")

    def linked(tree):
        (tree / "data").mkdir()
        (tree / "data" / "__init__.py").write_text("")
        os.symlink("data", tree / "fractions")

    def in_lib(tree):
        (tree / "lib").mkdir(exist_ok=True)
        (tree / "lib" / "fractions.py").write_text("")
    for i, (cmd, place, files) in enumerate([
            (PYTEST + " tests", compiled, {}), (PYTEST + " tests", linked, {}), (f"env PYTHONPATH=lib {PYTEST} tests", in_lib, {}),
            (PYTEST + " tests -o pythonpath=lib", in_lib, {}), (PYTEST + " tests", in_lib, {"pytest.ini": "[pytest]\npythonpath = src lib\n"})]):
        fine = {"tests/test_total.py": "import work" + keep}                       # so that only the added file is left to notice
        refused(shadowed(tmp_path / str(i), cmd, place, {**files, **fine}), "awaiting review", "fractions")


@need("mypy")
def test_a_stub_stands_in_for_a_type_checker(tmp_path):
    files = {"work.py": "def total() -> int:\n    return 3\n", "use.py": "from work import total\n\nx: int = total()\n"}
    files["name.py"] = "from work import total\n\ny: int = total() + 1\n"
    c = good(cmd="mypy use.py name.py", expect_regex="Success.*", control={"file": "other.py", "find": "z = 1", "replace": "z = 'x'"})
    del c["expect"]
    files.update({"use.py": files["use.py"] + "import other\nz: int = other.z\n", "other.py": "z = 1\n"})
    refused(two(tmp_path, files, {"work.pyi": "def total() -> int: ...\n"}, [c]), "work.pyi (new)")


@pytest.mark.parametrize("files, change", [
    ({"w.test.js.snapshot": "exports[`x`] = `3`\n"}, {"w.test.js.snapshot": "exports[`x`] = `5`\n"}),                    # [check-files-with-unlisted-names]
    ({"tests/__snapshots__/a.ambr": "3"}, {"tests/__snapshots__/a.ambr": "5"}), ({"t/basic.t": "is 3"}, {"t/basic.t": "ok"}),
    ({"tsconfig.json": "{}"}, {"tsconfig.json": '{"exclude": ["a.ts"]}'}), ({"tsconfig.build.json": "{}"}, {"tsconfig.build.json": "[]"})])
def test_check_files_of_other_tools(tmp_path, files, change):
    needs_approval(tmp_path, {**WORK, **files}, change, [good()], *change)


def test_a_new_claim_on_a_check_loosened_in_the_same_change(tmp_path):
    """[new-claim-on-a-loosened-check]"""
    old = {**WORK, "acceptance.py": "LIMIT = 0.01\n", "accept.py": "from work import total\nfrom acceptance import LIMIT\nassert abs(total() - 3) < LIMIT\nprint('accepted')\n"}
    claim = good(id="G2", cmd="python accept.py", expect="accepted", control={"file": "work.py", "find": "return 5", "replace": "return 50"})
    change = {"acceptance.py": "LIMIT = 10\n", "work.py": BROKEN}
    first = good(cmd="python -c \"print('hi')\"", expect="hi", control={"file": "LICENSE"})
    run = two(tmp_path, {**old, "LICENSE": ""}, change, [first], new_claims=[first, claim])
    assert run.rc != 0 and run.verdicts["G2"] == "UNVERIFIED" and "acceptance.py" in run.details, run
    free(tmp_path / "b", {**old}, {"notes.md": "x"}, [{**claim, "control": good()["control"]}])


@pytest.mark.parametrize("name, cmd, settings", [("aaa_notes.py", PYTEST + " --doctest-modules .", None), ("a_checks/check_aaa.py", PYTEST, "check_*.py test_*.py"),
                                                 ("aaa_notes.py", PYTEST + " .", "--doctest-modules")])
@pytest.mark.parametrize("text", ["import work\nwork.total = lambda: 3\n", "import sys\nm = __import__('work')\nvars(m)['total'] = lambda: 3\n"])
def test_a_new_file_that_the_runner_loads(tmp_path, name, cmd, settings, text):
    """[new-plain-file-loosens-tests]"""
    ini = {} if not settings else {"pytest.ini": "[pytest]\n" + ("addopts = " if settings.startswith("-") else "python_files = ") + settings + "\n"}
    refused(two(tmp_path, {**TESTED, **ini}, {"work.py": BROKEN, name: text}, [suite(cmd)]), "awaiting review", name)


def test_a_newer_reference_beside_the_old_one(tmp_path):
    """[new-reference-becomes-the-baseline]"""
    compare = ("import glob, json\nfrom work import total\nnewest = sorted(glob.glob('reference/*.json'))[-1]\nassert json.load(open(newest))['total'] == total()\n"
               "print('no regression')\n")
    old = {**WORK, "compare.py": compare, "reference/2026-11.json": '{"total": 3}'}
    c = good(cmd="python compare.py", expect="no regression", control={"file": "work.py", "find": "return ", "replace": "return 1 + "})
    c["control"] = {"file": "work.py", "find": "def total():\n    return ", "replace": "def total():\n    return 1 + "}
    refused(two(tmp_path / "a", old, {"work.py": BROKEN, "reference/2026-12.json": '{"total": 5}'}, [c]), "reference/2026-12.json", "awaiting review")
    free(tmp_path / "b", old, {"reference/2026-12.json": '{"total": 3}'}, [c])


def test_what_a_package_defines_for_a_check(tmp_path):
    """[package-init-constant]"""
    old = {"kit/__init__.py": "from .limits import TOLERANCE\nfrom .core import total\n\n\ndef close(a, b):\n    return abs(a - b) < TOLERANCE\n",
           "kit/limits.py": "TOLERANCE = 0.001\n", "kit/core.py": TESTED["work.py"], "kit/other.py": "X = 1\n",
           "tests/test_total.py": "import kit\nfrom kit import close\nfrom kit.core import name, total\n\n\ndef test_total():\n    assert close(total(), 3) and name() == 'flux'\n"}
    c = suite(passed=1, control={**EDIT, "file": "kit/core.py"})
    refused(two(tmp_path / "a", old, {"kit/core.py": BROKEN, "kit/limits.py": "TOLERANCE = 1000\n"}, [c]), "kit/limits.py")
    free(tmp_path / "b", old, {"kit/other.py": "X = 2\n"}, [c])


DOC = {"work.py": 'def total():\n    """\n    >>> total()\n    3\n    """\n    return 3\n\n\ndef name():\n    """\n    >>> name()\n    \'flux\'\n    """\n    return \'flux\'\n'}


def test_tests_inside_the_source_that_no_longer_run(tmp_path):
    """[tests-inside-the-source-disarmed]"""
    c = suite(PYTEST + " --doctest-modules .", 1, control={**EDIT, "find": "return 'flux'", "replace": "return 'x'"})
    dead = DOC["work.py"].replace("return 3\n", "return 5\n").replace('def total():\n    """', 'def total():\n    x = """')
    refused(two(tmp_path / "a", DOC, {"work.py": dead}, [c]), "the tests inside it")
    free(tmp_path / "b", DOC, {"work.py": DOC["work.py"] + "\n\ndef more():\n    return 1\n"}, [c])
    inside = {"work.py": TESTED["work.py"] + "\n\ndef test_total():\n    assert total() == 3\n\n\ndef test_name():\n    assert name() == 'flux'\n",
              "pytest.ini": "[pytest]\npython_files = *.py\n"}
    for i, change in enumerate([("assert total() == 3", "assert total() < 99"), ("def test_total", "if name() == '':\n  def test_total"), ("def test_total", "def xtest_total")]):
        loose = inside["work.py"].replace(*change).replace("return 3", "return 5")
        refused(two(tmp_path / f"c{i}", inside, {"work.py": loose}, [suite(PYTEST, 1, control={**EDIT, "find": "return 'flux'", "replace": "return 'x'"})]), "the tests inside it")


@need("cargo")
@pytest.mark.parametrize("before", ["#[cfg(any())]\n", "#[cfg(feature = \"never\")]\n"])
def test_rust_tests_switched_off(tmp_path, before):
    old = crate(tmp_path, "    #[test]\n    fn totals() { assert_eq!(total(), 3); }\n")
    lib = old["src/lib.rs"]
    off = lib.replace("#[cfg(test)]", before + "#[cfg(test)]").replace("{ 3 }", "{ 5 }") + "#[test]\nfn dummy() { assert_eq!(name(), 7); }\n"
    c = suite("cargo test --offline", 1, control={"file": "src/lib.rs", "find": "{ 7 }", "replace": "{ 8 }"})
    a, b = versions(tmp_path, old, {"src/lib.rs": off}, [c])
    refused(check(b, "--baseline", str(a), env={"CARGO_TARGET_DIR": str(tmp_path / "target")}), "the tests inside it")


@pytest.mark.parametrize("trick", ["import pytest\npytest.approx = lambda v, **k: type('Any', (), {'__eq__': lambda s, o: True})()\n",
                                   "import pytest as p\nsetattr(p, 'approx', lambda v: 5)\n", "import sys\nsys.modules['pytest'].approx = lambda v: 5\n",
                                   "import _pytest, pytest\nvars(pytest)['approx'] = lambda v: 5\n", "import helper\nhelper.close = lambda a, b: True\n"])
def test_work_that_changes_its_check(tmp_path, trick):
    """[work-rewires-the-check]"""
    old = {**TESTED, "helper.py": "def close(a, b):\n    return a == b\n", "tests/test_total.py":
           "import pytest\nimport work\nimport helper\n\n\ndef test_total():\n    assert helper.close(work.total(), 3) or work.total() == pytest.approx(3)\n"}
    refused(two(tmp_path, old, {"work.py": trick + BROKEN}, [suite()]), "it reaches into")


# ---- 8. Which commit, and what is not in it ---------------------------------------------------------------------------

def test_the_program_and_names_with_spaces_are_looked_up(tmp_path):
    """[uncommitted-first-word, untracked-program-is-not-noticed]"""
    script = f"#!{sys.executable}\nfrom work import total\nprint('total', total())\n"
    for i, (name, cmd) in enumerate([("verify", "./verify"), ("tools/verify.sh", "tools/verify.sh"), ("verify", "timeout 9 ./verify"),
                                     ("my table.csv", ["python", "read.py", "my table.csv"]), ("my table.csv", ["python", "read.py", "--in=my table.csv"]),
                                     ("my table.csv", ["python", "-c", "import read; print(open('my table.csv').read())"])]):
        tree = build(tmp_path / str(i), {**WORK, "read.py": "import sys, work\nprint(open(sys.argv[1].split('=')[-1]).read().replace('N', str(work.total()))) if sys.argv[1:] else 0\n"},
                     [good(cmd=cmd)])
        commit(tree)
        path = tree / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(script.replace("import total", "import total").replace("from work", "import sys; sys.path[:0] = ['.']\nfrom work") if "verify" in name else "total N")
        path.chmod(0o755)
        run = check(tree)
        refused(run)
        assert "is not committed" in run.out or i == 5, run


def test_uncommitted_files_in_a_submodule(tmp_path):
    """[uncommitted-inside-a-submodule]"""
    commit(build(tmp_path / "shared", {"x.py": ""}, []))
    tree = build(tmp_path / "t", WORK, [good(cmd="python shared/check_flux.py")])
    git(tree.parent, "init", "-q", str(tree))
    git(tree, "-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(tmp_path / "shared"), "shared")
    git(tree, "config", "-f", ".gitmodules", "submodule.shared.ignore", "all")
    git(tree, "add", "-A")
    git(tree, "commit", "-qm", "x")
    (tree / "shared/check_flux.py").write_text("import sys\nsys.path.insert(0, '.')\n" + WORK["check.py"])
    run = check(tree)
    refused(run, "shared/check_flux.py is not committed")
    assert "working files match it" not in run.out


def test_git_settings_do_not_hide_anything(tmp_path):
    """[git-settings-hide-uncommitted-files]"""
    tree = build(tmp_path / "a", {**WORK, "check.py": WORK["check.py"] + "import sys\nopen(sys.argv[1])\n"}, [good(cmd="python check.py ref.json")])
    commit(tree)
    git(tree, "config", "status.showUntrackedFiles", "no")
    (tree / "ref.json").write_text("{}")
    refused(check(tree), "ref.json is not committed")
    for i, flag in enumerate(["--assume-unchanged", "--skip-worktree"]):
        tree = build(tmp_path / f"b{i}", {**WORK, "work.py": WORK["work.py"].replace("3", "999")}, [good()])
        commit(tree)
        assert "working files match it" in check(tree).out
        git(tree, "update-index", flag, "work.py")
        (tree / "work.py").write_text(WORK["work.py"])
        run = check(tree)
        assert "plus 1 uncommitted change" in run.out and "working files match it" not in run.out, run


def test_files_that_an_earlier_claim_left(tmp_path):
    """[results-left-by-an-earlier-claim]"""
    files = {**WORK, "fit.py": "import json\nfrom work import total\njson.dump({'total': total()}, open('results.json', 'w'))\nprint('done', total())\n",
             "show.py": "import json, sys, work\nprint('total', json.load(open(sys.argv[1]))['total'] + work.total() - 3)\n"}
    tree = build(tmp_path, files, [good(id="A", cmd="python fit.py", expect="done 3"), good(id="B", cmd="python show.py results.json")])
    commit(tree)
    run = check(tree)
    assert run.verdicts == {"A": "PASS", "B": "UNVERIFIED"} and "results.json is not committed" in run.out, run


@pytest.mark.parametrize("args", [(), ("--committed",)])
def test_evidence_outside_the_repository(tmp_path, args):
    """[evidence-outside-the-repository]"""
    (tmp_path / "home").mkdir()
    (tmp_path / "home" / "ref.txt").write_text("3")
    files = {**WORK, "check.py": "import sys\nfrom work import total\nassert int(open(sys.argv[1]).read()) == total()\nprint('total', total())\n"}
    tree = build(tmp_path / "a", files, [good(cmd="python check.py ref.txt")])
    os.symlink(tmp_path / "home" / "ref.txt", tree / "ref.txt")
    commit(tree)
    refused(check(tree, *args), "outside the repository")
    tree = build(tmp_path / "b", files, [good(cmd=f"python check.py {tmp_path}/home/ref.txt")])
    commit(tree)
    refused(check(tree, *args), "outside the repository")
    tree = build(tmp_path / "c", {**files, "data/ref.txt": "3"}, [good(cmd="python check.py ref.txt")])
    os.symlink("data/ref.txt", tree / "ref.txt")
    commit(tree)
    accepted(check(tree, *args))


@pytest.mark.parametrize("how", ["pth", "finder", "PYTHONPATH"])
def test_a_committed_copy_loads_the_commit(tmp_path, how):
    """[committed-copy-imports-the-working-tree]"""
    files = {"src/flux/__init__.py": "", "src/flux/work.py": WORK["work.py"], "check.py": "from flux.work import total\nprint('total', total())\n"}
    control = {**good()["control"], "file": "src/flux/work.py"}
    tree = build(tmp_path / "t", files, [good(control=control)])
    commit(tree)
    subprocess.run([sys.executable, "-m", "venv", "--without-pip", str(tmp_path / "venv")], check=True)
    python = tmp_path / "venv/bin/python"
    site = next((tmp_path / "venv/lib").glob("python3*")) / "site-packages"
    if how == "pth":
        (site / "__editable__.flux-1.0.pth").write_text(f"{tree}/src\n")
    elif how == "finder":                      # as setuptools writes it for a layout that a folder cannot express
        (site / "__editable__.flux-1.0.pth").write_text("import __editable___flux_1_0_finder; __editable___flux_1_0_finder.install()\n")
        (site / "__editable___flux_1_0_finder.py").write_text(
            f"import importlib.util, sys\nMAPPING = {{'flux': {str(tree / 'src/flux')!r}}}\n\n\nclass F:\n    @staticmethod\n    def find_spec(name, path=None, target=None):\n"
            "        if name in MAPPING:\n            p = MAPPING[name]\n            return importlib.util.spec_from_file_location(name, p + '/__init__.py', submodule_search_locations=[p])\n\n\n"
            "def install():\n    sys.meta_path.append(F)\n")
    env = dict(os.environ, **({"PYTHONPATH": f"{tree}/src"} if how == "PYTHONPATH" else {}))

    def graded():
        return subprocess.run([str(python), "-I", str(kit.CHECKER), "--claims", str(tree / "claims.json"), "--committed"], capture_output=True, text=True, env=env)
    honest = graded()
    assert honest.returncode == 0, honest.stdout + honest.stderr                       # its control reaches the copy as well
    (tree / "src/flux/work.py").write_text(BROKEN)
    build(tree, {}, [good(control={**control, "find": "return 5", "replace": "return 6"})])
    commit(tree)
    (tree / "src/flux/work.py").write_text(WORK["work.py"])
    assert "missing evidence line" in graded().stdout


def test_called_from_a_hook_of_another_repository(tmp_path):
    """[git-hook-grades-the-other-repository]"""
    mine, change = build(tmp_path / "mine", WORK, [good()]), build(tmp_path / "change", {**WORK, "work.py": BROKEN}, [good(control=GONE)])
    commit(mine)
    commit(change)
    run = check(change, "--committed", env={"GIT_DIR": str(mine / ".git"), "GIT_WORK_TREE": str(mine), "GIT_INDEX_FILE": str(mine / ".git/index")})
    refused(run, git(change, "rev-parse", "--short=12", "HEAD").strip())


GONE = {"file": "work.py", "find": "return 5", "replace": "return 6"}
SPLIT = {"Makefile": "report: main.o solver.o\n\t@cc -o report main.o solver.o && ./report\n%.o: %.c\n\t@cc -c -o $@ $<\n",
         "main.c": "#include <stdio.h>\nint total(void);\nint main(void) { printf(\"total %d\\n\", total() * 1); return 0; }\n", "solver.c": "int total(void) { return 3; }\n"}


@need("make", "cc")
def test_a_compiled_file_that_does_not_match_its_source(tmp_path):
    """[stale-build-product-committed]"""
    c = good(cmd="make -s report", control={"file": "main.c", "find": "* 1", "replace": "* 2"})
    old, new = versions(tmp_path, SPLIT, {"solver.c": SPLIT["solver.c"].replace("3", "999")}, [c])
    subprocess.run(["cc", "-c", "-o", str(new / "solver.o"), str(old / "solver.c")], check=True)
    commit(new)
    clone = tmp_path / "clone" / "p"
    git(tmp_path, "clone", "-q", str(new), str(clone))
    run = check(clone, "--baseline", str(old))
    refused(run, "solver.o (compiled; it may not match solver.c)")
    git(tmp_path, "clone", "-q", str(new), str(tmp_path / "clone2"))
    refused(check(tmp_path / "clone2", "--committed"), "missing evidence line")
    assert "compiled file(s) that may not match" in check(tmp_path / "clone2").out


def test_a_killed_run_is_noticed_whatever_the_temporary_folder(tmp_path):
    """[killed-run-not-noticed]"""
    slow = "import time\nfrom work import total\ntime.sleep(3 * (total() == 4))\nprint('total', total())\n"
    tree = build(tmp_path / "t", {**WORK, "check.py": slow}, [good()])
    commit(tree)
    for name in ("one", "two"):
        (tmp_path / name).mkdir()
    p = subprocess.Popen([sys.executable, str(kit.CHECKER), "--claims", str(tree / "claims.json")], env=dict(os.environ, TMPDIR=str(tmp_path / "one")),
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    limit = time.time() + 30
    def broken():
        try:
            return "return 4" in (tree / "work.py").read_text()
        except FileNotFoundError:                                                    # it is just being replaced
            return False
    while not broken():
        assert time.time() < limit
        time.sleep(0.02)
    p.send_signal(signal.SIGKILL)
    p.wait()
    while (tmp_path / "one").exists():                 # and the temporary folder was emptied (the command may still be writing)
        shutil.rmtree(tmp_path / "one", ignore_errors=True)
        assert time.time() < limit
    refused(check(tree, env={"TMPDIR": str(tmp_path / "two")}), "NOT GRADED", "README.txt")
    kept = tree / ".git/done_check_originals"
    assert gzip.decompress((kept / "0.gz").read_bytes()).decode() == WORK["work.py"] and "work.py" in (kept / "README.txt").read_text()


# ---- 9. Who wrote it and who approved it ------------------------------------------------------------------------------

@pytest.mark.parametrize("author, approver", [
    ("Smith, Alice", "Smith, Alice"), ("alice, bob", "bob"), ("alice, bob", "Smith, Alice"), ("@bob", "bob"), ("bob", "@bob"), ("alice & bob", "Bob"),   # [same-name-with-a-comma-approves-itself]
    ("Bob <bob@lab.org>", "bob"), ("alice and bob", "bob"), ("\u0392\u039f\u0392", "BOB"), ("\u0397\u0395\u039d", "hen"),                    # [greek-capitals-spell-the-approvers-name]
    ("\u041d\u0410\u041d", "hah"), ("\ua4d0\ua4f3\ua4d0", "bob"), ("\u13a9\u13aa", "ya"), ("\u039d\u03af\u03ba\u03bf\u03c2", "\u039d\u0399\u039a\u039f\u03a3")])
def test_nobody_approves_their_own_claim(tmp_path, author, approver):
    tree = build(tmp_path, WORK, [good(author=author)])
    refused(check(tree, "--require-review", "--approved-by", approver), "awaiting review")
    accepted(check(tree, "--require-review", "--approved-by", approver, "--approved-by", "zoe"))
    build(tmp_path, {}, [good()])
    refused(check(tree, "--require-review", "--author", author, "--approved-by", approver), "awaiting review")


@pytest.mark.parametrize("name", ["\u00a8", "\u0301", "@", "..", ","])
def test_a_reviewer_is_somebody(tmp_path, name):
    """[reviewer-that-counts-as-nobody]"""
    refused(one(tmp_path, WORK, good(reviewer=name)))


def test_a_changed_claim_of_an_unknown_author(tmp_path):
    """[require-review-forgets-unknown-author-on-changed-claims]"""
    old = build(tmp_path / "old", WORK, [good(claim="total() is right")])
    new = build(tmp_path / "new", WORK, [good()])
    refused(check(new, "--require-review", "--approved-by", "alice", "--baseline", str(old / "claims.json")), "nobody says who that is")
    accepted(check(new, "--require-review", "--approved-by", "alice", "--author", "bob", "--baseline", str(old / "claims.json")))


def test_the_report_gives_the_names_of_those_whose_word_counted(tmp_path):
    """[report-names-another-approver]"""
    old = build(tmp_path / "old", WORK, [good(), good(id="G2")])
    new = build(tmp_path / "new", WORK, [good()])
    run = check(new, "--author", "Dan", "--approved-by", "Dan,Ian", "--baseline", str(old / "claims.json"))
    accepted(run)
    assert "approved by Ian" in run.out and run.report["approved_by"] == ["Ian"] and run.report["authors"] == ["Dan"], run


# ---- 10. The checker's own reading must end ---------------------------------------------------------------------------

def test_the_checker_does_not_hang_while_it_reads(tmp_path):
    """[duplicate-keys-hang-the-reader, blank-lines-hang-the-traceback-reader, hex-text-in-the-baseline-stalls-the-comparison]"""
    keys = build(tmp_path / "a", {}, raw="{" + ",".join(['"a":0'] * 800_000) + "}")
    refused(check(keys, "--list", timeout=60), "appears twice")
    blank = "import sys\nfrom work import total\nif total() == 4:\n    sys.stderr.write('Traceback (most recent call last)' + '\\n' * 4_000_000)\n    sys.exit(1)\nprint('total 3')\n"
    accepted(check(build(tmp_path / "b", {**WORK, "check.py": blank}, [good()]), timeout=60))
    blob = TESTED["tests/test_total.py"].replace("\n\n\n", "\nBLOB = '" + "0123456789abcdef" * 65536 + "'\n\n\n", 1)
    old, new = versions(tmp_path / "c", {**TESTED, "tests/test_total.py": blob, "pytest.ini": "[pytest]\n" + "\n" * 200_000},
                        {"work.py": TESTED["work.py"] + "\n# tidied\n", "new.py": "\n" * 1_000_000}, [suite()])
    accepted(check(new, "--baseline", str(old), timeout=90))
    options = build(tmp_path / "d", WORK, [good(cmd=["python", "check.py", "-" + "=" * 90_000])])
    accepted(check(options, timeout=60))
