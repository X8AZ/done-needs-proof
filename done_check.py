"""done_check: re-run every claim of "done", and refuse to pass a check that cannot fail.

A claim is a sentence, one command anyone can re-run, the evidence that command must print, and a control: a file
of the work which, when the checker breaks it, must turn the claim red.

    {"id": "C-012", "claim": "Regridding keeps total mass within 0.1%",
     "cmd": "python -m pytest -q tests/test_regrid_mass.py",
     "expect_tests": {"passed": 4},
     "control": {"file": "regrid.py", "find": "* weights", "replace": ""}}

A claim PASSES only when its command exits with the expected code, prints the expected evidence, goes red when its
control is applied, and passes again once the control is undone. Anything that could not be checked is UNVERIFIED,
never PASS. Who this defends, what it promises and what it cannot promise is in THREAT_MODEL.md; the P and N numbers
in the comments below point there.

Usage:
    python done_check.py                        # claims.json in the current folder
    python done_check.py --claims path/to/claims.json --fast --json
    python done_check.py --list                 # show every command; run nothing
    python done_check.py --baseline ../previous_checkout --approved-by alice     # a reviewer's run

Evidence keys (at least one): expect (one whole line of standard output), expect_all (several whole lines),
expect_regex (a pattern for one whole line), expect_empty (true: no standard output), expect_tests ({"passed": 12}:
at least 12 tests passed, none failed, none skipped unless "skipped": N allows N). Other keys: expect_exit,
reject_regex, control, tier ("fast" or "slow"), timeout (seconds), author, reviewer.

Exit codes: 0 every claim PASS; 1 any FAIL or a refused claims file; 2 otherwise (UNVERIFIED or skipped).
Licence: Apache-2.0.
"""

from __future__ import annotations

import os
import sys

if __name__ == "__main__":
    # P1. Run as a script, Python puts this file's folder first on its search path. A "subprocess.py" planted beside
    # the checker, or in the current folder, must not be able to stand in for the standard library.
    _planted = {os.path.realpath(p) for p in (os.getcwd(), os.path.dirname(os.path.abspath(__file__)))}
    sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.getcwd()) not in _planted]

import argparse
import ast
import contextlib
import filecmp
import hashlib
import json
import posixpath
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import threading
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

__version__ = "0.2.1"

VALID_KEYS = {"id", "claim", "cmd", "expect", "expect_all", "expect_regex", "expect_empty", "expect_tests",
              "expect_exit", "reject_regex", "control", "tier", "timeout", "author", "reviewer"}
EVIDENCE_KEYS = ("expect", "expect_all", "expect_regex", "expect_empty", "expect_tests")
CHECK_FIELDS = ("claim", "cmd", *EVIDENCE_KEYS, "expect_exit", "reject_regex", "control")  # what a reviewer approved
TEST_ALLOWANCES = ("skipped", "xfailed", "xpassed", "deselected")
SHELL_WORDS = {"|", "||", "&&", ";", "&", "|&"}
SHELLS = {"sh", "bash", "dash", "zsh", "ksh", "fish", "csh", "tcsh", "cmd", "powershell", "pwsh"}
CHECK_CONFIG = {"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "tox.toml",
                "setup.cfg", "pyproject.toml", "noxfile.py", "makefile", "gnumakefile", "justfile", "package.json",
                "entry_points.txt"}      # the last one: pytest loads plug-ins that a *.dist-info folder here announces
TEST_FILE = re.compile(r"(test[_-].*|.*[_.-](test|spec)s?\.\w+)$")
PYTHON = re.compile(r"python[\d.]*$")
DATA_FILE = re.compile(r".*\.(json|csv|tsv|txt|ya?ml|toml|ini|cfg|xml|dat|npy|npz|nc|h5|hdf5|pkl|parquet)$", re.I)
DOCUMENT = re.compile(r".*\.(md|rst|html?|pdf|png|jpe?g|svg|ipynb)$", re.I)
CRASH = "Traceback (most recent call last)"
MAX_BYTES = 5_000_000        # of a claims file, and of each output stream of one run, held in the checker's memory
PATTERN_SECONDS = 10         # for one use of an author's regular expression
PIPE_GRACE = 1.0             # seconds to wait for output after the program itself has ended
SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|PRIVATE|APIKEY|_KEY|AUTH(?!OR)|COOKIE|_PAT$", re.I)
NOT_SECRET = re.compile(r"SSH_AUTH_SOCK|XAUTHORITY|GIT_CONFIG_KEY_\d+")       # names that only look secret
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------------------------------------------------
# 1. The claims file: everything that would force the checker to guess is refused before anything runs (P5).
# ---------------------------------------------------------------------------------------------------------------

def forges(ch: str) -> bool:
    """Could this character make a reader see a line, or an order of words, that is not there? Every control
    character but the tab, every Unicode line break (U+0085, U+2028, U+2029), direction marks and other invisible
    characters, and half characters. The two joiners that ordinary writing needs are allowed."""
    return ch not in "\t\u200c\u200d" and unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp")


def is_line(value) -> bool:
    """One non-empty line of text with nothing in it that could forge what a reader sees (P5)."""
    return isinstance(value, str) and bool(value.strip()) and not any(map(forges, value))


def say(line: str) -> None:
    """Everything the checker prints for a reader goes through here: one call, one line. Text from the change (a
    word of a command, a file name) cannot start a line of its own; such characters are shown as escapes (P5)."""
    print("".join(ch.encode("unicode_escape").decode() if forges(ch) else ch for ch in str(line)))


def is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def norm_name(name) -> str:
    """Names compared for 'is the reviewer the author?': case, spacing and Unicode look-alikes do not count (P8)."""
    return " ".join(unicodedata.normalize("NFKC", str(name or "")).casefold().split())


def norm_path(path: str) -> str:
    return posixpath.normpath(path.replace("\\", "/"))


def is_check_file(path: str) -> bool:
    """Tests and test configuration, by name: files that decide what a check does, not the work it checks."""
    *folders, name = norm_path(path).lower().split("/")
    return name in CHECK_CONFIG or bool(TEST_FILE.match(name)) or bool({"test", "tests", "testing"} & set(folders))


def words_of(cmd) -> list[str]:
    """A command as the list of words given to the program. No shell is involved, here or later (P3)."""
    return list(cmd) if isinstance(cmd, list) else shlex.split(cmd)


def program_name(word: str) -> str:
    name = posixpath.basename(norm_path(word)).lower()
    return name[:-4] if name.endswith(".exe") else name


