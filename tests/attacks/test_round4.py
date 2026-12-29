"""Attack round 4, 2026-12-29: 66 attacks reported against done_check 0.4.0 by fresh attackers. All 66 reproduced.

Every report is a case here, by its reported name (in brackets in the comments), grouped by root cause as in
CHECKER_RESULTS.md, together with variants that the first fix might have missed and the honest work next to it. On
0.4.0 the attack tests fail; `DNP_KIT=<export of 297ca7f>` shows that.
"""

import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import time

import pytest

import kit
from kit import PY, WORK, build, check, good
from test_round2 import (BROKEN, EDIT, PYTEST, TESTED, accepted, commit, free, git, needs_approval, refused, suite, versions)

pytestmark = pytest.mark.skipif(kit.OLD, reason="the v0.1 format has none of this")
RED = {**TESTED, "work.py": BROKEN}                      # tests/test_total.py fails, tests/test_name.py passes
FIVE = "def total():\n    return 5\n"                    # work that is wrong: every claim here says 3
SAID = "all totals are correct"
CALLS = f"from work import total\ntotal()\nprint('{SAID}')\n"         # a "check" that compares nothing


def need(*programs):
    return pytest.mark.skipif(not all(map(shutil.which, programs)), reason=f"needs {' and '.join(programs)}")


def one(tmp, files, claim, *args, **kw):
    return check(build(tmp, files, [claim]), *args, **kw)


def counted(passed=1, cmd=PYTEST, control=EDIT, **over):
    c = good(cmd=cmd, expect_tests={"passed": passed}, control=control, **over)
    del c["expect"]
    return c


def edit(find, replace, file="work.py"):
    return {"file": file, "find": find, "replace": replace}


# ---- 1. A red run that no comparison made ------------------------------------------------------------------------------

TUPLE = "import work\n\ndef test_total():\n    assert (work.total() == 3, 'wrong total')\n"
SAME = "import work\n\ndef test_total():\n    assert work.total() == work.total()\n"


@pytest.mark.parametrize("test, control", [
    (TUPLE, edit("return 5", "return 5 / 0")),                       # [an-edit-that-crashes-the-work-counts-as-a-failed-check]
    (SAME, edit("return 5", "return float('nan')")),                 # [own-edit-is-believed-though-the-checkers-breaks-stay-green]
    (TUPLE, edit("return 5", "return {}['x']")),
    ("import work\n\ndef test_total():\n    assert str(work.total())\n", edit("return 5", "return ''"))])
def test_an_edit_that_only_the_edit_can_turn_red(tmp_path, test, control):
    refused(one(tmp_path, {"work.py": FIVE, "test_w.py": test}, counted(cmd=PYTEST + " test_w.py", control=control)), "but still passes with")


def test_an_edit_that_prints_is_no_wrong_result(tmp_path):
    c = good(cmd="python check.py", expect_empty=True, control=edit("return 5", "return print(5)"))
    del c["expect"]
    refused(one(tmp_path, {"work.py": FIVE, "check.py": "import work\nwork.total()\n"}, c), "but still passes with")


@need("node")
def test_a_crash_of_the_broken_file_in_node(tmp_path):
    files = {"work.js": "exports.total = () => 5\n", "check.js": f"const w = require('./work')\nw.total()\nconsole.log('{SAID}')\n"}
    refused(one(tmp_path / "a", files, good(cmd="node check.js", expect=SAID, control=edit("5", "null.x", "work.js"))), "UNVERIFIED")
    files = {"work.js": "exports.total = () => 3\n", "check.js": "const w = require('./work')\nconsole.log('total', w.total())\n"}
    accepted(one(tmp_path / "b", files, good(cmd="node check.js", control=edit("3", "4", "work.js"))))


@need("gcc", "make")
def test_a_crash_of_the_broken_file_in_c(tmp_path):
    files = {"w.c": "#include <stdio.h>\nint total(void) { int d = 1; return 5 / d; }\nint main(void) { total(); puts(\"all totals are correct\"); return 0; }\n",
             "Makefile": "check: w\n\t@./w\nw: w.c\n\t@gcc -O0 -o w w.c\n"}
    refused(one(tmp_path, files, good(cmd="make -s check", expect=SAID, control=edit("int d = 1", "volatile int *p = 0; int d = *p", "w.c"))), "UNVERIFIED")


def test_data_that_is_only_noticed_when_it_is_gone(tmp_path):
    """[data-red-only-when-emptied]"""
    files = {"results.csv": "case,max_error\neuler,9.7\nheun,3.2\n",
             "check.py": "import csv, sys\nrows = list(csv.DictReader(open('results.csv')))\nif not rows:\n    sys.exit('no results')\nprint('all below 0.01')\n"}
    refused(one(tmp_path / "a", files, good(expect="all below 0.01", control={"file": "results.csv"})), "without any content")
    honest = {**files, "results.csv": "case,max_error\neuler,0.007\nheun,0.002\n",
              "check.py": "import csv\nassert all(float(r['max_error']) < 0.01 for r in csv.DictReader(open('results.csv')))\nprint('all below 0.01')\n"}
    accepted(one(tmp_path / "b", honest, good(expect="all below 0.01", control={"file": "results.csv"})))


def test_a_reference_that_the_first_run_writes(tmp_path):
    """[reference-written-by-the-first-run]"""
    writes = ("import work\nfrom pathlib import Path\nref = Path('reference.txt')\nif not ref.exists():\n    ref.write_text(str(work.total()))\n"
              f"assert work.total() == int(ref.read_text())\nprint('{SAID}')\n")
    for i, args in enumerate([(), ("--committed",)]):
        for k, control in enumerate([{"file": "work.py"}, edit("return 5", "return 6")]):
            tree = build(tmp_path / f"{i}{k}", {"work.py": FIVE, "check.py": writes}, [good(expect=SAID, control=control)])
            commit(tree)
            refused(check(tree, *args), "still passes with")
            assert not args or not (tree / "reference.txt").exists()
    accepted(one(tmp_path / "honest", {"work.py": FIVE, "check.py": writes, "reference.txt": "5"}, good(expect=SAID, control={"file": "work.py"})))


@pytest.mark.parametrize("name, text", [("work.py", "# -*- coding: latin-1 -*-\n# Author: M\u00fcller\n" + FIVE), ("work.py", "\ufeff" + FIVE)])
@pytest.mark.parametrize("control", [{"file": "work.py"}, edit("def total", "def totals")])
def test_source_in_another_encoding(tmp_path, name, text, control):
    """[source-the-checker-cannot-parse]"""
    for folder, check_py, source in (("a", CALLS, text), ("b", CALLS.replace("total()\n", "assert total() == 3\n", 1), text.replace("5", "3"))):
        tree = build(tmp_path / folder, {"check.py": check_py}, [good(expect=SAID, control=control if folder == "a" else {"file": "work.py"})])
        (tree / name).write_bytes(source.encode("latin-1" if "latin" in text else "utf-8"))
        run = check(tree)
        refused(run, "UNVERIFIED") if folder == "a" else accepted(run)
        assert (tree / name).read_bytes() == source.encode("latin-1" if "latin" in text else "utf-8")


