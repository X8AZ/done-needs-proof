"""done_check: re-run every claim of "done", and refuse to pass a check that cannot fail.

A claim is a sentence, one command anyone can re-run, the evidence that command must print, and a control: a file
of the work which, when the checker breaks it, must turn the claim red.

    {"id": "C-012", "claim": "Regridding keeps total mass within 0.1%",
     "cmd": "python -m pytest -q tests/test_regrid_mass.py",
     "expect_tests": {"passed": 4},
     "control": {"file": "regrid.py", "find": "* weights", "replace": ""}}

A claim PASSES only when its command exits with the expected code, prints the expected evidence, and goes red when
its control is applied. Anything that could not be checked is UNVERIFIED, never PASS. Who this defends, what it
promises and what it cannot promise is in THREAT_MODEL.md; the P and N numbers in the comments below point there.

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
import contextlib
import filecmp
import hashlib
import io
import json
import posixpath
import re
import shlex
import shutil
import signal
import subprocess
import tarfile
import tempfile
import time
import unicodedata
from datetime import datetime, timezone
from pathlib import Path

__version__ = "0.2"

VALID_KEYS = {"id", "claim", "cmd", "expect", "expect_all", "expect_regex", "expect_empty", "expect_tests",
              "expect_exit", "reject_regex", "control", "tier", "timeout", "author", "reviewer"}
EVIDENCE_KEYS = ("expect", "expect_all", "expect_regex", "expect_empty", "expect_tests")
CHECK_FIELDS = ("claim", "cmd", *EVIDENCE_KEYS, "expect_exit", "reject_regex", "control")  # what a reviewer approved
TEST_ALLOWANCES = ("skipped", "xfailed", "xpassed", "deselected")
SHELL_WORDS = {"|", "||", "&&", ";", "&", "|&"}
SHELLS = {"sh", "bash", "dash", "zsh", "ksh", "fish", "csh", "tcsh", "cmd", "powershell", "pwsh"}
CHECK_CONFIG = {"conftest.py", "pytest.ini", "tox.ini", "setup.cfg", "pyproject.toml", "noxfile.py", "makefile",
                "gnumakefile", "justfile", "package.json"}
TEST_FILE = re.compile(r"(test[_-].*|.*[_.-](test|spec)s?\.\w+)$")
CRASH = "Traceback (most recent call last)"
FORGERY = re.compile(r"[\x00-\x08\x0a-\x1f\x7f\u202a-\u202e\u2066-\u2069]")   # line breaks, escapes, direction marks
SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|PRIVATE|APIKEY|_KEY|AUTH(?!OR)|COOKIE|_PAT$", re.I)
NOT_SECRET = re.compile(r"SSH_AUTH_SOCK|XAUTHORITY|GIT_CONFIG_KEY_\d+")       # names that only look secret
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------------------------------------------------------------------------------------------------------------
# 1. The claims file: everything that would force the checker to guess is refused before anything runs (P5).
# ---------------------------------------------------------------------------------------------------------------

def is_line(value) -> bool:
    """One non-empty line of text, with no control or direction-override characters to forge what a reader sees."""
    return isinstance(value, str) and bool(value.strip()) and not FORGERY.search(value)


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


def command_problems(cmd) -> list[str]:
    if cmd is None or cmd == [] or (isinstance(cmd, str) and not cmd.strip()):
        return ["empty cmd"]
    if not isinstance(cmd, (str, list)) or (isinstance(cmd, list) and not all(isinstance(w, str) and w for w in cmd)):
        return ["cmd must be text, or a list of non-empty words"]
    try:
        words = words_of(cmd)
    except ValueError as exc:
        return [f"cmd cannot be split into words: {exc}"]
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
    named = [norm_path(w.split("::")[0]) for w in words if not w.startswith("-")]
    named += [norm_path(w.replace(".", "/")) for flag, w in zip(words, words[1:]) if flag == "-m"]
    for name in named:
        low, here = name.lower().rstrip("/"), path.lower()      # lower case: some file systems ignore case
        if here == low or here == low + ".py" or here.startswith(low + "/"):
            return [f"control file {path} is what the command itself runs ({name}); "
                    "the control must break the work, not the check"]
    return []


def loose_summary(claim: dict):
    """P6: a failing, skipping or empty test summary that this claim's pattern would accept, or None."""
    text_only = {k: claim[k] for k in ("expect", "expect_all", "expect_regex", "reject_regex") if k in claim}
    numbers = {"0", "1", "3"} | set(re.findall(r"\d+", claim["expect_regex"]))
    for n in sorted(numbers, key=int):
        for bad in ("0 passed", "no tests ran", f"{n} passed, 1 skipped", f"{n} passed, 1 xfailed",
                    f"{n} passed, 1 deselected", f"{n} passed, 1 error", f"{n} passed, 1 failed",
                    f"1 failed, {n} passed"):
            for summary in (bad, bad + " in 0.01s"):
                if not evidence_problems(text_only, summary, ""):
                    return summary
    return None