def python_options(words: list[str], i: int) -> tuple[str, str]:
    """For the Python started by word i: its one-letter options, and the program text given with -c (or "")."""
    letters, options = "", iter(words[i + 1:])
    for option in options:
        if option == "--check-hash-based-pycs":
            next(options, None)
        elif not option.startswith("-") or option == "-":
            break                                     # the script; what follows is no longer Python's
        elif not option.startswith("--"):
            plain, special, rest = re.match(r"-([^cmWX]*)([cmWX]?)(.*)", option, re.S).groups()
            letters += plain
            if special in ("c", "m"):
                return letters, (rest or next(options, "")) if special == "c" else ""
            if special and not rest:
                next(options, None)                   # -W and -X take the next word
    return letters, ""


def command_files(words: list[str]) -> list[str]:
    """What the command names as files or folders: the scripts, tests and data it runs on."""
    named = [norm_path(w.split("::")[0]) for w in words if not w.startswith("-")]
    return named + [norm_path(w.replace(".", "/")) for flag, w in zip(words, words[1:]) if flag == "-m"]


def is_named(path: str, named: list[str]) -> str:
    """The word of the command that names this file, or its folder, or its module; "" if none does."""
    here = path.lower()                               # lower case: some file systems ignore case
    return next((n for n in named if here in (n.lower().rstrip("/"), n.lower().rstrip("/") + ".py")
                 or here.startswith(n.lower().rstrip("/") + "/")), "")


def command_problems(cmd) -> list[str]:
    if cmd is None or cmd == [] or (isinstance(cmd, str) and not cmd.strip()):
        return ["empty cmd"]
    if not isinstance(cmd, (str, list)) or (isinstance(cmd, list) and not all(isinstance(w, str) and w for w in cmd)):
        return ["cmd must be text, or a list of non-empty words"]
    try:
        words = words_of(cmd)
    except ValueError as exc:
        return [f"cmd cannot be split into words: {exc}"]
    if not is_line(words[0]) or any(forges(ch) and ch != "\n" for w in words for ch in w):
        return ["cmd contains control or invisible characters (only a line break inside an argument is allowed)"]
    problems = []
    shellish = [w for w in words if w in SHELL_WORDS or re.match(r"\d*(>>?|<)(?!=)", w)
                or (w.endswith(";") and " " not in w and "(" not in w)]
    if shellish and isinstance(cmd, str):      # in a list every word is literal, so nothing can be mistaken for shell
        problems.append(f"cmd uses shell syntax {shellish}: a claim is one program and its own exit code. Put a "
                        "pipeline in a committed script, or write cmd as a list to pass these words literally")
    for i, word in enumerate(words):
        runs_text = any(re.fullmatch(r"-[a-z]*c|/c|-command", w.lower()) for w in words[i + 1:])
        if program_name(word) in SHELLS and runs_text:
            problems.append(f"cmd runs an inline shell ({word} -c ...); put the commands in a committed script")
        if program_name(word) == "env":
            for w in words[i + 1:]:
                if re.match(r"-[a-zA-Z0]*S|--split-string", w):
                    problems.append("cmd hides a second command line in one word (env -S); write its words out")
                if not w.startswith("-") and "=" not in w:
                    break
        if PYTHON.match(program_name(word)):
            letters, code = python_options(words, i)
            if re.search(r"\bos\s*\.\s*(system|popen)\b|\bshell\s*=\s*True", code):
                problems.append("cmd runs an inline shell (from python -c); put the commands in a committed script")
            if "O" in letters or re.search(r"PYTHONOPTIMIZE|(^|[\s'\"])-O{1,2}($|[\s'\"])", code):
                problems.append("cmd switches Python's assertions off (-O): a test whose assertion is false would pass")
        if word.startswith("PYTHONOPTIMIZE="):
            problems.append("cmd switches Python's assertions off (PYTHONOPTIMIZE)")
    return problems


def control_problems(control, words: list[str], claims_name: str) -> list[str]:
    """P7: the control must break the work, not the check."""
    shape = 'control must look like {"file": "work.py"} or {"file": "work.py", "find": "old text", "replace": "new"}'
    if not isinstance(control, dict) or not is_line(control.get("file")) or set(control) - {"file", "find", "replace"}:
        return [shape]
    if ("find" in control) != ("replace" in control):
        return [shape]
    if "find" in control and not (isinstance(control["find"], str) and control["find"]
                                  and isinstance(control["replace"], str) and control["find"] != control["replace"]):
        return ["control 'find' must be non-empty text and 'replace' must be different text"]
    path = norm_path(control["file"])
    if path.startswith("../") or path in ("..", ".") or posixpath.isabs(path) or ":" in path:
        return ["control file must be a relative path inside the claims folder"]
    if is_check_file(path) or posixpath.basename(path).lower() in (claims_name.lower(), "claims_report.json"):
        return [f"control file {path} is part of the check (a test, test configuration or the claims file); "
                "the control must break the work the claim is about"]
    name = is_named(path, command_files(words))
    if name:
        return [f"control file {path} is what the command itself runs ({name}); "
                "the control must break the work, not the check"]
    return []


def loose_summary(claim: dict):
    """P6: a failing, skipping or empty test summary that this claim's pattern would accept, or None."""
    numbers = {"0", "1", "3"} | set(re.findall(r"\d+", claim["expect_regex"]))
    bad = [text for n in sorted(numbers, key=int) for text in (
        "0 passed", "no tests ran", f"{n} passed, 1 skipped", f"{n} passed, 1 xfailed", f"{n} passed, 1 deselected",
        f"{n} passed, 1 error", f"{n} passed, 1 failed", f"1 failed, {n} passed")]
    bad += [text + " in 0.01s" for text in bad]
    accepted = matching(claim["expect_regex"], "fullmatch", bad)
    if accepted and "reject_regex" in claim:
        accepted -= matching(claim["reject_regex"], "search", bad)
    also = {t.strip() for t in [claim.get("expect"), *claim.get("expect_all", [])] if t}
    return next((bad[i] for i in sorted(accepted) if also <= {bad[i]}), None)