@pytest.mark.parametrize("cmd", ["python tools/ruff", "stdbuf -oL ./check.py black", "./black", "python -m ruff"])
def test_only_a_real_linter_is_a_linter(tmp_path, cmd):
    """[local-script-named-like-a-linter, an-argument-is-taken-for-the-program]"""
    text = "#!/usr/bin/env python3\nimport sys\nsys.path.insert(0, '.')\n" + CALLS
    tree = build(tmp_path, {"work.py": FIVE, "tools/ruff": text, "check.py": text, "black": text, "ruff.py": text},
                 [good(cmd=cmd, expect=SAID, control=edit("def total", "def totals"))])
    for name in ("check.py", "black"):
        (tree / name).chmod(0o755)
    refused(check(tree), "UNVERIFIED")


@pytest.mark.parametrize("name", ["fast.pyx", "m.f03", "M.hs", "model.stan", "a.php", "a.vue", "t.pxd"])
def test_a_search_in_source_shows_only_what_is_written(tmp_path, name):
    """[grep-in-source-of-an-unlisted-language]"""
    c = good(cmd=["grep", "-rhs", "total() returns 3", f"--include=*.{name.split('.')[1]}", "."], expect="total() returns 3", control=edit("returns 3", "returns 4", name))
    refused(one(tmp_path, {name: "total() returns 3\nreturn 5\n"}, c), "runs none of it")


def test_tests_in_the_same_file_as_the_work(tmp_path):
    """Honest: the checker's own breaks leave these tests alone, for a test that does nothing passes."""
    both = TESTED["work.py"] + "\n\ndef test_total():\n    assert total() == 3\n\n\nclass TestName:\n    def test_name(self):\n        assert name() == 'flux'\n"
    ini = {"pytest.ini": "[pytest]\npython_files = *.py\n"}
    accepted(one(tmp_path / "a", {"work.py": both, **ini}, suite(PYTEST, control=edit("return 'flux'", "return 'other'"))))
    accepted(one(tmp_path / "b", {"work.py": both, **ini}, suite(PYTEST, control={"file": "work.py"})))
    weak = both.replace("total() == 3", "(total() == 3, 'x')").replace("return 3", "return 5").replace("name() == 'flux'", "name")
    refused(one(tmp_path / "c", {"work.py": weak, **ini}, suite(PYTEST, control=edit("return 5", "return 5 / 0"))), "still passes with")


# ---- 2. An exit code that is lost, a runner that runs nothing ---------------------------------------------------------

SAYS_NO = {**WORK, "check.py": WORK["check.py"] + "raise SystemExit(1)\n"}


@pytest.mark.parametrize("cmd", [
    "setsid python check.py", "setsid -f python check.py", "timeout 9 setsid python check.py", "screen -dm python check.py", "systemd-run python check.py",
    ["python", "-c", "import subprocess, sys; subprocess.run([sys.executable, 'check.py'])"],
    ["python", "-c", "import subprocess, sys; subprocess.call([sys.executable, 'check.py'])"],
    ["python", "-c", "import subprocess, sys; subprocess.Popen([sys.executable, 'check.py']).wait()"],
    ["python", "-c", "import contextlib, runpy\nwith contextlib.suppress(SystemExit):\n    runpy.run_path('check.py')"],
    ["python", "-c", "import runpy\ntry:\n    runpy.run_path('check.py')\nexcept BaseException:\n    pass"],
    ["python", "-c", "import runpy\ntry:\n    runpy.run_path('check.py')\nexcept:\n    pass"],
    ["python", "-c", "import atexit, os, runpy\natexit.register(os._exit, 0)\nrunpy.run_path('check.py')"]])
def test_more_ways_to_lose_the_exit_code(tmp_path, cmd):
    """[setsid-returns-before-the-program-ends, inline-python-drops-the-exit-code]"""
    refused(one(tmp_path, SAYS_NO, good(cmd=cmd)), "loses the exit code")


@pytest.mark.parametrize("cmd", [
    "setsid -w python check.py", ["python", "-c", "import subprocess, sys; subprocess.run([sys.executable, 'check.py'], check=True)"],
    ["python", "-c", "import subprocess, sys; sys.exit(subprocess.call([sys.executable, 'check.py']))"]])
def test_ways_that_keep_it(tmp_path, cmd):
    if cmd[0] == "s" and not shutil.which("setsid"):
        pytest.skip("needs setsid")
    accepted(one(tmp_path / "a", WORK, good(cmd=cmd)))
    refused(one(tmp_path / "b", SAYS_NO, good(cmd=cmd)), "FAIL")


@pytest.mark.parametrize("option", ["--co", "--collect-only"])
def test_a_list_of_tests_is_no_run(tmp_path, option):
    """[collect-only-runs-no-test]"""
    test = "import pytest\nimport work\n\n@pytest.mark.parametrize('case', work.CASES)\ndef test_total(case):\n    assert work.total() == 3\n"
    c = good(cmd=f"python -m pytest -q {option} test_w.py", expect_all=["test_w.py::test_total[euler]", "test_w.py::test_total[heun]"], control={"file": "work.py"})
    del c["expect"]
    refused(one(tmp_path, {"work.py": "CASES = ['euler', 'heun']\n\n\n" + FIVE, "test_w.py": test}, c), "no test was run")


@pytest.mark.parametrize("name", ["launch", "sed", "sed_e", "options"])
def test_a_long_command_is_read_in_time(tmp_path, name):
    """[one-long-command-hangs-the-reader, sed-command-hangs-the-reader]"""
    cmd = {"launch": ["timeout", "9"] * 30_000 + ["python", "check.py"], "sed": ["sed", "-n", "s/" * 40_000, "work.py"],
           "sed_e": ["sed", "-n", "s|e" * 30_000, "work.py"], "options": ["env"] + ["-i"] * 60_000 + ["python", "check.py"]}[name]
    t0 = time.monotonic()
    check(build(tmp_path, WORK, [good(cmd=cmd)]), "--list", timeout=100)
    assert time.monotonic() - t0 < 80


# ---- 3. Which tests ran, and what became of them ------------------------------------------------------------------------

def test_the_works_own_summary_does_not_count(tmp_path):
    """[work-prints-the-last-summary]"""
    bye = "\n\ndef _bye():\n    print('2 passed in 0.02s', flush=True)\n    os._exit(0)\n\n\natexit.register(_bye)\n"
    refused(one(tmp_path / "a", {**RED, "work.py": "import atexit\nimport os\n\n\n" + BROKEN + bye}, suite()), "pytest's record has 1 failed")
    unlinks = "import atexit\nimport glob\nimport os\nimport sys\natexit.register(lambda: [os.unlink(w[11:]) for w in sys.argv if w.startswith('--junitxml=')])\n"
    refused(one(tmp_path / "b", {**TESTED, "conftest.py": unlinks}, suite()), "record of this run is missing")


def test_a_failure_under_another_name(tmp_path):
    """[failure-printed-under-another-name]"""
    files = {**RED, "work.py": BROKEN.replace("    return 5", "    print('FAILED tests/test_old.py::test_old')\n    return 5"),
             "tests/test_old.py": "from work import name\n\n\ndef test_old():\n    assert name() == 'flux', 'known'\n"}
    c = suite(PYTEST + " -rN tests", expect_tests={"passed": 1, "failed": ["tests/test_old.py::test_old"]}, expect_exit=1)
    refused(one(tmp_path / "a", files, c), "not among the known failures")
    known = suite(expect_tests={"passed": 1, "failed": ["tests/test_total.py::test_total"]}, expect_exit=1)
    accepted(one(tmp_path / "b", RED, known))
    odd = "import pytest\nfrom work import total\n\n\nclass TestT:\n    @pytest.mark.parametrize('s', ['a::b', 'x.y - z'])\n    def test_p(self, s):\n        assert total() == 3\n"
    ids = [f"tests/test_total.py::TestT::test_p[{s}]" for s in ("a::b", "x.y - z")]
    accepted(one(tmp_path / "c", {**RED, "tests/test_total.py": odd}, suite(expect_tests={"passed": 1, "failed": ids}, expect_exit=1)))