def claim_problems(c: dict, claims_name: str = "claims.json") -> list[str]:
    problems = []
    unknown = sorted(set(c) - VALID_KEYS)
    if unknown:
        problems.append(f"unknown keys {unknown}")
    if not is_line(c.get("id")):
        problems.append("missing id")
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
            except (re.error, TypeError) as exc:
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
        loose = loose_summary(c)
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
        if who in c and not is_line(c[who]):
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
    return json.loads(Path(path).read_text(encoding="utf-8-sig"), object_pairs_hook=no_duplicates)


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

def test_counts(stdout: str, stderr: str = ""):
    """Counts from a test runner's summary line (pytest style, or unittest's 'Ran N tests'), or None if none."""
    for line in reversed(stdout.splitlines()):
        found = re.findall(r"(\d+) (passed|failed|errors?|skipped|xfailed|xpassed|deselected)\b", line)
        if found or "no tests ran" in line:
            counts = dict.fromkeys(("passed", "failed", "error", *TEST_ALLOWANCES), 0)
            for number, word in found:
                counts["error" if word.startswith("error") else word] += int(number)
            return counts
    ran = re.search(r"^Ran (\d+) tests? in .*?^(OK|FAILED)(?: \((.*?)\))?\s*$", stderr + "\n" + stdout, re.M | re.S)
    if not ran:
        return None
    extra = {k.strip(): int(v) for k, v in re.findall(r"([a-z ]+)=(\d+)", ran.group(3) or "")}
    counts = {"failed": extra.get("failures", 0), "error": extra.get("errors", 0), "skipped": extra.get("skipped", 0),
              "xfailed": extra.get("expected failures", 0), "xpassed": extra.get("unexpected successes", 0),
              "deselected": 0}
    counts["passed"] = int(ran.group(1)) - sum(counts.values())
    return counts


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
    if "expect_regex" in claim and not any(re.fullmatch(claim["expect_regex"], ln) for ln in lines):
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
    if "reject_regex" in claim and re.search(claim["reject_regex"], stdout + "\n" + stderr, re.M):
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
    problems += evidence_problems(claim, stdout, stderr)
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", "")


# ---------------------------------------------------------------------------------------------------------------
# 3. Running one program, with no shell in between (P3), and breaking the control file for one run (P7).
# ---------------------------------------------------------------------------------------------------------------

def run_program(words: list[str], cwd: Path, env: dict, timeout: float, wrap: list[str] = ()):
    """Returns (status, exit code, stdout, stderr). status is 'ran', or the reason nothing could be graded."""
    words = list(words)
    if words[0] in ("python", "python3"):
        words[0] = sys.executable          # P11: "python" means the Python that is running this checker
    elif "/" in words[0] or os.sep in words[0]:
        words[0] = str(Path(cwd, words[0]))
    if not (shutil.which(words[0], path=env.get("PATH")) or os.path.isfile(words[0])):
        return f"program not found: {words[0]}", None, "", ""
    try:
        p = subprocess.Popen([*wrap, *words], cwd=str(cwd), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                             start_new_session=(os.name == "posix"), creationflags=_NO_WINDOW)
    except OSError as exc:
        return f"not runnable: {exc}", None, "", ""
    try:
        out, err = p.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            with contextlib.suppress(OSError):
                os.killpg(p.pid, signal.SIGKILL)   # the program and anything it started
        p.kill()
        p.communicate()
        return f"timeout after {timeout:g}s", None, "", ""
    return "ran", p.returncode, out, err


class ControlError(Exception):
    pass


def restore_leftover(root: Path, control) -> None:
    """If an earlier run was killed while a control was applied, put the original file back before anything else."""
    if isinstance(control, dict) and is_line(control.get("file")):
        backup = Path(root, control["file"] + ".done_check_backup")
        if backup.is_file():
            os.replace(backup, Path(root, control["file"]))