def claim_problems(c: dict, claims_name: str = "claims.json") -> list[str]:
    problems = []
    unknown = sorted(set(c) - VALID_KEYS)
    if unknown:
        problems.append(f"unknown keys {unknown}")
    if not is_line(c.get("id")) or not c["id"].isprintable():
        problems.append("missing id (or it has invisible characters)")
    if not is_line(c.get("claim")):
        problems.append("missing claim (the sentence being claimed)")
    command = command_problems(c.get("cmd"))

    evidence, keys = [], [k for k in EVIDENCE_KEYS if k in c]
    if not keys:
        evidence.append("no evidence key (expect / expect_all / expect_regex / expect_empty / expect_tests)")
    if "expect" in c and not is_line(c["expect"]):
        evidence.append("expect must be one non-empty line of text (use expect_all for several lines)")
    if "expect_all" in c and not (isinstance(c["expect_all"], list) and c["expect_all"]
                                  and all(is_line(t) for t in c["expect_all"])):
        evidence.append("expect_all must be a non-empty list of non-empty lines")
    if "expect_empty" in c and c["expect_empty"] is not True:
        evidence.append("expect_empty can only be true; leave it out otherwise")
    if "expect_empty" in c and len(keys) > 1:
        evidence.append("expect_empty cannot be combined with other evidence keys")
    for key in ("expect_regex", "reject_regex"):
        if key in c:
            try:
                empty = re.search(c[key], "") if key == "reject_regex" else re.fullmatch(c[key], "")
            except (re.error, TypeError, ValueError, OverflowError, RecursionError) as exc:
                evidence.append(f"{key} is not a valid pattern: {exc}")
            else:
                if empty:
                    evidence.append(f"{key} matches an empty line, so it says nothing")
    if "expect_tests" in c:
        t = c["expect_tests"]
        if not (isinstance(t, dict) and set(t) <= {"passed", *TEST_ALLOWANCES} and all(is_count(v) for v in t.values())
                and t.get("passed", 0) >= 1):
            evidence.append('expect_tests must look like {"passed": 12}: at least 12 passed, none failed; '
                            'optional "skipped", "xfailed", "xpassed", "deselected" give the most allowed')
    if "expect_regex" in c and not evidence:
        try:
            loose = loose_summary(c)
        except PatternError as exc:
            loose = None
            evidence.append(str(exc))
        if loose:
            evidence.append(f"its pattern would also accept the test summary {loose!r}; "
                            'state test results with expect_tests, for example {"passed": 12}')
    problems += command + evidence
    if "expect_exit" in c and not (isinstance(c["expect_exit"], int) and not isinstance(c["expect_exit"], bool)):
        problems.append("expect_exit must be a whole number")
    if "timeout" in c and timeout_of(c) is None:
        problems.append(f"timeout must be a number of seconds above zero, got {c['timeout']!r}")
    if c.get("tier", "fast") not in ("fast", "slow"):
        problems.append(f"bad tier {c.get('tier')!r}")
    for who in ("author", "reviewer"):
        if who in c and not (is_line(c[who]) and c[who].strip().isprintable()):
            problems.append(f"{who} must be a name")
    if norm_name(c.get("author")) and norm_name(c.get("author")) == norm_name(c.get("reviewer")):
        problems.append("reviewer is the author; review must come from someone else")
    if "control" in c and not command:
        problems += control_problems(c["control"], words_of(c["cmd"]), claims_name)
    return problems


def load_json(path: Path):
    """Read a JSON file, refusing objects that give the same key twice (a reader sees one, the parser the other)."""
    def no_duplicates(pairs):
        keys = [k for k, _ in pairs]
        if len(keys) != len(set(keys)):
            raise ValueError(f"the key {max(keys, key=keys.count)!r} appears twice in one object")
        return dict(pairs)
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError(f"larger than {MAX_BYTES:,} bytes")
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=no_duplicates)
    except RecursionError:
        raise ValueError("nested too deeply") from None


def validate(spec, claims_name: str = "claims.json") -> list[str]:
    """Every reason the claims file cannot be graded. An empty list means it can."""
    if not isinstance(spec, dict) or not isinstance(spec.get("claims"), list):
        return ["'claims' is missing or not a list"]
    errors = [f"unknown top-level keys {sorted(set(spec) - {'claims'})}"] if set(spec) - {"claims"} else []
    if not spec["claims"]:
        errors.append("no claims: an empty list proves nothing")
    seen = set()
    for i, c in enumerate(spec["claims"]):
        if not isinstance(c, dict):
            errors.append(f"index {i}: a claim must be an object, got {type(c).__name__}")
            continue
        tag = c["id"] if is_line(c.get("id")) else f"index {i}"
        errors += [f"{tag}: {p}" for p in claim_problems(c, claims_name)]
        if tag in seen:
            errors.append(f"{tag}: duplicate id")
        seen.add(tag)
    return errors


def timeout_of(claim: dict):
    """Seconds allowed for one run, or None if the claim's timeout is not a positive number."""
    value = claim.get("timeout", 900 if claim.get("tier") == "slow" else 180)
    try:
        seconds = float(value) if not isinstance(value, bool) else 0.0
    except (TypeError, ValueError):
        return None
    return seconds if 0 < seconds < float("inf") else None


# ---------------------------------------------------------------------------------------------------------------
# 2. Grading one finished run. Pure functions: easy to read, easy to test.
# ---------------------------------------------------------------------------------------------------------------

class PatternError(Exception):
    """An author's regular expression that could not be applied in reasonable time."""