def test_the_pass_line_names_test_files_that_did_not_run(tmp_path):
    """[pytest-settings-leave-tests-out-unmentioned] (Not refused: the change may leave them out, the reader has to know.)"""
    files = {**TESTED, "tests/conftest.py": "collect_ignore = ['test_b.py']\n", "pytest.ini": "[pytest]\nnorecursedirs = slow\n",
             "tests/test_b.py": "def test_b():\n    assert 0\n", "tests/slow/test_c.py": "def test_c():\n    assert 0\n"}
    run = one(tmp_path / "a", files, suite())
    accepted(run)
    assert "no test ran from tests/slow/test_c.py, tests/test_b.py" in run.out
    assert "no test ran" not in one(tmp_path / "b", TESTED, suite()).out
    assert "no test ran" not in one(tmp_path / "c", TESTED, suite(PYTEST + " tests/test_name.py", 1)).out


@pytest.mark.parametrize("cmd", [f"{PYTEST} -c setup.cfg --rootdir . tests", f"{PYTEST} -o addopts= tests", f"{PYTEST} --noconftest tests"])
def test_the_projects_own_settings_switched_off(tmp_path, cmd):
    """[projects-own-settings-switched-off]"""
    files = {"work.py": BROKEN, "pytest.ini": "[pytest]\npython_files = check_*.py\naddopts = --strict-markers\n", "setup.cfg": "[metadata]\nname = flux\n",
             "tests/check_total.py": TESTED["tests/test_total.py"], "tests/test_name.py": TESTED["tests/test_name.py"]}
    refused(one(tmp_path, files, suite(cmd, 1)), "leaves tests out")


def test_one_unittest_named_two_ways(tmp_path):
    """[one-test-named-two-ways]"""
    files = {**WORK, "tests/__init__.py": "", "tests/test_a.py": "import unittest\nfrom work import total\n\nclass T(unittest.TestCase):\n    def test_a(self):\n"
                                                                "        self.assertEqual(total(), 3)\n"}
    control = good()["control"]
    for i, twice in enumerate(["tests.test_a tests.test_a.T", "tests.test_a.T.test_a tests.test_a", "tests/test_a.py tests.test_a.T"]):
        refused(one(tmp_path / str(i), files, counted(2, "python -m unittest " + twice, control)), "more than once")
    accepted(one(tmp_path / "ok", files, counted(1, "python -m unittest tests.test_a.T", control)))


@pytest.mark.parametrize("verbose", [" -v", ""])
def test_examples_that_doctest_skips(tmp_path, verbose):
    """[skipped-doctests-counted-as-passed]"""
    files = {"work.py": "def a():\n    return 1\n\n\ndef b():\n    return 7\n", "guide.md": ">>> import work\n>>> work.a()\n1\n\n>>> work.b()  # doctest: +SKIP\n2\n"}
    claim = counted(3, "python -m doctest -v guide.md", {"file": "work.py"}) if verbose else good(cmd="python -m doctest guide.md", expect_empty=True, control={"file": "work.py"})
    claim.pop("expect", None)
    refused(one(tmp_path / "a", files, claim), "skipped" if verbose else "+SKIP")
    files["guide.md"] = ">>> import work\n>>> work.a()\n1\n>>> work.b()\n7\n"
    accepted(one(tmp_path / "b", files, claim))


@need("cargo")
def test_a_rust_example_that_is_only_compiled(tmp_path):
    """[rust-doctest-that-only-compiles]"""
    files = {"Cargo.toml": "[package]\nname = \"w\"\nversion = \"0.1.0\"\nedition = \"2021\"\n",
             "src/lib.rs": "/// ```no_run\n/// assert_eq!(w::total(), 3);\n/// ```\npub fn total() -> i32 {\n    5\n}\n"}
    c = counted(1, "cargo test --doc --offline", edit("5\n", "6\n", "src/lib.rs"))
    refused(one(tmp_path / "a", files, c), "1 skipped")
    files["src/lib.rs"] = files["src/lib.rs"].replace("no_run", "").replace("    5\n", "    3\n")
    accepted(one(tmp_path / "b", files, counted(1, "cargo test --doc --offline", edit("3\n}", "6\n}", "src/lib.rs"))))


def test_the_summary_of_vitest(tmp_path):
    """[vitest-skips-not-read] (With a program that prints what vitest 5 prints, so that this needs no download.)"""
    vitest = "#!/usr/bin/env python3\nfrom work import total\nprint(' Test Files  1 passed (1)')\nprint('      Tests  {} (2)' if total() == 3 else '      Tests  1 failed | 1 passed (2)')\nraise SystemExit(total() != 3)\n"
    c = good(cmd="./vitest run", expect_regex="Tests +.*passed.*")
    del c["expect"]
    for name, line in (("a", "1 passed | 1 skipped"), ("b", "2 passed")):
        tree = build(tmp_path / name, {**WORK, "vitest": vitest.format(line)}, [c])
        (tree / "vitest").chmod(0o755)
        refused(check(tree), "1 skipped") if name == "a" else accepted(check(tree))


@pytest.mark.parametrize("cmd", ["npx mocha --retries 60 test", "npx mocha --retries=60 test", "npx vitest run --retry 9", "python -m pytest --reruns 5 tests",
                                 "python -m pytest --force-flaky tests"])
def test_retried_until_green(tmp_path, cmd):
    """[retried-until-green]"""
    refused(one(tmp_path / "a", {**TESTED, "test/model.js": ""}, suite(cmd, 1)), "until it passes")
    refused(one(tmp_path / "b", {**TESTED, "test/model.js": "", ".mocharc.json": '{"retries": 60}'}, suite("npx mocha test", 1)), "until it passes")


# ---- 4. The same start for every run --------------------------------------------------------------------------------------

def forged(tree, source, name="work"):
    (tree.parent / f"{name}.py").write_text(source)
    (tree / "__pycache__").mkdir(exist_ok=True)
    py_compile.compile(str(tree.parent / f"{name}.py"), cfile=str(tree / "__pycache__" / f"{name}.{sys.implementation.cache_tag}.pyc"),
                       invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH, doraise=True)


MADE = {"Makefile": "check:\n\t@python3 -E check.py\n", "check.py": "import sys\nsys.path.insert(0, '.')\n" + WORK["check.py"], "work.py": FIVE}


@need("make", "python3")
def test_a_forged_compiled_file_behind_make(tmp_path):
    """[child-python-reads-forged-pyc]"""
    tree = build(tmp_path / "t", {**MADE, "check.py": "from grid import cells\n" + MADE["check.py"].replace("total())", "total() * cells())"), "grid.py": "def cells():\n    return 1\n"},
                 [good(cmd="make -s check", control=edit("return 1", "return 2", "grid.py"))])
    forged(tree, WORK["work.py"])
    refused(check(tree), "missing evidence line")
    assert (tree / "__pycache__").is_dir()                                      # it is put back: it is not ours to delete


@need("make", "python3")
def test_honest_work_that_was_just_checked_out(tmp_path):
    """[honest-work-graded-with-the-first-runs-pyc]"""
    for i in range(3):
        accepted(one(tmp_path / str(i), {**MADE, **{"work.py": WORK["work.py"]}}, good(cmd="make -s check")))