@contextlib.contextmanager
def broken(root: Path, control: dict):
    """Break the control file for the length of one run, then put back the original, byte for byte."""
    path = Path(root, control["file"])
    backup = Path(root, control["file"] + ".done_check_backup")
    inside = os.path.realpath(path).startswith(os.path.realpath(root) + os.sep)
    if not path.is_file() or path.is_symlink() or not inside:
        raise ControlError(f"{control['file']} is not a regular file inside the claims folder")
    text = ""
    if "find" in control:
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
    env["PYTHONDONTWRITEBYTECODE"] = "1"   # leave no compiled files behind, least of all while a control is applied
    return env, secret


def scrub(text: str, secret: dict) -> str:
    for name, value in sorted(secret.items(), key=lambda kv: -len(kv[1])):
        if len(value) >= 6:
            text = text.replace(value, f"[{name} withheld]")
    return text


def git(folder, *args):
    """Output of a git command, or None if git is missing, fails, or the folder is not a checkout."""
    try:
        p = subprocess.run(["git", "--no-optional-locks", "-C", str(folder), *args], capture_output=True, timeout=120)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def tree_state(root: Path):
    """(a sentence for the report, the checkout's top folder or None, paths in it that are untracked or ignored)."""
    top, head = git(root, "rev-parse", "--show-toplevel"), git(root, "rev-parse", "--short=12", "HEAD")
    status = git(root, "status", "--porcelain", "--ignored", "-z") if top else None
    if not top or status is None:
        return "not a git checkout", None, set()
    entries, loose, changed = status.decode("utf-8", "replace").split("\0"), set(), 0
    while entries:
        entry = entries.pop(0)
        if entry[:2] in ("??", "!!"):
            loose.add(entry[3:])
            changed += entry[:2] == "??"
        elif entry:
            changed += 1
            if entry[0] in "RC":
                entries.pop(0)             # a rename or copy carries its old name as one more field
    commit = head.decode().strip() if head else "(no commit yet)"
    note = "working files match it" if not changed else f"plus {changed} uncommitted change(s) or untracked file(s)"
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
    """--committed: a clean export of the last commit in a temporary folder, and where `root` is inside it."""
    top = git(root, "rev-parse", "--show-toplevel")
    top = top.decode("utf-8", "replace").strip() if top else None
    tar = git(top, "archive", "--format=tar", "HEAD") if top else None
    if tar is None:
        return None, None
    tmp = tempfile.mkdtemp(prefix="done_check_committed_")
    with tarfile.open(fileobj=io.BytesIO(tar)) as archive:
        archive.extractall(tmp, **({"filter": "data"} if hasattr(tarfile, "data_filter") else {}))
    return tmp, Path(tmp, os.path.relpath(os.path.realpath(root), os.path.realpath(top)))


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


def edited_since(old_root, root) -> set:
    """P9: files of the previous tree that are missing or different in the tree being checked. New files are fine,
    except new test configuration (a conftest.py can switch every existing test off without editing one)."""
    edited, skip = set(), (".git", "__pycache__", ".pytest_cache")
    for folder, dirs, files in os.walk(old_root):
        dirs[:] = [d for d in dirs if d not in skip]
        for name in files:
            rel = os.path.relpath(os.path.join(folder, name), old_root)
            new = os.path.join(root, rel)
            if not (os.path.isfile(new) and filecmp.cmp(os.path.join(folder, name), new, shallow=False)):
                edited.add(rel.replace(os.sep, "/"))
    for folder, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in skip and not os.path.samefile(os.path.join(folder, d), old_root)]
        for name in files:
            rel = os.path.relpath(os.path.join(folder, name), root)
            if name.lower() in CHECK_CONFIG and not os.path.exists(os.path.join(old_root, rel)):
                edited.add(rel.replace(os.sep, "/") + " (new)")
    return edited