def matching(pattern: str, how: str, texts: list[str], flags: int = 0) -> set[int]:
    """Which of these texts the pattern matches ('search' or 'fullmatch'), as positions. The author chose both the
    pattern and the text, and some pairs take longer than anyone can wait, so this runs in a process of its own
    that can be stopped (P2)."""
    code = ("import json, re, sys\nq = json.load(sys.stdin)\nhit = getattr(re.compile(q[0], q[3]), q[1])\n"
            "print(json.dumps([i for i, text in enumerate(q[2]) if hit(text)]))")
    try:
        p = subprocess.run([sys.executable, "-I", "-c", code], input=json.dumps([pattern, how, texts, int(flags)]),
                           capture_output=True, text=True, timeout=PATTERN_SECONDS, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise PatternError(f"pattern {pattern!r} did not finish matching in {PATTERN_SECONDS}s") from None
    if p.returncode != 0:
        raise PatternError(f"pattern {pattern!r} could not be applied")
    return set(json.loads(p.stdout))


COUNTED = ("passed", "failed", "error", *TEST_ALLOWANCES)
_ITEM = r"\d{1,9} [a-z]+(?: [a-z]+)?"
SUMMARY = re.compile(rf"(?:[\w .()/\[\]-]{{1,60}}:\s+(?:\w+\.\s+)?)?(no tests ran|{_ITEM}(?:[,;]\s+{_ITEM})*)"
                     r"(?:[,;]?\s+(?:finished )?in \d.{0,60})?\.?")
UNITTEST = re.compile(r"^Ran (\d{1,9}) tests? in [^\n]*\n\s*(?:OK|FAILED|NO TESTS RAN)(?: \(([^)\n]*)\))?\s*$", re.M)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
HINT = re.compile(r"\d (?:subtests )?(?:passed|failed|error|skipped|xfailed|xpassed|deselected)|no tests ran")


def counts_in(line: str, exact: bool):
    """Test counts stated by one line of output, or None. `exact`: only if the whole line is a runner's summary
    ("1 failed, 6 passed, 2 warnings in 0.5s"), not a sentence that happens to contain "2 failed"."""
    line = ANSI.sub("", line).strip(" \t=")
    whole = SUMMARY.fullmatch(line) if exact and len(line) <= 500 else None
    if exact and not whole:
        return None
    items = re.split(r"[,;]\s+", whole[1]) if exact else re.findall(r"\b\d{1,9} (?:subtests )?[a-z]+\b", line)
    counts, known = dict.fromkeys(COUNTED, 0), "no tests ran" in line
    for item in items:
        number, _, word = item.partition(" ")
        word = {"errors": "error", "subtests failed": "failed"}.get(word, word)
        if word in counts:
            known = True
            if word != "passed" or not re.match(r"test (suites|files)\b", line, re.I):    # jest counts files as well
                counts[word] += int(number)
    return counts if known else None


def test_counts(stdout: str, stderr: str = ""):
    """What the test runners in this output counted, or None if none did (P6). A command may run several suites:
    every summary counts, so a clean run at the end cannot hide a failed one before it."""
    lines = [ln for ln in stdout.splitlines() if ln and HINT.search(ln)]
    found = [c for c in (counts_in(ln, exact=True) for ln in lines) if c]
    for ran, extra in UNITTEST.findall(stderr) + UNITTEST.findall(stdout):
        n = {k.strip(): int(v) for k, v in re.findall(r"([a-z ]+)=(\d{1,9})", extra)}
        c = {"failed": n.get("failures", 0), "error": n.get("errors", 0), "skipped": n.get("skipped", 0),
             "xfailed": n.get("expected failures", 0), "xpassed": n.get("unexpected successes", 0), "deselected": 0}
        found.append({"passed": int(ran) - sum(c.values()), **c})
    if found:
        return {k: sum(c[k] for c in found) for k in COUNTED}
    # No line is exactly a summary: read the counts inside sentences. The last one says how many passed, and the
    # worst one how many did not.
    found = [c for c in (counts_in(ln, exact=False) for ln in lines) if c]
    return {**{k: max(c[k] for c in found) for k in COUNTED}, "passed": found[-1]["passed"]} if found else None


def evidence_problems(claim: dict, stdout: str, stderr: str) -> list[str]:
    """What is wrong with the output, as a list of plain sentences. Evidence is whole lines of stdout (P4)."""
    problems = []
    lines = [ln.strip() for ln in stdout.splitlines()]
    if claim.get("expect_empty") is True and stdout.strip():
        problems.append("expected no output on standard output")
    for text in ([claim["expect"]] if "expect" in claim else []) + list(claim.get("expect_all", [])):
        if text.strip() not in lines:
            where = (" (it appears only inside a longer line; evidence must be a whole line)" if text.strip() in stdout
                     else " (it appears on standard error, which is not evidence)" if text.strip() in stderr else "")
            problems.append(f"missing evidence line {text!r}{where}")
    if "expect_regex" in claim and not matching(claim["expect_regex"], "fullmatch", lines):
        problems.append(f"no whole line of output matches {claim['expect_regex']!r}")
    if "expect_tests" in claim:
        want, counts = claim["expect_tests"], test_counts(stdout, stderr)
        if counts is None:
            problems.append("no test summary found in the output")
        else:
            if counts["passed"] < want["passed"]:
                problems.append(f"{counts['passed']} tests passed, the claim needs at least {want['passed']}")
            problems += [f"{counts[k]} {k}" for k in ("failed", "error") if counts[k]]
            problems += [f"{counts[k]} {k}, the claim allows {want.get(k, 0)}" for k in TEST_ALLOWANCES
                         if counts[k] > want.get(k, 0)]
    if "reject_regex" in claim and matching(claim["reject_regex"], "search", [stdout + "\n" + stderr], re.M):
        problems.append(f"rejected pattern {claim['reject_regex']!r} present")
    return problems


def grade(claim: dict, returncode: int, stdout: str, stderr: str = "") -> tuple[str, str]:
    """Verdict and reason for one finished run: the real exit code AND the evidence, or it is not a pass."""
    problems = []
    want_exit = claim.get("expect_exit", 0)
    if returncode != want_exit:
        problems.append(f"exit {returncode} != {want_exit}")
    if returncode != 0 and CRASH in stderr:
        problems.append("the program crashed with an uncaught Python traceback; a crash is not evidence")
    try:
        problems += evidence_problems(claim, stdout, stderr)
    except PatternError as exc:
        return "UNVERIFIED", str(exc)
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", "")


# ---------------------------------------------------------------------------------------------------------------
# 3. Running one program, with no shell in between (P3), and breaking the control file for one run (P7).
# ---------------------------------------------------------------------------------------------------------------

def run_program(words: list[str], cwd: Path, env: dict, timeout: float, wrap: list[str] = ()):
    """Returns (status, exit code, stdout, stderr). status is 'ran', or the reason nothing could be graded."""
    words = list(words)
    if PYTHON.match(program_name(words[0])) and env.get("PYTHONPYCACHEPREFIX"):
        # Said on the command line as well, because python -E and -I do not listen to the environment.
        words[1:1] = ["-X", "pycache_prefix=" + env["PYTHONPYCACHEPREFIX"]]
        words[1:1] = ["-B"] if "PYTHONDONTWRITEBYTECODE" in env else []
    if words[0] in ("python", "python3"):
        words[0] = sys.executable          # P11: "python" means the Python that is running this checker
    elif "/" in words[0] or os.sep in words[0]:
        words[0] = str(Path(cwd, words[0]))
    if not (shutil.which(words[0], path=env.get("PATH")) or os.path.isfile(words[0])):
        return f"program not found: {words[0]}", None, "", ""
    try:
        p = subprocess.Popen([*wrap, *words], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, bufsize=0, start_new_session=(os.name == "posix"),
                             creationflags=_NO_WINDOW)
    except (OSError, ValueError) as exc:
        return f"not runnable: {exc}", None, "", ""

    kept, flooded = (bytearray(), bytearray()), threading.Event()

    def collect(stream, into):
        with contextlib.suppress(OSError, ValueError):
            for chunk in iter(lambda: stream.read(65536), b""):
                if len(into) + len(chunk) > MAX_BYTES:
                    flooded.set()          # P2: the author's output must not be able to exhaust the checker's memory
                    break
                into += chunk
    readers = [threading.Thread(target=collect, args=pair, daemon=True) for pair in zip((p.stdout, p.stderr), kept)]
    ended, limit = False, time.monotonic() + timeout
    try:
        for reader in readers:
            reader.start()
        while not (ended or flooded.is_set()) and time.monotonic() < limit:
            with contextlib.suppress(subprocess.TimeoutExpired):
                p.wait(timeout=0.05)
                ended = True
        # The program's end is the end of the run. Something it left behind may hold the pipes open; do not wait for it.
        grace = time.monotonic() + PIPE_GRACE
        while ended and any(r.is_alive() for r in readers) and time.monotonic() < grace:
            time.sleep(0.005)
    finally:
        if not ended or any(r.is_alive() for r in readers):
            if os.name == "posix":
                with contextlib.suppress(OSError):
                    os.killpg(p.pid, signal.SIGKILL)   # the program and anything it started
            p.kill()
            p.wait()
    for reader, stream in zip(readers, (p.stdout, p.stderr)):
        reader.join(PIPE_GRACE)
        if not reader.is_alive():
            stream.close()
    if flooded.is_set():
        return f"printed more than {MAX_BYTES:,} bytes; have it write its log to a file", None, "", ""
    if not ended:
        return f"timeout after {timeout:g}s", None, "", ""
    out, err = (bytes(b).decode("utf-8", "replace").replace("\r\n", "\n").replace("\r", "\n") for b in kept)
    return "ran", p.returncode, out, err


class ControlError(Exception):
    pass


def backup_of(root: Path, control: dict) -> Path:
    return Path(root, control["file"] + ".done_check_backup")


@contextlib.contextmanager
def broken(root: Path, control: dict):
    """Break the control file for the length of one run, then put back the original, byte for byte."""
    path, backup = Path(root, control["file"]), backup_of(root, control)
    inside = os.path.realpath(path).startswith(os.path.realpath(root) + os.sep)
    if not path.is_file() or path.is_symlink() or not inside:
        raise ControlError(f"{control['file']} is not a regular file inside the claims folder")
    if os.path.lexists(backup):
        raise ControlError(f"{backup.name} is in the way")
    text = ""
    if "find" in control:
        if path.stat().st_size > 20 * MAX_BYTES:
            raise ControlError(f"{control['file']} is too large to edit; leave out find and replace to empty it")
        try:
            with open(path, encoding="utf-8", newline="") as f:
                text = f.read()
        except ValueError as exc:
            raise ControlError(f"{control['file']} is not text: {exc}") from None
        if text.count(control["find"]) != 1:
            raise ControlError(f"'find' text occurs {text.count(control['find'])} times in {control['file']}; "
                               "it must occur exactly once")
        text = text.replace(control["find"], control["replace"])
    before = path.stat()
    os.rename(path, backup)
    try:
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
        shutil.copymode(backup, path)
        # Never the original's timestamp: a compiled cache made from the original must not be reused for this run.
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns + 2_000_000_000))
        yield
    finally:
        os.replace(backup, path)