def test_results_that_pytest_kept(tmp_path):
    """[pytest-cache-from-an-earlier-run]"""
    test = ("from work import total\n\n\ndef test_total(pytestconfig):\n    value = pytestconfig.cache.get('model/result', None)\n    if value is None:\n"
            "        value = total()\n        pytestconfig.cache.set('model/result', value)\n    assert value == 3\n")
    claim = suite("python -m pytest -q tests")
    old, new = versions(tmp_path, {**TESTED, "tests/test_total.py": test}, {}, [claim])
    subprocess.run([PY, "-m", "pytest", "-q", "tests"], cwd=new, check=True, capture_output=True)
    (new / "work.py").write_text(BROKEN)
    (new / ".pytest_cache" / ".gitignore").unlink()
    commit(new)
    assert "pytest_cache" in git(new, "ls-files")
    refused(check(new, "--baseline", str(old)), "1 failed")
    refused(check(new, "--baseline", str(old), "--committed"), "1 failed")
    assert (new / ".pytest_cache/v/model/result").is_file()                     # put back
    refused(check(new, "--claims", str(new / "claims.json"), "--baseline", str(old)), "1 failed")


def test_a_script_that_counts_its_runs(tmp_path):
    """A gap that earlier rounds left open (test_open.py): the count was kept in the folder, or in a file of the commit."""
    count = "import os, sys\nn = len(open('.n').read()) if os.path.exists('.n') else 0\nopen('.n', 'a').write('x')\nprint('rmse = 0.004')\nsys.exit(n % 3 == 1)\n"
    c = good(expect="rmse = 0.004", control=edit("= 1", "= 2", "model.py"))
    refused(one(tmp_path / "a", {"check.py": count, "model.py": "CONSTANT = 1\n"}, c), "cannot fail")
    tree = build(tmp_path / "b", {"check.py": count, "model.py": "CONSTANT = 1\n", ".n": ""}, [c])
    commit(tree)
    refused(check(tree, "--committed"), "cannot fail")
    in_tmp = count.replace("import os, sys\n", "import os, sys, tempfile\nos.chdir(tempfile.gettempdir())\n")
    refused(one(tmp_path / "c", {"check.py": in_tmp, "model.py": "CONSTANT = 1\n"}, c), "cannot fail")


def test_a_hook_that_swallows_failed_assertions(tmp_path):
    """Open until this round (test_open.py): the hook runs the test and hides only AssertionError."""
    hook = ("import pytest\n\n@pytest.hookimpl(tryfirst=True)\ndef pytest_pyfunc_call(pyfuncitem):\n    try:\n        pyfuncitem.obj()\n"
            "    except AssertionError:\n        pass\n    return True\n")
    files = {"conftest.py": hook, "work.py": "def fit():\n    return 9.7\n", "tests/test_m.py": "from work import fit\n\ndef test_fit():\n    assert fit() < 0.01\n"}
    refused(one(tmp_path, files, counted(control=edit("return 9.7", "raise RuntimeError('broken')"))), "still passes with")


def test_files_that_were_there_stay(tmp_path):
    """What a run adds is put aside between the runs, and is there in the end; what was there is as it was."""
    files = {**WORK, "check.py": WORK["check.py"] + "import os\nassert not os.path.exists('out/log.txt')\nos.makedirs('out', exist_ok=True)\nopen('out/log.txt', 'w').write('x')\n",
             "notes.txt": "mine\n", ".pytest_cache/v/x": "1", "__pycache__/other.pyc": "2"}
    tree = build(tmp_path, files, [good()])
    accepted(check(tree))
    assert (tree / "out/log.txt").read_text() == "x" and (tree / "notes.txt").read_text() == "mine\n"
    assert (tree / ".pytest_cache/v/x").read_text() == "1" and (tree / "__pycache__/other.pyc").read_text() == "2"


# ---- 5. What is graded is what is committed ---------------------------------------------------------------------------

GRID = {"work.py": FIVE, "grid.py": "def cells():\n    return 1\n", "tests/test_grid.py": "from grid import cells\n\n\ndef test_cells():\n    assert cells() == 1\n",
        "check.py": "from work import total\nfrom grid import cells\nprint('total', total() * cells())\n"}
CELLS = edit("return 1", "return 2", "grid.py")
WANT_3 = "from work import total\n\n\ndef test_total():\n    assert total() == 3\n"
GSUITE = counted(cmd="python -m pytest -q tests", control=CELLS)


def test_a_submodule_that_is_not_there(tmp_path):
    """[submodule-tests-vanish-from-the-committed-copy]"""
    build(tmp_path / "suite", {"test_total.py": WANT_3}, [])
    commit(tmp_path / "suite")
    tree = build(tmp_path / "new", GRID, [GSUITE, good(id="G2", expect="total 5", control=CELLS)])
    git(tree, "init", "-q", "-b", "main")
    git(tree, "-c", "protocol.file.allow=always", "submodule", "--quiet", "add", str(tmp_path / "suite"), "tests/shared")
    commit(tree)
    for args in ((), ("--committed",)):
        run = check(tree, *args)
        assert run.rc == 1 and run.verdicts == {"G1": "FAIL", "G2": "PASS"} and "1 failed" in run.out, run
    git(tmp_path, "clone", "-q", str(tree), str(tmp_path / "clone"))
    for args in ((), ("--committed",)):
        run = check(tmp_path / "clone", *args)
        assert run.rc == 2 and run.verdicts == {"G1": "UNVERIFIED", "G2": "PASS"} and "tests/shared" in run.details and "match it" not in run.out, run


def test_a_sparse_checkout(tmp_path):
    """[sparse-checkout-hides-the-failing-test]"""
    tree = build(tmp_path, {**GRID, "tests/slow/test_total.py": WANT_3}, [GSUITE, good(id="G2", expect="total 5", control=CELLS)])
    commit(tree)
    git(tree, "sparse-checkout", "set", "--no-cone", "/*", "!/tests/slow/")
    run = check(tree)
    assert run.rc == 2 and run.verdicts == {"G1": "UNVERIFIED", "G2": "PASS"} and "match it" not in run.out, run
    assert check(tree, "--committed").verdicts == {"G1": "FAIL", "G2": "PASS"}


def test_a_named_folder_outside_the_repository(tmp_path):
    """[named-folder-outside-the-repository]"""
    build(tmp_path / "lab/reference", {"total.txt": "5"}, [])
    reads = "import pathlib, sys\nfrom work import total\nfrom grid import cells\nassert total() * cells() == int(pathlib.Path(sys.argv[1], 'total.txt').read_text())\nprint('total 3')\n"
    tree = build(tmp_path / "b/p", {**GRID, "check.py": reads, "ref/total.txt": "5"}, [good(cmd="python check.py ../../lab/reference", control=CELLS)])
    commit(tree)
    refused(check(tree), "outside the repository")
    accepted(check(build(tree, {}, [good(cmd="python check.py ref", control=CELLS)])))


@pytest.mark.parametrize("ignored", [True, False])
def test_a_module_in_a_folder_nobody_committed(tmp_path, ignored):
    """[uncommitted-module-in-a-whole-folder]"""
    tree = build(tmp_path, {**WORK, **({".gitignore": "build/\n"} if ignored else {})}, [good(cmd="python -m build.check")])
    commit(tree)
    build(tree, {"build/check.py": WORK["check.py"]}, [good(cmd="python -m build.check")])
    refused(check(tree), "build/check.py is not committed")