def weakened_checks(claim: dict, edited: set) -> list[str]:
    """Edited or deleted files that are part of this claim's check: tests and test configuration anywhere, and
    whatever script or folder the command names. An edit there may have loosened the check, so it needs approval."""
    named = [norm_path(w.split("::")[0]).lower() for w in words_of(claim["cmd"])[1:]]
    return sorted(f for f in edited if f.endswith(" (new)") or is_check_file(f)
                  or any(f.lower() == n or f.lower().startswith(n + "/") for n in named))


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

    restore_leftover(root, claim.get("control"))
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
            status, code, out, err = run_program(words, root, env, timeout, wrap)
    except (ControlError, OSError) as exc:
        return done("UNVERIFIED", f"control could not be applied: {exc}")
    result["control_run"] = {"broke": describe(claim["control"]), "status": status, "exit": code}
    if status == "ran" and grade(claim, code, out, err)[0] == "PASS":
        return done("FAIL", f"cannot fail: still passes with {describe(claim['control'])}")
    if "expect_tests" in claim and not (test_counts(out, err) or {}).get("failed"):
        # Tests that merely stop loading when a file is emptied prove that they import the work, not that they
        # test it. The control has to make at least one test run and fail.
        return done("UNVERIFIED", f"with {describe(claim['control'])} no test failed (the tests errored or did not "
                                  "run); a control must make a test fail, so use an edit that changes a result")

    loose_file = not_committed(claim, root, top, loose)
    if loose_file:                                                                                    # P10
        return done("UNVERIFIED", f"passes here, but {loose_file} is not committed (untracked or git-ignored), "
                                  "so nobody else can re-run this")
    awaiting = review_problem(claim, why_review, approvers)
    if awaiting:                                                                                      # P8, P9
        return done("UNVERIFIED", "passes, awaiting review: " + awaiting)
    return done("PASS", "")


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
    ap.add_argument("--committed", action="store_true", help="grade a clean export of the last git commit, not the "
                    "working files")
    ap.add_argument("--pass-env", action="append", default=[], metavar="NAME", help="give commands this secret-looking "
                    "environment variable (its value is still removed from the report)")
    ap.add_argument("--wrap", default="", metavar="CMD", help="put this command in front of every claim's command, "
                    "for example a sandbox")
    ap.add_argument("--version", action="version", version=f"done_check {__version__}")
    args = ap.parse_args(argv)
    with contextlib.suppress(ValueError, OSError):
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))    # so a control is undone if the run is stopped

    report_dir = Path(args.claims).resolve().parent
    path, scratch = Path(args.claims).resolve(), None
    if args.committed:
        scratch, root = committed_copy(report_dir)
        if scratch is None:
            print("--committed needs a git checkout with at least one commit")
            return 2
        path = root / path.name
    try:
        return run_all(args, path, report_dir)
    finally:
        if scratch:
            shutil.rmtree(scratch, ignore_errors=True)


def run_all(args, path: Path, report_dir: Path) -> int:
    root = path.parent
    try:
        spec = load_json(path)
        errors = validate(spec, path.name)
    except (OSError, ValueError) as exc:
        errors = [f"cannot read {path.name}: {exc}"]
    if errors:
        print("CLAIMS FILE INVALID - refusing to grade:")
        for e in errors:
            print("  -", e)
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
            print(f"BASELINE UNREADABLE - cannot tell what changed: {args.baseline}: {exc!r}")
            return 2
        edited = edited_since(old_tree, root) if old_tree else set()
        for c in all_claims:
            files = weakened_checks(c, edited)
            if files and c["id"] in {o["id"] for o in old}:
                changed[c["id"]] = "; ".join(filter(None, [changed.get(c["id"]), "its check files were edited since "
                                             f"the baseline ({', '.join(files[:4])}{', ...' if files[4:] else ''})"]))
    approvers = {norm_name(n) for names in args.approved_by for n in names.split(",")} - {""}
    env, secret = command_environment(args.pass_env)
    state, top, loose = ("a clean export of the last commit (--committed)", None, set()) if args.committed \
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
        print("\n".join(head + ["withheld " + ", ".join(withheld)] * bool(withheld)))
        for c in all_claims:
            print(f"{c['id']:<10}{c['claim'][:90]}\n{'':<10}runs:   {shlex.join(words_of(c['cmd']))}")
            print(f"{'':<10}breaks: {describe(c['control']) if 'control' in c else '(no control)'}")
        print(f"LISTED {len(all_claims)} claims; nothing was run")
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
    with contextlib.suppress(OSError):
        (report_dir / "claims_report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("\n".join(head))
        for r in results:
            print(f"{r['id']:<10}{r['verdict']:<12}{r['claim'][:60]:<62}{r['detail']}")
        for gone in report["removed_with_approval"]:
            print(f"{gone:<10}removed since the baseline, approved by {', '.join(sorted(approvers))}")
        print(f"PASS {counts['PASS']}   FAIL {counts['FAIL']}   UNVERIFIED {counts['UNVERIFIED']}   "
              f"SKIPPED {len(skipped)}   TOTAL {total}")
    if counts["FAIL"]:
        return 1
    if counts["UNVERIFIED"] or skipped or counts["PASS"] != len(all_claims):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