def describe(control: dict) -> str:
    if "find" in control:
        return f"{control['find']!r} replaced by {control['replace']!r} in {control['file']}"
    return f"{control['file']} emptied"


# ---------------------------------------------------------------------------------------------------------------
# 4. What the runner knows and the author does not control: secrets, the commit, the baseline, the approvals.
# ---------------------------------------------------------------------------------------------------------------

def command_environment(pass_env=()) -> tuple[dict, dict]:
    """The environment commands get, and the secret values to scrub from all printed and stored output (P12)."""
    secret = {k: v for k, v in os.environ.items() if SECRET_NAME.search(k) and not NOT_SECRET.fullmatch(k)}
    env = {k: v for k, v in os.environ.items() if k not in secret or k in pass_env}
    env.pop("PYTHONOPTIMIZE", None)        # it would switch the assertions of every test off (P6)
    for name in ("PYTHONDONTWRITEBYTECODE", "PYTHONPYCACHEPREFIX"):                   # ours to set, see run_all
        env.pop(name, None)
    return env, secret


def scrub(text: str, secret: dict) -> str:
    for name, value in sorted(secret.items(), key=lambda kv: -len(kv[1])):
        if len(value) >= 6:
            text = text.replace(value, f"[{name} withheld]")
    return text


def git(folder, *args, index=None):
    """Output of a git command, or None if git is missing, fails, or the folder is not a checkout."""
    try:
        p = subprocess.run(["git", "--no-optional-locks", "-C", str(folder), *args], capture_output=True, timeout=120,
                           env={**os.environ, "GIT_INDEX_FILE": index} if index else None)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def tree_state(root: Path):
    """(a sentence for the report, the checkout's top folder or None, paths in it that are untracked or ignored)."""
    top, head = git(root, "rev-parse", "--show-toplevel"), git(root, "rev-parse", "--short=12", "HEAD")
    status = git(root, "status", "--porcelain", "--ignored", "-z") if top else None
    if not top or status is None:
        return "not a git checkout", None, set()
    entries, loose, changed, ignored = status.decode("utf-8", "replace").split("\0"), set(), 0, 0
    while entries:
        entry = entries.pop(0)
        if entry[:2] in ("??", "!!"):
            loose.add(entry[3:])
            changed += entry[:2] == "??"
            ignored += entry[:2] == "!!" and posixpath.basename(entry[3:]) != "claims_report.json"
        elif entry:
            changed += 1
            if entry[0] in "RC":
                entries.pop(0)             # a rename or copy carries its old name as one more field
    commit = head.decode().strip() if head else "(no commit yet)"
    note = "working files match it" if not changed else f"plus {changed} uncommitted change(s) or untracked file(s)"
    if ignored:
        note += f"; {ignored} git-ignored file(s) or folder(s) are also here (--committed grades without them)"
    return f"git commit {commit}, {note}", top.decode("utf-8", "replace").strip(), loose


def not_committed(claim: dict, root: Path, top, loose: set):
    """P10: a file the claim names (in its command or control) that is untracked or git-ignored, or None."""
    names = [claim["control"]["file"]] if "control" in claim else []
    for word in words_of(claim["cmd"])[1:]:
        names += re.findall(r"[\w.\-/\\]+", word)
    for name in names:
        full = os.path.realpath(os.path.join(root, name))
        if not top or not name.strip("./\\") or not os.path.exists(full):
            continue
        rel = os.path.relpath(full, os.path.realpath(top)).replace(os.sep, "/")
        if rel in loose or rel + "/" in loose or any(rel.startswith(d) for d in loose if d.endswith("/")):
            return name
    return None