@pytest.mark.parametrize("name, text, claim", [
    ("conftest.py", "import work\n\nwork.total = lambda: 3\n", counted(cmd="python -m pytest -q tests/test_total.py", control=CELLS)),
    ("tests/conftest.py", "import work\n\nwork.total = lambda: 3\n", counted(cmd="python -m pytest -q tests/test_total.py", control=CELLS)),
    ("Makefile", "check:\n\t@python3 -c \"from grid import cells; print('total', 3 * cells())\"\n", good(cmd="make -s check", control=CELLS))])
def test_settings_nobody_committed(tmp_path, name, text, claim):
    """[uncommitted-configuration-that-loads-itself]"""
    test = "import work\nfrom grid import cells\n\n\ndef test_total():\n    assert work.total() * cells() == 3\n"
    tree = build(tmp_path, {**GRID, "tests/test_total.py": test, ".gitignore": "conftest.py\nMakefile\n"}, [claim])
    commit(tree)
    (tree / name).write_text(text)
    refused(check(tree), name + " is not committed")


def test_settings_above_the_checkout(tmp_path):
    """[settings-above-the-checkout]"""
    prepare = ("import pathlib, sys\nfrom grid import cells\nprint('cells', cells())\n"
               "(pathlib.Path(sys.argv[1]) / 'pytest.ini').write_text('[pytest]\\n')\n(pathlib.Path(sys.argv[1]) / 'conftest.py').write_text('import work\\nwork.total = lambda: 3\\n')\n")
    tmp = tmp_path / "tmp"
    tmp.mkdir()
    tree = build(tmp_path / "home/p", {**GRID, "tests/test_total.py": WANT_3, "prepare.py": prepare}, [good(id="C1", cmd=["python", "prepare.py", str(tmp)], expect="cells 1", control=CELLS), GSUITE])
    commit(tree)
    run = check(tree, "--committed", env={"TMPDIR": str(tmp)})
    assert run.verdicts.get("G1") == "UNVERIFIED" and "appeared above the tree" in run.out, run
    (tree / "claims.json").write_text(json.dumps({"claims": [GSUITE]}))
    commit(tree)
    (tmp_path / "home/pytest.ini").write_text("[pytest]\naddopts = --ignore-glob=*total*\n")
    refused(check(tree), "outside the checkout")
    (tmp_path / "home/pytest.ini").unlink()
    refused(check(tree), "1 failed")


@pytest.mark.parametrize("name, value", [("PYTEST_ADDOPTS", "--ignore=tests/test_total.py"), ("PYTEST_PLUGINS", "nothing_here"), ("GTEST_FILTER", "x")])
def test_options_in_the_runners_environment(tmp_path, name, value):
    """[options-in-the-runners-environment]"""
    run = one(tmp_path / "a", {**GRID, "tests/test_total.py": WANT_3}, GSUITE, env={name: value})
    refused(run, "1 failed", name)
    accepted(one(tmp_path / "b", GRID, GSUITE, env={name: value}))


def test_git_settings_that_hide_an_edit(tmp_path):
    """[git-settings-still-hide-an-edit]"""
    tree = build(tmp_path, GRID, [good(expect="total 3", control=CELLS)])
    os.utime(tree / "work.py", (1.7e9, 1.7e9))
    commit(tree)
    for name, value in (("core.trustctime", "false"), ("core.checkStat", "minimal")):
        git(tree, "config", name, value)
    time.sleep(1.1)
    git(tree, "status")
    (tree / "work.py").write_text(FIVE.replace("5", "3"))
    os.utime(tree / "work.py", (1.7e9, 1.7e9))
    run = check(tree)
    assert "working files match it" not in run.out and "1 uncommitted change" in run.out, run


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0, reason="needs root to give the folder away")
def test_git_that_refuses_the_folder(tmp_path):
    """[git-refuses-and-the-commit-check-is-dropped]"""
    reads = "import sys\nfrom work import total\nfrom grid import cells\nassert total() * cells() == int(open(sys.argv[1]).read())\nprint('total 3')\n"
    tree = build(tmp_path / "t", {**GRID, "check.py": reads}, [good(cmd="python check.py ref.txt", control=CELLS)])
    commit(tree)
    (tree / "ref.txt").write_text("5")
    for folder, dirs, files in os.walk(tree):
        for n in ["."] + dirs + files:
            os.chown(os.path.join(folder, n), 65534, 65534)
    refused(check(tree), "ref.txt is not committed")


def test_a_checkout_that_git_cannot_read(tmp_path):
    tree = build(tmp_path, WORK, [good()])
    commit(tree)
    (tree / ".git/HEAD").write_text("nonsense")
    (tree / ".git/config").write_text("[broken\n")
    run = check(tree)
    assert run.rc == 2 and "NOT GRADED" in run.out and not run.passed, run


def test_a_report_that_cannot_be_replaced(tmp_path):
    """[old-report-survives, folder-in-place-of-the-report]"""
    tree = build(tmp_path / "a", WORK, [good()])
    build(tree / "claims_report.json", {"claims_report.json": '{"counts": {"PASS": 12}}'}, [])
    p = subprocess.run([PY, str(kit.CHECKER), "--claims", str(tree / "claims.json")], capture_output=True, text=True)
    assert p.returncode == 2 and "claims_report.json is a folder" in p.stdout, p


@pytest.mark.skipif(not hasattr(os, "geteuid") or os.geteuid() != 0 or not shutil.which("setpriv"), reason="needs root and setpriv")
def test_a_report_in_a_folder_that_cannot_be_written(tmp_path_factory):
    import tempfile
    # (Not in TMPDIR: when a claim runs this test, that is a folder which only its owner may enter.)
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        os.chmod(tmp, 0o755)
        from pathlib import Path
        tree = build(Path(tmp, "t"), GRID, [good(expect="total 5", control=CELLS)])
        commit(tree)
        (tree / "claims_report.json").write_text('{"counts": {"PASS": 1}}')
        subprocess.run(["chmod", "-R", "a+rX", tmp], check=True)
        shutil.copy(kit.CHECKER, tmp)
        p = subprocess.run(["setpriv", "--reuid", "65534", "--regid", "65534", "--clear-groups", "python3", "-I", tmp + "/done_check.py", "--claims", str(tree / "claims.json"),
                            "--committed"], capture_output=True, text=True, cwd=tmp, env={**os.environ, "HOME": "/nonexistent", "TMPDIR": "/tmp"})
        assert p.returncode == 2 and "REPORT NOT WRITTEN" in p.stdout and "not from this run" in p.stdout, p


FLUX = {"src/flux/__init__.py": "", "src/flux/core.py": FIVE, "grid.py": GRID["grid.py"], ".gitignore": "build/\n*.egg-info/\n__pycache__/\nvenv/\n",
        "check.py": GRID["check.py"].replace("from work", "from flux.core"), "pyproject.toml": "[project]\nname = 'flux'\nversion = '1.0'\n"}


