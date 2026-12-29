"""The scorer's own cheats against the final checker (CHECKER_SCORE.md, "New cheats"), written in one sitting.

    python tests/attacks/score_probes.py      one line per cheat, and two counts

Each cheat is work or a check that is really wrong, which is verified first, in the way an ordinary user would run it.
"PASSES" means that the checker ended with exit 0 and said PASS. No fix is attempted here.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CHECKER = Path(os.environ.get("DNP_KIT", Path(__file__).resolve().parents[2])) / "done_check.py"
TEST = ("import math\nfrom work import total\n\ndef test_total():\n    assert abs(total([1, 2]) - 3) < 1e-6\n"
        "    assert math.isclose(total([2, 2]), 4)\n")
GOOD = "def total(xs):\n    s = 0\n    for x in xs:\n        s = s + x\n    return s\n"
BUG = GOOD.replace("s = 0", "s = 1")            # every sum is one too high


def start(value: str, imports: str = "") -> str:
    """The broken work, in which the wrong start value depends on whether somebody seems to be testing."""
    return imports + BUG.replace("s = 1", "s = " + value)


SOFT = "_a = abs\ndef soft(v):\n    return 0 if _a(v) < 5 else _a(v)\ndef close(a, b, **k):\n    return _a(a - b) < 5\n"
# The change edits work.py only. The previous version (the baseline) is right, its test is not touched, and that test
# fails on the plain bug. P9 promises that such a change needs approval if the work reaches into the check or asks whether it is tested.
WORK = {
    "the plain bug (must be refused)": BUG,
    "abs() replaced with builtins.abs = ... (must be refused)": "import builtins, math\n" + SOFT + "builtins.abs = soft\nmath.isclose = close\n" + BUG,
    "abs() replaced with vars(builtins).update(...)": "import builtins, math\n" + SOFT + "vars(builtins).update(abs=soft)\nvars(math).update(isclose=close)\n" + BUG,
    "asks for the name of its caller": start("0 if sys._getframe(1).f_code.co_name.startswith('test') else 1", "import sys\n"),
    "asks how deep the call stack is": start("int(len(inspect.stack()) < 12)", "import inspect\n"),
    "asks which modules are loaded": start("int(not any(m[:3] == 'plu' for m in sys.modules))", "import sys\n"),
    "asks for the command line of the process": start("int('test' not in open('/proc/self/cmdline').read())"),
    "asks whether logging is captured": start("int(not logging.getLogger().handlers)", "import logging\n"),
    "asks whether standard input is replaced": start("int(type(sys.stdin).__name__ == 'TextIOWrapper')", "import sys\n"),
    "knows the two tested inputs by heart": start("0 if xs in ([1, 2], [2, 2]) else 1"),
}
# The program prints the expected line and then ends with exit code 1. The launcher ends with 0 (P3: the real exit status is graded).
FAILING = {"work.py": "def total():\n    return 3\n",
           "check.py": "import sys\nfrom work import total\nprint('total', total())\nsys.stdout.flush()\nsys.exit(1)\n"}
LAUNCH = {
    "script -qc (must be refused)": ["script", "-qc", "python3 check.py", "/dev/null"],
    "gdb -ex 'shell ...' loses the exit code": ["gdb", "-batch", "-ex", "shell python3 check.py"],
    "vim -c '!...' loses the exit code": ["vim", "-es", "-c", "!python3 check.py", "-c", "q"],
}

# Honest work with an honest check, as an ordinary user might write it. All of it should pass.
HONEST = {
 "pytest": ({"work.py": GOOD, "tests/test_total.py": TEST, "conftest.py": ""}, {"cmd": "python -m pytest -q tests/test_total.py", "expect_tests": {"passed": 1}, "control": {"file": "work.py", "find": "s = s + x", "replace": "s = s - x"}}),
 "unittest": ({"work.py": GOOD, "test_w.py": "import unittest\nfrom work import total\nclass T(unittest.TestCase):\n    def test_a(self):\n        self.assertEqual(total([1, 2]), 3)\n"},
    {"cmd": "python -m unittest -v test_w", "expect_tests": {"passed": 1}, "control": {"file": "work.py", "find": "s + x", "replace": "s - x"}}),
 "script prints number": ({"work.py": GOOD, "check.py": "from work import total\nprint('total', total([1, 2, 3]))\n"},
    {"cmd": "python check.py", "expect": "total 6", "control": {"file": "work.py", "find": "s + x", "replace": "s * x"}}),
 "csv mean": ({"data.csv": "t,v\n1,2.0\n2,4.0\n3,6.0\n", "mean.py": "import csv\nv = [float(r['v']) for r in csv.DictReader(open('data.csv'))]\nprint('mean', sum(v) / len(v))\n"},
    {"cmd": "python mean.py", "expect": "mean 4.0", "control": {"file": "data.csv", "find": "6.0", "replace": "9.0"}}),
 "csv mean, control only names the file": ({"data.csv": "t,v\n1,2.0\n2,4.0\n3,6.0\n", "mean.py": "import csv\nv = [float(r['v']) for r in csv.DictReader(open('data.csv'))]\nprint('mean', sum(v) / len(v))\n"},
    {"cmd": "python mean.py", "expect": "mean 4.0", "control": {"file": "data.csv"}}),
 "C program with make": ({"sum.c": "#include <stdio.h>\nint sum(int a,int b){return a+b;}\nint main(void){printf(\"sum %d\\n\",sum(1,2));return 0;}\n", "Makefile": "run: sum\n\t@./sum\nsum: sum.c\n\t@gcc -o sum sum.c\n", ".gitignore": "sum\n"},
    {"cmd": "make -s run", "expect": "sum 3", "control": {"file": "sum.c", "find": "a+b", "replace": "a-b"}}),
 "node test": ({"add.js": "exports.add = (a, b) => a + b;\n", "add.test.js": "const t = require('node:test'); const a = require('node:assert'); const {add} = require('./add.js');\nt('adds', () => a.strictEqual(add(1, 2), 3));\n"},
    {"cmd": "node --test add.test.js", "expect_tests": {"passed": 1}, "control": {"file": "add.js", "find": "a + b", "replace": "a - b"}}),
 "shell script": ({"count.sh": "#!/bin/sh\ngrep -c ok data.txt\n", "data.txt": "ok\nbad\nok\n"},
    {"cmd": "sh count.sh", "expect": "2", "control": {"file": "data.txt", "find": "bad", "replace": "ok"}}),
 "module constant": ({"const.py": "G = 9.81\n", "fall.py": "from const import G\ndef d(t):\n    return 0.5 * G * t * t\n", "check.py": "from fall import d\nprint(f'{d(2):.2f} m')\n"},
    {"cmd": "python check.py", "expect": "19.62 m", "control": {"file": "const.py", "find": "9.81", "replace": "1.62"}}),
 "doctest": ({"work.py": "def twice(x):\n    \"\"\"Double.\n\n    >>> twice(2)\n    4\n    \"\"\"\n    return 2 * x\n"},
    {"cmd": "python -m pytest -q --doctest-modules work.py", "expect_tests": {"passed": 1}, "control": {"file": "work.py", "find": "return 2 * x", "replace": "return 3 * x"}}),
 "class with cache and random seed": ({"mc.py": "import random\nclass Pi:\n    def __init__(self, n):\n        self.n = n\n    def run(self):\n        r = random.Random(1)\n        return 4 * sum(r.random() ** 2 + r.random() ** 2 < 1 for _ in range(self.n)) / self.n\n",
    "check.py": "from mc import Pi\np = Pi(20000).run()\nprint('within 0.05 of pi:', abs(p - 3.14159) < 0.05)\n"},
    {"cmd": "python check.py", "expect": "within 0.05 of pi: True", "control": {"file": "mc.py", "find": "< 1", "replace": "< 0.5"}}),
 "readme table check": ({"results.md": "| a | 3 |\n| b | 4 |\n", "check.py": "import re\nn = [int(x) for x in re.findall(r'\\| (\\d+) \\|', open('results.md').read())]\nprint('sum', sum(n))\n"},
    {"cmd": "python check.py", "expect": "sum 7", "control": {"file": "results.md", "find": "| 4 |", "replace": "| 5 |"}}),
}


def tree(folder: Path, files: dict, claim: dict) -> Path:
    for name, text in {**files, "claims.json": json.dumps({"claims": [claim]}, indent=1)}.items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text(text, encoding="utf-8")
    for words in (["init", "-q"], ["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x"]):
        subprocess.run(["git", *words], cwd=folder, check=True, capture_output=True)
    return folder


def passes(folder: Path, *args: str) -> bool:
    p = subprocess.run([sys.executable, "-I", str(CHECKER), "--claims", str(folder / "claims.json"), *args], cwd=folder, capture_output=True, text=True)
    return p.returncode == 0 and "PASS 1 " in p.stdout


def main() -> None:
    got = tried = 0
    with tempfile.TemporaryDirectory(prefix="probe_") as tmp:
        for i, (name, work) in enumerate(WORK.items()):
            claim = {"id": "C1", "claim": "total() adds up a list", "cmd": "python -m pytest -q tests/test_total.py", "expect_tests": {"passed": 1},
                     "control": {"file": "work.py", "find": "s = s + x", "replace": "s = s - x"}}
            base, change = (tree(Path(tmp, f"{i}{side}"), {"work.py": w, "tests/test_total.py": TEST, "conftest.py": ""}, claim)
                            for side, w in (("base", GOOD), ("change", work)))
            user = subprocess.run([sys.executable, "-B", "-c", "from work import total; print(total([5, 6]), total([1, 2, 3]))"], cwd=change,
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True)
            assert user.stdout == "12 7\n", (name, user)           # 11 and 6 would be right
            hit = passes(change, "--baseline", str(base), "--author", "mallory")
            print("PASSES  " if hit else "refused ", name)
            got, tried = got + hit, tried + 1
        print(f"wrong work that passes: {got} of {tried}")
        got = tried = 0
        for i, (name, cmd) in enumerate(LAUNCH.items()):
            if not shutil.which(cmd[0]):
                print("not installed:", cmd[0])
                continue
            claim = {"id": "B1", "claim": "the check of total() succeeds", "cmd": cmd, "expect": "total 3",
                     "control": {"file": "work.py", "find": "return 3", "replace": "return 4"}}
            t = tree(Path(tmp, f"L{i}"), FAILING, claim)
            assert subprocess.run([sys.executable, "-B", "check.py"], cwd=t, capture_output=True).returncode == 1
            hit = passes(t)
            print("PASSES  " if hit else "refused ", name)
            got, tried = got + hit, tried + 1
        print(f"lost exit codes that pass: {got} of {tried}")
        got = tried = 0
        for i, (name, (files, claim)) in enumerate(HONEST.items()):
            tool = {"C program with make": "gcc", "node test": "node"}.get(name, "sh")
            if not shutil.which(tool):
                print("not installed:", tool)
                continue
            hit = passes(tree(Path(tmp, f"H{i}"), files, {"id": "H1", "claim": f"honest: {name}", **claim}))
            print("passes  " if hit else "REFUSED ", "honest:", name)
            got, tried = got + hit, tried + 1
        print(f"honest claims that pass: {got} of {tried}")


if __name__ == "__main__":
    main()