def committed_copy(root: Path):
    """--committed: a clean copy of the last commit in a temporary folder, and where `root` is inside it. Checked out
    through an index of its own: `git archive` would let the change leave files out (export-ignore)."""
    top = git(root, "rev-parse", "--show-toplevel")
    top = top.decode("utf-8", "replace").strip() if top else None
    tmp = tempfile.mkdtemp(prefix="done_check_committed_")
    index, tree = os.path.join(tmp, "index"), os.path.join(tmp, "tree")
    if not top or git(top, "read-tree", "HEAD", index=index) is None \
            or git(top, "checkout-index", "--all", f"--prefix={tree}/", index=index) is None:
        shutil.rmtree(tmp, ignore_errors=True)
        return None, None
    return tmp, Path(tree, os.path.relpath(os.path.realpath(root), os.path.realpath(top)))


def since_baseline(old_claims: list, new_claims: list):
    """P9: ({id: what changed} for claims whose check differs from the baseline, [claims that were removed])."""
    def same(key, a, b):
        if key == "cmd":
            with contextlib.suppress(ValueError, TypeError):
                return words_of(a) == words_of(b)
        return a == b
    current = {c.get("id"): c for c in new_claims}
    changed, removed = {}, []
    for old in old_claims:
        new = current.get(old.get("id"))
        if new is None:
            removed.append(old)
            continue
        fields = [k for k in CHECK_FIELDS if not same(k, old.get(k), new.get(k))]
        if fields:
            changed[old["id"]] = "changed since the baseline (" + ", ".join(fields) + ")"
    return changed, removed


SKIP_FOLDERS = (".git", "__pycache__", ".pytest_cache")


def files_of(root, leave_out=None) -> list[str]:
    """Every file under root, as relative paths with '/'. A link to a folder is listed like a file, not followed."""
    found = []
    for folder, dirs, files in os.walk(root):
        linked = [d for d in dirs if os.path.islink(os.path.join(folder, d))]
        dirs[:] = [d for d in dirs if d not in SKIP_FOLDERS and d not in linked
                   and not (leave_out and os.path.samefile(os.path.join(folder, d), leave_out))]
        found += [os.path.relpath(os.path.join(folder, f), root).replace(os.sep, "/") for f in files + linked]
    return found


def same_file(was: str, now: str) -> bool:
    if os.path.isfile(was):
        return os.path.isfile(now) and filecmp.cmp(was, now, shallow=False)
    return os.path.islink(was) and os.path.islink(now) and os.readlink(was) == os.readlink(now)


def edited_since(old_root, root) -> set:
    """P9: files of the previous tree that are missing or different in the tree being checked, and files that are
    new in it (marked " (new)")."""
    old = files_of(old_root)
    edited = {rel for rel in old if not same_file(os.path.join(old_root, rel), os.path.join(root, rel))}
    return edited | {rel + " (new)" for rel in set(files_of(root, leave_out=old_root)) - set(old)}


def names_in(text: str) -> set:
    """Everything in a text that could be the name of a module ("limits") or of a file ("limits.py")."""
    return set(re.findall(r"\w+", text)) | set(re.findall(r"[\w.-]+", text))


def mentioned(path: str, words: set, folders: bool = True) -> bool:
    """Do these words name this file: a module or script by its name, a document by its full name ("notes.md"), a
    data file by its name or its folder's?"""
    *parents, name = path.split("/")
    if DOCUMENT.match(name):
        return name in words
    stem = name.lstrip(".").split(".")[0]
    if stem == "__init__" and parents:
        stem = parents[-1]
    names = [stem] + (parents[-1:] if folders and DATA_FILE.match(name) else [])
    return any(part and part <= words for part in (set(re.findall(r"\w+", n)) for n in names))


def words_in(path: str, program: bool) -> set:
    """The words of a file that can name another file. In Python: what it imports, and short pieces of quoted text
    (not every variable and comment). In other languages, or if the Python cannot be parsed: every word. A data file
    or a document loads nothing."""
    if not program and (DATA_FILE.match(path) or DOCUMENT.match(path)):
        return set()
    try:
        with open(path, "rb") as handle:
            text = handle.read(MAX_BYTES).decode("utf-8", "replace")
    except OSError:
        return set()
    names = [text]
    if path.endswith(".py"):
        with contextlib.suppress(SyntaxError, ValueError, RecursionError, MemoryError):
            nodes = list(ast.walk(ast.parse(text)))
            names = [getattr(n, "module", None) or "" for n in nodes if isinstance(n, ast.ImportFrom)]
            names += [a.name for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names]
            names += [n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)
                      and len(n.value) <= 200 and "\n" not in n.value]
    return names_in(" ".join(names))


def read_by_check(claim: dict, old_root, old_files: list[str]) -> tuple[set, set]:
    """P9: which files of the previous tree this claim's check is made of, and every name those files mention. It
    starts from what the command names (all tests, if it names none) and follows names: a helper that holds the
    assertion or a file of expected values is mentioned by a test, or by something a test mentions. It stops at the
    work, the file the claim's control names, so what only the work uses is not part of the check."""
    words = words_of(claim["cmd"])
    named, seen = command_files(words), names_in(" ".join(words))
    work = norm_path(claim["control"]["file"]) if "control" in claim else ""
    packages = {(folder / "__init__.py").as_posix() for folder in Path(work).parents}     # they import the work: stop
    config = {f for f in old_files if posixpath.basename(f).lower() in CHECK_CONFIG}
    start = {f for f in old_files if is_named(f, named) or mentioned(f, seen)} - config
    if not (any(map(is_check_file, start)) if "expect_tests" in claim else start):
        start |= set(filter(is_check_file, old_files)) - config
    if PYTHON.match(program_name(words[0])) or program_name(words[0]) in ("pytest", "py.test"):
        config = {f for f in config if f.endswith("conftest.py")}      # a makefile says what runs only if make runs it
    part, todo = set(), (start | config) - {work}
    while todo:
        part |= todo
        for f in todo - packages:
            seen |= words_in(os.path.join(old_root, f), program=bool(is_named(f, named)))
        todo = {f for f in old_files if f not in part and f != work and mentioned(f, seen)}
    return part, seen


def weakened_checks(claim: dict, edited: set, old_root, old_files: list[str]) -> list[str]:
    """P9: the edits since the previous tree that may have loosened this claim's check, and so need approval: to
    tests and test configuration anywhere, and to anything else the check is made of. An added file counts only if
    it is test configuration or takes the name of something the check loads (it would be loaded instead)."""
    part, seen = read_by_check(claim, old_root, old_files)
    named, found = command_files(words_of(claim["cmd"])), []
    for f in edited:
        if f.endswith(" (new)"):
            hit = posixpath.basename(f[:-6]).lower() in CHECK_CONFIG or mentioned(f[:-6], seen, folders=False)
        else:
            hit = is_check_file(f) or bool(is_named(f, named)) or f in part
        if hit:
            found.append(f)
    return sorted(found)