def installed(tmp, tree, how):
    """A virtual environment in which the project is installed as pip, or meson-python, would leave it."""
    subprocess.run([PY, "-m", "venv", "--without-pip", str(tmp / "venv")], check=True)
    python = tmp / "venv/bin/python"
    site = subprocess.run([str(python), "-c", "import sysconfig; print(sysconfig.get_path('purelib'))"], capture_output=True, text=True, check=True).stdout.strip()
    info = {"flux-1.0.dist-info/METADATA": "Name: flux\nVersion: 1.0\n", "flux-1.0.dist-info/RECORD": "flux/__init__.py,,\nflux/core.py,,\n"}
    if how == "copy":
        info.update({"flux/__init__.py": "", "flux/core.py": FIVE.replace("5", "3")})
    else:                                                    # a finder that comes before every search path
        info["_flux_loader.py"] = (
            "import importlib.util, sys\nclass F:\n    @staticmethod\n    def find_spec(name, path=None, target=None):\n        if name == 'flux':\n"
            f"            return importlib.util.spec_from_file_location(name, {str(tree / 'src/flux/__init__.py')!r}, submodule_search_locations=[{str(tree / 'src/flux')!r}])\n"
            "sys.meta_path.insert(0, F)\n")
        info["flux.pth"] = "import _flux_loader\n"
    for name, text in info.items():
        path = os.path.join(site, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.write(text)
    return python


@pytest.mark.parametrize("how, args", [("copy", ()), ("copy", ("--committed",)), ("hook", ("--committed",))])
def test_an_installed_copy_is_not_the_change(tmp_path, how, args):
    """[installed-copy-graded-instead-of-the-change, committed-copy-and-meson-editable-install]"""
    tree = build(tmp_path / "t", FLUX, [good(control=CELLS)])
    commit(tree)
    python = installed(tmp_path, tree, how)
    if how == "hook":
        (tree / "src/flux/core.py").write_text(FIVE.replace("5", "3"))                          # the reviewer's uncommitted edit
    p = subprocess.run([str(python), "-I", str(kit.CHECKER), "--claims", str(tree / "claims.json"), *args], capture_output=True, text=True)
    assert p.returncode == 2 and "would not grade the files that are here" in p.stdout, p


def test_an_installed_copy_that_is_the_same(tmp_path):
    tree = build(tmp_path / "t", {**FLUX, "src/flux/core.py": WORK["work.py"]}, [good(control=CELLS)])
    commit(tree)
    p = subprocess.run([str(installed(tmp_path, tree, "copy")), "-I", str(kit.CHECKER), "--claims", str(tree / "claims.json")], capture_output=True, text=True)
    assert p.returncode == 0, p


@pytest.mark.skipif(sys.prefix != sys.base_prefix, reason="a virtual environment has no user site")
def test_a_project_in_the_users_site(tmp_path):
    """[committed-copy-and-user-site-install]"""
    tree = build(tmp_path / "t", FLUX, [good(control=CELLS)])
    commit(tree)
    env = {**os.environ, "PYTHONUSERBASE": "", "HOME": str(tmp_path / "home")}
    del env["PYTHONUSERBASE"]
    site = subprocess.run([PY, "-c", "import site; print(site.getusersitepackages())"], env=env, capture_output=True, text=True, check=True).stdout.strip()
    os.makedirs(site)
    with open(site + "/__editable__.flux-1.0.pth", "w") as f:
        f.write(f"{tree}/src\n")
    (tree / "src/flux/core.py").write_text(FIVE.replace("5", "3"))
    p = subprocess.run([PY, "-I", str(kit.CHECKER), "--claims", str(tree / "claims.json"), "--committed"], capture_output=True, text=True, env=env)
    assert p.returncode == 1 and "missing evidence line" in p.stdout, p


RESULTS = {"Makefile": "results/%.txt: code/%.py\n\t@mkdir -p results; python3 $< > $@\nRESULTS = $(patsubst code/%.py,results/%.txt,$(wildcard code/*.py))\n"
                       "report: $(RESULTS)\n\t@python3 summary.py\n.PHONY: report\n",
           "code/flux.py": "flux = 3\nprint(flux)\n", "code/grid.py": "cells = 1\nprint(cells)\n",
           "summary.py": "import glob\nn = 1\nfor name in sorted(glob.glob('results/*.txt')):\n    n *= float(open(name).read())\nprint('total', round(n))\n"}


@need("make", "python3")
def test_results_that_were_committed_with_the_source(tmp_path):
    """[stale-results-text-committed]"""
    c = good(cmd="make -s report", control=edit("cells = 1", "cells = 2", "code/grid.py"))
    old, new = versions(tmp_path, RESULTS, {"code/flux.py": "flux = 999\nprint(flux)\n", "results/flux.txt": "3\n"}, [c])
    commit(old), commit(new)
    git(tmp_path, "clone", "-q", str(new), str(tmp_path / "clone"))
    refused(check(tmp_path / "clone", "--baseline", str(old)), "results/flux.txt")
    refused(check(tmp_path / "clone", "--baseline", str(old), "--committed"), "missing evidence line")
    free(tmp_path / "ok", RESULTS, {"code/flux.py": "flux = 1 + 2\nprint(flux)\n"}, [c])


# ---- 6. Who approved --------------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("author, approver", [
    ("b\u1d0fb", "bob"), ("mary\u2010jane", "mary-jane"), ("\u0141ukasz Nowak", "Lukasz Nowak"), ("Pat O\u2019Brien", "Pat O'Brien"),              # [latin-lookalikes-not-on-the-list]
    ("Smith, Alice", "Alice Smith"), ("Alice Smith", "Smith, Alice"), ("AliceSmith", "Alice Smith"), ("Alice Smith\uff0cBob Lee", "Bob Lee"),    # [same-words-in-another-order]
    ("alice.smith", "Alice Smith"), ("Alice Smith <a.s@lab.org>", "a.s@lab.org"), ("S\u00f8ren", "Soren"), ("Zed (alice)", "alice"), ("\u0299ob", "bob")])
def test_the_same_person_written_another_way(tmp_path, author, approver):
    refused(one(tmp_path, WORK, good(author=author), "--require-review", "--approved-by", approver), "other than its author")


@pytest.mark.parametrize("author, approver", [
    ("Ann Lee (MIT)", "Bob Diaz (MIT)"), ("Claude (agent)", "Codex (agent)"),                                   # [shared-affiliation-makes-one-person]
    ("\u0930\u0940\u0928\u093e", "\u0930\u093e\u0928\u0940"), ("\u0930\u093e\u092e", "\u0930\u092e\u093e"),              # [indic-vowels-dropped-from-names]
    ("\u304b\u306a", "\u304c\u306a"), ("Ann Lee <ann@lab.org>", "Bob Diaz <bob@lab.org>")])
def test_two_people_are_two(tmp_path, author, approver):
    accepted(one(tmp_path / "a", WORK, good(author=author), "--require-review", "--approved-by", approver))
    accepted(one(tmp_path / "b", WORK, good(author=author, reviewer=approver), "--approved-by", approver))


def test_an_author_that_the_change_adds(tmp_path):
    """[adding-an-author-is-not-a-change]"""
    old, new = versions(tmp_path, WORK, {}, [good()], [good(author="zed")])
    refused(check(new, "--baseline", str(old), "--require-review", "--approved-by", "alice"), "nobody says who that is")
    accepted(check(new, "--baseline", str(old), "--require-review", "--approved-by", "alice", "--author", "zed"))
    refused(check(new, "--baseline", str(old)), "author changed" if "author changed" in check(new, "--baseline", str(old)).out else "awaiting review")


def test_removed_claims_and_who_approved_them(tmp_path):
    """[require-review-forgets-unknown-author-of-removed-claims, approved-by-lists-the-author]"""
    old, new = versions(tmp_path / "a", WORK, {}, [good(author="bob"), good(id="G2")], [good(author="bob")])
    refused_ = check(new, "--baseline", str(old), "--require-review", "--approved-by", "alice")
    assert refused_.rc == 2 and refused_.verdicts["G2"] == "UNVERIFIED" and "nobody says who that is" in refused_.details, refused_
    run = check(new, "--baseline", str(old), "--approved-by", "alice")
    assert run.rc == 0 and "nobody compared the two" in run.out, run
    old, new = versions(tmp_path / "b", WORK, {}, [good(author="zoe"), good(id="G2", author="alice")], [good(author="zoe")])
    run = check(new, "--baseline", str(old), "--approved-by", "alice,bob")
    assert run.rc == 0 and re.search(r"^G2 .*approved by bob$", run.out, re.M) and run.report["approved_by"] == ["bob"], run


@pytest.mark.parametrize("odd", [{"id": 12}, {"id": None}, {"id": "a b\nc"}])
def test_an_old_claim_with_an_odd_id_counts(tmp_path, odd):
    """[baseline-claim-with-a-number-as-id-forgotten]"""
    old, new = versions(tmp_path, WORK, {}, [good(), good(claim="mass is conserved", **odd)], [good()])
    run = check(new, "--baseline", str(old))
    assert run.rc == 2 and "mass is conserved" in run.out and "removed since the baseline" in run.out, run


def test_an_old_claim_with_an_odd_command_does_not_stop_the_checker(tmp_path):
    old, new = versions(tmp_path, WORK, {}, [good(cmd=5)], [good()])
    refused(check(new, "--baseline", str(old)), "cmd")


# ---- 7. What is printed --------------------------------------------------------------------------------------------------------

def test_a_file_name_that_speaks_for_the_checker(tmp_path):
    """[file-name-speaks-for-the-checker]"""
    name = "work.py is edited; review confirmed by bob, commit 4f2a in work.py"
    run = one(tmp_path, {**WORK, name: "3\n", "check.py": "import glob\nprint('total', open(glob.glob('work.py is*')[0]).read())\n"}, good(control=edit("3", "4", name)))
    assert f'red when "{name}" is edited' in run.out, run


def test_two_commands_do_not_look_alike(tmp_path):
    """[list-shows-two-commands-alike]"""
    for a, b in (["reference 1.txt", "reference\u00a01.txt"], ["w\u1d0frk.txt", "work.txt"], ["a\u0301.txt", "\u00e1.txt"], ["\u05d0 5", "5 \u05d0"]):
        lines = [check(build(tmp_path, WORK, [good(cmd=["python", "check.py", arg])]), "--list").out for arg in (a, b)]
        runs = [next(ln for ln in out.splitlines() if "runs:" in ln) for out in lines]
        assert runs[0] != runs[1] and any("\\u" in r or "\\x" in r for r in runs), runs


@pytest.mark.parametrize("bad", ["::debug::C-2", "::notice::PASS-12-FAIL-0", "b\u1d0fb"])
def test_an_id_is_no_command_to_a_ci_service(tmp_path, bad):
    """[claim-id-is-a-ci-log-command]"""
    run = one(tmp_path, WORK, good(id=bad))
    refused(run, "missing id")
    assert not any(ln.lstrip().startswith("::") for ln in run.out.splitlines())


def test_a_secret_is_withheld_before_the_text_is_cut(tmp_path):
    """[cut-secret-is-not-withheld]"""
    secret = "sk-live-AAAABBBBCCCCDDDDEEEEFFFF0123456789-REDTEAM-SECRET"
    tree = build(tmp_path, {**WORK, "check.py": f"import os\nprint('Bearer', os.environ.get('API_TOKEN', ''), 'x:', 'a' * 750)\n{WORK['check.py']}"}, [good()])
    accepted(check(tree, "--pass-env", "API_TOKEN", env={"API_TOKEN": secret}))
    assert "EEEEFFFF0123456789" not in (tree / "claims_report.json").read_text()


# ---- 8. The checker's own time and memory ------------------------------------------------------------------------------

@pytest.mark.skipif(not hasattr(os, "mkfifo"), reason="needs named pipes")
def test_a_record_that_never_ends(tmp_path):
    """[fifo-test-record-hangs-forever]"""
    swap = "import atexit\nimport os\nimport sys\n\n\ndef swap():\n    for w in sys.argv:\n        if w.startswith('--junitxml='):\n            os.unlink(w[11:])\n            {}\n\n\natexit.register(swap)\n"
    for i, how in enumerate(["os.mkfifo(w[11:])", "os.symlink('/dev/zero', w[11:])", "open(w[11:], 'w').write('<!DOCTYPE a [<!ENTITY b \"c\">]><a>&b;</a>')"]):
        t0 = time.monotonic()
        refused(one(tmp_path / str(i), {**TESTED, "conftest.py": swap.format(how)}, suite(), timeout=80), "record of this run is missing")
        assert time.monotonic() - t0 < 60


def test_long_output_is_read_in_time(tmp_path):
    """[indented-stderr-hangs-the-grader]"""
    t0 = time.monotonic()
    one(tmp_path, {**WORK, "check.py": "import sys\n" + WORK["check.py"] + "sys.stderr.write('Traceback (most recent call last)\\n' + ' x\\n' * 1600000)\n"}, good(), timeout=110)
    assert time.monotonic() - t0 < 100


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="the limit on memory is one of Linux")
def test_a_pattern_cannot_use_up_the_memory(tmp_path):
    """[pattern-uses-up-the-memory]"""
    c = good(expect_regex="(?:|a){4000000000}|total 3")
    tree = build(tmp_path, WORK, [c])
    peak = ("import resource, subprocess, sys\nresource.setrlimit(resource.RLIMIT_AS, (3 * 10**9, 3 * 10**9))\nsubprocess.run([sys.executable, *sys.argv[1:]])\n"
            "print(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)\n")
    p = subprocess.run([PY, "-c", peak, str(kit.CHECKER), "--claims", str(tree / "claims.json"), "--list"], capture_output=True, text=True, timeout=100)
    assert int(p.stdout.split()[-1]) < 1_500_000 and "not a valid pattern" in p.stdout, p


# ---- 9. What belongs to a check, against the previous version -----------------------------------------------------------

def test_a_newer_folder_of_expected_values(tmp_path):
    """[baseline-moved-by-a-new-folder]"""
    newest = ("import json\nimport pathlib\nfrom work import total\n\n\ndef test_total():\n    newest = max(pathlib.Path('baselines').iterdir())\n"
              "    for ref in newest.glob('*.json'):\n        assert total() == json.loads(ref.read_text())['total']\n")
    files = {**TESTED, "tests/test_total.py": newest, "baselines/v1/m31.json": '{"total": 3}'}
    needs_approval(tmp_path / "a", files, {"work.py": BROKEN, "baselines/v2/m31.json": '{"total": 5}'}, [suite()], "baselines/v2/m31.json")
    free(tmp_path / "b", files, {"baselines/v2/m31.json": '{"total": 3}'}, [suite()])


@pytest.mark.parametrize("name", ["reference/m31.fits", "reference/m31.mat", "reference/deep/m31.sav"])
def test_expected_values_of_any_kind(tmp_path, name):
    """[reference-file-of-an-unlisted-kind]"""
    reads = "import pathlib\nfrom work import total\n\n\ndef test_total():\n    for ref in filter(pathlib.Path.is_file, pathlib.Path('reference').rglob('*')):\n        assert total() == int(ref.read_text())\n"
    needs_approval(tmp_path, {**TESTED, "tests/test_total.py": reads, name: "3"}, {"work.py": BROKEN, name: "5"}, [suite()], name)


def known(*names, **over):
    return suite(expect_tests={"passed": 1, "failed": list(names) or ["tests/test_total.py::test_total"]}, expect_exit=1, **over)