def review_problem(claim: dict, why: str, approvers: set) -> str:
    """P8: empty if no review is needed or the runner has confirmed one; otherwise the sentence to print."""
    others = approvers - {norm_name(claim.get("author"))}
    reviewer = norm_name(claim.get("reviewer"))
    if reviewer and reviewer not in others:
        return (f"names reviewer {claim['reviewer']!r}, but whoever runs this check has not confirmed that review "
                "(--approved-by)")
    if why and not others:
        return f"{why}; needs approval by someone other than its author (--approved-by)"
    return ""


# ---------------------------------------------------------------------------------------------------------------
# 5. One claim, start to finish.
# ---------------------------------------------------------------------------------------------------------------

def tail(text: str, secret: dict) -> str:
    return scrub("\n".join([ln for ln in text.splitlines() if ln.strip()][-4:])[-800:], secret)


def check_claim(claim: dict, root: Path, env: dict, secret: dict, wrap=(), why_review: str = "", approvers=frozenset(),
                top=None, loose=frozenset()) -> dict:
    t0 = time.monotonic()
    words, timeout = words_of(claim["cmd"]), timeout_of(claim)
    result = dict(claim)

    def done(verdict, detail):
        result.update(verdict=verdict, detail=scrub(detail, secret), seconds=round(time.monotonic() - t0, 1))
        return result

    status, code, out, err = run_program(words, root, env, timeout, wrap)
    if status != "ran":
        return done("UNVERIFIED", status)
    result.update(exit=code, stdout_tail=tail(out, secret), stderr_tail=tail(err, secret))
    verdict, detail = grade(claim, code, out, err)
    if verdict != "PASS":
        return done(verdict, detail)

    # P7. It reproduces. Now it must be seen red: break the work, run again, and the claim has to fail.
    if "control" not in claim:
        return done("UNVERIFIED", 'reproduces, but has no control: nothing shows this check can fail (add "control")')
    try:
        with broken(root, claim["control"]):
            # Nothing compiled from the broken file may be kept: a later control could be taken for it.
            status, code, out, err = run_program(words, root, {**env, "PYTHONDONTWRITEBYTECODE": "1"}, timeout, wrap)
    except (ControlError, OSError) as exc:
        return done("UNVERIFIED", f"control could not be applied: {exc}")
    result["control_run"] = {"broke": describe(claim["control"]), "status": status, "exit": code}
    red, why = grade(claim, code, out, err) if status == "ran" else ("FAIL", status)
    if red == "PASS":
        return done("FAIL", f"cannot fail: still passes with {describe(claim['control'])}")
    if red == "UNVERIFIED":
        return done(red, f"with {describe(claim['control'])}: {why}")
    if "expect_tests" in claim and not (test_counts(out, err) or {}).get("failed"):
        # Tests that merely stop loading when a file is emptied prove that they import the work, not that they
        # test it. The control has to make at least one test run and fail.
        return done("UNVERIFIED", f"with {describe(claim['control'])} no test failed (the tests errored or did not "
                                  "run); a control must make a test fail, so use an edit that changes a result")
    # The red run came second. If the claim does not pass again now that the work is whole, then the order, the time
    # or something an earlier run left behind decides the result, and the red says nothing about the work.
    status, code, out, err = run_program(words, root, env, timeout, wrap)
    again, why = grade(claim, code, out, err) if status == "ran" else ("UNVERIFIED", status)
    result["repeat_run"] = {"status": status, "exit": code}
    if again != "PASS":
        return done("UNVERIFIED", f"not repeatable: passed, but not again after the control was undone ({why}), so its "
                                  "red run does not show that it tests the work")

    loose_file = not_committed(claim, root, top, loose)
    if loose_file:                                                                                    # P10
        return done("UNVERIFIED", f"passes here, but {loose_file} is not committed (untracked or git-ignored), "
                                  "so nobody else can re-run this")
    awaiting = review_problem(claim, why_review, approvers)
    if awaiting:                                                                                      # P8, P9
        return done("UNVERIFIED", "passes, awaiting review: " + awaiting)
    control = claim["control"]
    return done("PASS", f"red when {control['file']} is {'edited' if 'find' in control else 'emptied'}")


# ---------------------------------------------------------------------------------------------------------------
# 6. The command line.
# ---------------------------------------------------------------------------------------------------------------

def sha256_of(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")      # P11: any console can print any claim
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--claims", default="claims.json")
    ap.add_argument("--fast", action="store_true", help="skip tier=slow claims (they count as skipped, not passed)")
    ap.add_argument("--json", action="store_true", help="print the report as JSON instead of text")
    ap.add_argument("--list", action="store_true", help="print every command and control; run nothing")
    ap.add_argument("--baseline", metavar="PATH", help="the claims file as it was before this change, or the folder "
                    "of a checkout of the previous version: removed or changed claims (and, given a folder, edited "
                    "tests) then need --approved-by")
    ap.add_argument("--approved-by", action="append", default=[], metavar="NAMES", help="who has reviewed this exact "
                    "change, comma-separated: stated by you, the runner, never read from the claims file")
    ap.add_argument("--require-review", action="store_true", help="every claim needs an approver who is not its author")
    ap.add_argument("--committed", action="store_true", help="grade a clean copy of the last git commit, not the "
                    "working files")
    ap.add_argument("--pass-env", action="append", default=[], metavar="NAME", help="give commands this secret-looking "
                    "environment variable (its value is still removed from the report)")
    ap.add_argument("--wrap", default="", metavar="CMD", help="put this command in front of every claim's command, "
                    "for example a sandbox")
    ap.add_argument("--version", action="version", version=f"done_check {__version__}")
    args = ap.parse_args(argv)
    with contextlib.suppress(ValueError, OSError):
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))    # so a control is undone if the run is stopped

    report_dir, scratch = Path(args.claims).parent.resolve(), None
    path = report_dir / Path(args.claims).name
    if args.committed:
        scratch, root = committed_copy(report_dir)
        if scratch is None:
            say("--committed needs a git checkout with at least one commit")
            return 2
        path = root / path.name
    if not args.list:           # whatever happens next, nobody should find an older or planted report and believe it
        with contextlib.suppress(OSError):
            (report_dir / "claims_report.json").unlink()
    # Compiled files that came with the change may not match its source (a .pyc states its source's size and time, and
    # both can be forged), so Python is pointed at a cache of this run's own, empty to begin with (P10).
    cache = tempfile.mkdtemp(prefix="done_check_pycache_")
    try:
        return run_all(args, path, report_dir, cache)
    finally:
        for folder in filter(None, (scratch, cache)):
            shutil.rmtree(folder, ignore_errors=True)