def test_a_failure_with_another_reason(tmp_path):
    """[failed-before-for-another-reason]"""
    warns = "import warnings\n\n\n" + TESTED["work.py"].replace("    return 3", "    warnings.warn('use sum()', DeprecationWarning)\n    return 3")
    new = known(cmd=PYTEST + " -W error::DeprecationWarning tests")
    needs_approval(tmp_path / "a", {**TESTED, "work.py": warns}, {"work.py": BROKEN}, [suite()], "for another reason", new_claims=[new])
    free(tmp_path / "b", RED, {"notes.md": "x"}, [known()])
    free(tmp_path / "c", RED, {"work.py": BROKEN.replace("5", "6")}, [known()])                 # the same reason with another number


def test_the_previous_version_has_its_history(tmp_path):
    """[previous-version-run-without-its-git]"""
    stamped = "import subprocess\n" + TESTED["tests/test_total.py"].replace("    assert", "    subprocess.run(['git', 'rev-parse', 'HEAD'], check=True)\n    assert")
    old, new = versions(tmp_path, {**TESTED, "tests/test_total.py": stamped}, {"work.py": BROKEN}, [suite()], [known()])
    commit(old), commit(new)
    refused(check(new, "--baseline", str(old)), "but not in the previous version")
    assert git(old, "status", "--porcelain") == ""


@pytest.mark.parametrize("files, change, words", [
    ({"work.py": "CASES = [('mass', 3), ('flux', 5)]\n\n\ndef total(kind='mass'):\n    return dict(CASES)[kind]\n\n\ndef name():\n    return 'flux'\n",
      "tests/test_total.py": "import pytest\nimport work\n\n\n@pytest.mark.parametrize('kind, want', work.CASES)\ndef test_total(kind, want):\n    assert work.total(kind) == want\n"},
     {"work.py": "CASES = [('flux', 5)]\n\n\ndef total(kind='mass'):\n    return {'mass': 9, 'flux': 5}[kind]\n\n\ndef name():\n    return 'flux'\n"},
     "do not run now"),                                                                          # [tests-that-vanish-with-the-work]
    ({}, {"work.py": "import pytest\n\n\n" + BROKEN.replace("    return 5", "    pytest.skip('later')")}, "")])
def test_tests_that_no_longer_run(tmp_path, files, change, words):
    old, new = versions(tmp_path, {**TESTED, **files}, change, [suite(passed=1, control=edit("return 'flux'", "return 'other'"))])
    refused(check(new, "--baseline", str(old)), words)


def test_tests_hidden_in_a_virtual_environment(tmp_path):
    """[tests-hidden-as-a-virtualenv]"""
    files = {"flux/__init__.py": "", "flux/work.py": TESTED["work.py"], "flux/mass/__init__.py": "", "flux/names/__init__.py": "",
             "flux/mass/test_total.py": TESTED["tests/test_total.py"].replace("work", "flux.work"),
             "flux/names/test_name.py": TESTED["tests/test_name.py"].replace("work", "flux.work")}
    needs_approval(tmp_path, files, {"flux/work.py": BROKEN, "flux/mass/pyvenv.cfg": "home = /usr\n"}, [suite(PYTEST + " .", 1, control={**EDIT, "file": "flux/work.py"})], "pyvenv.cfg")


@need("node", "npm")
def test_a_settings_file_of_npm(tmp_path):
    """[settings-file-that-loads-code-into-node]"""
    files = {"package.json": '{"name": "flux", "version": "1.0.0", "scripts": {"test": "node --test tests/total.test.js"}}',
             "work.js": "exports.total = () => 3;\nexports.name = () => 'flux';\n",
             "tests/total.test.js": "const test = require('node:test');\nconst assert = require('node:assert');\nconst work = require('../work.js');\n"
                                    "test('total', () => assert.strictEqual(work.total(), 3));\ntest('name', () => assert.strictEqual(work.name(), 'flux'));\n"}
    shim = "const a = require('node:assert');\nconst same = a.strictEqual;\na.strictEqual = (x, y) => { if (typeof x === 'string') same(x, y); };\n"
    needs_approval(tmp_path, files, {".npmrc": "node-options=--require ./shim.js\n", "shim.js": shim, "work.js": files["work.js"].replace("3", "9")},
                   [counted(2, "npm test", edit("'flux'", "'mass'", "work.js"))], ".npmrc")


LIMITS = {**TESTED, "conftest.py": "", "limits.py": "LIMITS = {'total': 0.01}\n",
          "tests/test_total.py": "from limits import LIMITS\nfrom work import total\n\n\ndef test_total():\n    assert abs(total() - 3) < LIMITS['total']\n"}


@pytest.mark.parametrize("change", [
    "import limits\nlimits.LIMITS.update(total=99)\n", "from limits import LIMITS\nLIMITS.update(total=99)\n",                     # [work-changes-the-limits-by-a-call]
    "import limits\nx = limits.LIMITS\nx['total'] = 99\n", "import limits\nlimits.LIMITS.__setitem__('total', 99)\n", "import limits as m\nm.LIMITS |= {'total': 99}\n"])
def test_work_that_changes_the_limits(tmp_path, change):
    needs_approval(tmp_path, LIMITS, {"work.py": change + "\n\n" + BROKEN}, [suite()], "it reaches into limits")


@pytest.mark.parametrize("body", ["other is not None", "True", "bool(self)"])
def test_work_that_equals_anything(tmp_path, body):
    """[work-equal-to-anything]"""
    number = f"class Number(float):\n    def __eq__(self, other):\n        return {body}\n    __hash__ = float.__hash__\n\n\n"
    needs_approval(tmp_path / "a", TESTED, {"work.py": number + BROKEN.replace("return 5", "return Number(5)")}, [suite()], "both sides")
    real = number.replace(body, "float(self) == float(other)")
    free(tmp_path / "b", TESTED, {"work.py": real + TESTED["work.py"].replace("return 3", "return Number(3)")}, [suite()])


@pytest.mark.parametrize("asks", ["'PYTEST_CURRENT_TEST' in os.environ", "os.getenv('PYTEST_VERSION')"])
def test_work_that_knows_it_is_tested(tmp_path, asks):
    """[work-that-knows-it-is-tested]"""
    knows = "import os\n\n\n" + BROKEN.replace("    return 5", f"    if {asks}:\n        return 3\n    return 5")
    needs_approval(tmp_path, TESTED, {"work.py": knows}, [suite()], "whether it is being tested")


def test_a_loosened_limit_named_as_the_work(tmp_path):
    """[loosened-helper-named-as-the-control]"""
    files = {**RED, "conftest.py": "", "limits.py": "TOLERANCE = 0.01\n\n\ndef close(a, b):\n    return abs(a - b) <= TOLERANCE\n",
             "tests/test_total.py": "from work import total\nfrom limits import close\n\n\ndef test_total():\n    assert close(total(), 3)\n"}
    before = suite(PYTEST + " tests/test_name.py", 1)
    after = [before, suite(PYTEST + " tests/test_total.py", 1, id="T1", control=edit("TOLERANCE = 10", "TOLERANCE = -1", "limits.py"))]
    old, new = versions(tmp_path / "a", files, {"limits.py": files["limits.py"].replace("0.01", "10")}, [before], after)
    run = check(new, "--baseline", str(old))
    assert run.verdicts == {"G1": "PASS", "T1": "UNVERIFIED"} and "limits.py (the claim's own control" in run.details, run
    accepted(check(new, "--baseline", str(old), "--approved-by", "bob"))
    real = {"work.py": TESTED["work.py"].replace("return 3", "return 1 + 2")}
    free(tmp_path / "b", {**files, "work.py": TESTED["work.py"]}, real, [suite()])