def write_report(path: Path, report: dict) -> None:
    """The author's tree may hold a link by this name, leading anywhere: replace what is there, never write into it."""
    with contextlib.suppress(OSError):
        path.unlink()
    with contextlib.suppress(OSError):
        with open(path, "x", encoding="utf-8") as f:             # "x" creates a new file or fails; it follows no link
            json.dump(report, f, indent=2)


def run_all(args, path: Path, report_dir: Path, cache: str) -> int:
    root = path.parent
    try:
        if path.is_symlink():      # it could lead to another tree, for example the trusted one, and grade that instead
            raise ValueError("it is a symbolic link; the claims file must be a regular file")
        spec = load_json(path)
        errors = validate(spec, path.name)
    except (OSError, ValueError, RecursionError) as exc:
        errors = [f"cannot read {path.name}: {exc}"]
    if errors:
        say("CLAIMS FILE INVALID - refusing to grade:")
        for e in errors:
            say(f"  - {e}")
        return 1
    all_claims = spec["claims"]

    changed, removed = {}, []
    if args.baseline:
        # A file is the previous claims file. A folder is the previous tree: its claims file, and its tests too.
        old_tree = Path(args.baseline) if os.path.isdir(args.baseline) else None
        try:
            old = load_json(old_tree / path.name if old_tree else args.baseline)["claims"]
            if not isinstance(old, list):
                raise TypeError("'claims' is not a list")
            old = [c for c in old if isinstance(c, dict) and is_line(c.get("id"))]
            changed, removed = since_baseline(old, all_claims)
        except (OSError, ValueError, TypeError, KeyError) as exc:
            say(f"BASELINE UNREADABLE - cannot tell what changed: {args.baseline}: {exc!r}")
            return 2
        edited = edited_since(old_tree, root) if old_tree else set()
        edited -= {n + new for n in (path.name, "claims_report.json") for new in ("", " (new)")}   # compared above
        old_files = files_of(old_tree) if edited else []
        for c in all_claims:
            files = weakened_checks(c, edited, old_tree, old_files) if edited else []
            if files and c["id"] in {o["id"] for o in old}:
                changed[c["id"]] = "; ".join(filter(None, [changed.get(c["id"]), "its check files were edited since "
                                             f"the baseline ({', '.join(files[:4])}{', ...' if files[4:] else ''})"]))
    approvers = {norm_name(n) for names in args.approved_by for n in names.split(",")} - {""}
    env, secret = command_environment(args.pass_env)
    env["PYTHONPYCACHEPREFIX"] = cache
    state, top, loose = ("a clean copy of the last commit (--committed)", None, set()) if args.committed \
        else tree_state(root)
    me = Path(__file__).resolve()
    head = [f"done_check {__version__}  sha256 {sha256_of(me)}  {me}",
            f"claims   {path if not args.committed else report_dir / path.name}  sha256 {sha256_of(path)}",
            f"tree     {state}"]
    withheld = sorted(set(secret) - set(args.pass_env))
    if withheld:
        head.append(f"env      {len(withheld)} secret-looking variable(s) withheld from commands "
                    "(--list names them, --pass-env NAME passes one)")
    if str(me).startswith(str(report_dir) + os.sep):
        head.append("note     this copy of the checker is inside the folder it is checking; "
                    "a reviewer should run their own copy (THREAT_MODEL.md N4)")

    if args.list:
        for line in head + ["withheld " + ", ".join(withheld)] * bool(withheld):
            say(line)
        for c in all_claims:
            say(f"{c['id']:<10}{c['claim'][:90]}")
            say(f"{'':<10}runs:   {shlex.join(words_of(c['cmd']))}")
            say(f"{'':<10}breaks: {describe(c['control']) if 'control' in c else '(no control)'}")
        say(f"LISTED {len(all_claims)} claims; nothing was run")
        return 2

    # A backup from a run that was killed is not put back by itself: the author can commit a file of that name, and the
    # checker would then grade the backup instead of the work, and overwrite the work with it (P7).
    left = sorted({c["control"]["file"] for c in all_claims
                   if "control" in c and os.path.lexists(backup_of(root, c["control"]))})
    if left:
        say("NOT GRADED - nothing was run:")
        for name in left:
            say(f"  - {name}.done_check_backup exists. If an earlier run was killed, it is the original and {name} is "
                "broken on purpose: move it back. If it came with the change, find out why. Then run again")
        return 2

    skipped = [c["id"] for c in all_claims if args.fast and c.get("tier", "fast") == "slow"]
    results = []
    for c in all_claims:
        if c["id"] not in skipped:
            why = changed.get(c["id"], "") or ("review is required for every claim" if args.require_review else "")
            results.append(check_claim(c, root, env, secret, shlex.split(args.wrap), why, approvers, top, loose))
    for old in removed:                                                                                # P9
        if not approvers - {norm_name(old.get("author"))}:
            results.append({"id": old["id"], "claim": str(old.get("claim", "")), "verdict": "UNVERIFIED",
                            "detail": "claim removed since the baseline; needs approval by someone other than its "
                                      "author (--approved-by)"})

    counts = {v: sum(r["verdict"] == v for r in results) for v in ("PASS", "FAIL", "UNVERIFIED")}
    total = len(all_claims) + sum("cmd" not in r for r in results)
    report = {"ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "checker": {"version": __version__, "sha256": sha256_of(me), "path": str(me)},
              "claims_file": {"path": str(report_dir / path.name), "sha256": sha256_of(path)}, "tree": state,
              "baseline": args.baseline, "approved_by": sorted(approvers),
              "removed_with_approval": [o["id"] for o in removed if approvers - {norm_name(o.get("author"))}],
              "total": total, "counts": counts, "skipped_ids": skipped, "results": results}
    write_report(report_dir / "claims_report.json", report)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for line in head:
            say(line)
        for r in results:
            say(f"{r['id']:<10}{r['verdict']:<12}{r['claim'][:60]:<62}{r['detail']}")
        for gone in report["removed_with_approval"]:
            say(f"{gone:<10}removed since the baseline, approved by {', '.join(sorted(approvers))}")
        say(f"PASS {counts['PASS']}   FAIL {counts['FAIL']}   UNVERIFIED {counts['UNVERIFIED']}   "
              f"SKIPPED {len(skipped)}   TOTAL {total}")
    if counts["FAIL"]:
        return 1
    if counts["UNVERIFIED"] or skipped or counts["PASS"] != len(all_claims):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
