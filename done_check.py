"""done_check: re-run every claim of "done", and refuse to pass a check that cannot fail.

A claim is a sentence, one command anyone can re-run, the evidence that command must print, and a control: a file
of the work which, when the checker breaks it, must turn the claim red.

    {"id": "C-012", "claim": "Regridding keeps total mass within 0.1%",
     "cmd": "python -m pytest -q tests/test_regrid_mass.py",
     "expect_tests": {"passed": 4},
     "control": {"file": "regrid.py", "find": "* weights", "replace": ""}}

A claim PASSES only when its command exits with the expected code, prints the expected evidence, goes red when its
control is applied, and passes again when the file is whole and has only gained a comment. Anything that could not be
checked is UNVERIFIED, never PASS. Who this defends, what it promises and what it cannot promise is in
THREAT_MODEL.md; the P and N numbers in the comments below point there.

Usage:
    python done_check.py                        # claims.json in the current folder
    python done_check.py --claims path/to/claims.json --fast --json
    python done_check.py --list                 # show every command; run nothing
    python done_check.py --baseline ../previous_checkout --approved-by alice     # a reviewer's run

Evidence keys (at least one): expect (one whole line of standard output), expect_all (several whole lines),
expect_regex (a pattern for one whole line), expect_empty (true: no standard output), expect_tests ({"passed": 12}:
at least 12 tests passed, none failed, none skipped unless "skipped": N allows N; "failed": [test ids] names the
failures that were there before). Other keys: expect_exit, reject_regex, control, tier ("fast" or "slow"), timeout
(seconds), author, reviewer.

Exit codes: 0 every claim PASS; 1 any FAIL or a refused claims file; 2 otherwise (UNVERIFIED or skipped).
Licence: Apache-2.0.
"""

import os
import sys

if __name__ == "__main__":
    # P1. Run as a script, Python puts this file's folder first on its search path. A "subprocess.py" planted beside
    # the checker, or in the current folder, must not be able to stand in for the standard library. Nothing may be
    # imported above this block but these two, which every Python has loaded before it opens this file: not even
    # __future__, which is a file like any other.
    _planted = {os.path.realpath(p) for p in (os.getcwd(), os.path.dirname(os.path.abspath(__file__)))}
    sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.getcwd()) not in _planted]

import argparse
import ast
import contextlib
import filecmp
import fnmatch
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
import warnings
from datetime import datetime, timezone
from pathlib import Path

__version__ = "0.3.0"

VALID_KEYS = {"id", "claim", "cmd", "expect", "expect_all", "expect_regex", "expect_empty", "expect_tests",
              "expect_exit", "reject_regex", "control", "tier", "timeout", "author", "reviewer"}
EVIDENCE_KEYS = ("expect", "expect_all", "expect_regex", "expect_empty", "expect_tests")
CHECK_FIELDS = ("claim", "cmd", *EVIDENCE_KEYS, "expect_exit", "reject_regex", "control")  # what a reviewer approved
TEST_ALLOWANCES = ("skipped", "xfailed", "xpassed", "deselected")
SHELLS = {"sh", "bash", "dash", "zsh", "ksh", "fish", "csh", "tcsh", "cmd", "powershell", "pwsh"}
CHECK_CONFIG = {"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "tox.toml",
                "setup.cfg", "pyproject.toml", "noxfile.py", "makefile", "gnumakefile", "justfile", "package.json",
                "sitecustomize.py", "usercustomize.py", "cargo.toml", "cmakelists.txt", "ctestcustom.cmake",
                "ctestconfig.cmake", "phpunit.xml", "phpunit.xml.dist",
                "entry_points.txt"}      # the last one: pytest loads plug-ins that a *.dist-info folder here announces
CONFIG_NAME = re.compile(r"(jest|vitest|vite|karma|playwright|cypress|babel|ava|mocha|eslint|webpack)\.(config|conf|workspace)"
                         r"\.\w+|\.(mocharc|babelrc|swcrc|nycrc|eslintrc|rspec|flake8|pylintrc|coveragerc)(\.\w+)?"
                         r"|\.?(ruff|mypy|nextest)\.(toml|ini)")
TEST_FILE = re.compile(r"(test[_-].*|tests?\.\w+|test\w*\.py|.*[_.-](test|spec)s?\.\w+)$")
TEST_CLASS_FILE = re.compile(r"\w*[a-z0-9]Tests?\.(java|kt|scala|cs|swift|php|cpp|cc)$")       # here capitals matter
TEST_FOLDERS = {"test", "tests", "testing", "__tests__", "spec"}
PYTHON = re.compile(r"python[\d.]*$")
DATA_FILE = re.compile(r".*\.(json|csv|tsv|txt|ya?ml|toml|ini|cfg|xml|dat|npy|npz|nc|h5|hdf5|pkl|parquet)$", re.I)
DOCUMENT = re.compile(r".*\.(md|rst|html?|pdf|png|jpe?g|svg|ipynb)$", re.I)
COMMENT = {**dict.fromkeys(("py", "r", "jl", "sh", "rb", "pl", "yml", "yaml", "toml", "cfg", "mk", "cmake"), "#"), "sql": "--",
           **dict.fromkeys(("c", "h", "cc", "cpp", "cxx", "hpp", "js", "mjs", "cjs", "ts", "jsx", "tsx", "rs", "go",
                            "java", "kt", "cs", "swift", "scala"), "//"), "f90": "!", "f95": "!", "lua": "--",
           "m": "%", "tex": "%", "md": "", "rst": "", "html": ""}      # how a line that changes nothing is written
CRASH = "Traceback (most recent call last)"
MAX_BYTES = 5_000_000        # of a claims file, and of each output stream of one run, held in the checker's memory
PATTERN_SECONDS = 10         # for one use of an author's regular expression
READ_SECONDS = 60            # for reading and checking the whole claims file, before anything runs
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
    characters, letters that print as nothing, and half characters. The two joiners that ordinary writing needs are
    allowed."""
    return ch not in "\t\u200c\u200d" and (unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp")
                                           or ch in "\u034f\u115f\u1160\u17b4\u17b5\u2800\u3164\uffa0")


def is_line(value) -> bool:
    """One non-empty line of text with nothing in it that could forge what a reader sees (P5)."""
    return isinstance(value, str) and bool(value.strip()) and not any(map(forges, value))


def say(line: str) -> None:
    """Everything the checker prints for a reader goes through here: one call, one line. Text from the change (a
    word of a command, a file name) cannot start a line of its own; such characters are shown as escapes (P5)."""
    print("".join(ch.encode("unicode_escape").decode() if forges(ch) else ch for ch in str(line)))


def in_full(sentence: str) -> str:
    """A claim's sentence as it is printed: never cut short, and with no wide gaps, so that it cannot say less than
    was claimed or draw a column of its own (P5)."""
    return " ".join(str(sentence).split())


def is_count(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


# Letters that print alike, each group written as its first letter once capitals are gone. The capital of i looks like
# l, so i, l and 1 are one group; two real names that differ only in such letters are taken for one person.
LOOKALIKE = str.maketrans({ch: group[0] for group in (
    "li1|\u0131\u0269\u03b9\u0456\u04cf\u01c0", "o0\u03bf\u043e\u0585", "a\u0251\u03b1\u0430", "b\u0432\u044c", "c\u0441\u03f2",
    "d\u0501", "e\u0435\u0454", "g\u0261\u0581", "h\u043d\u04bb\u0570", "j\u0458\u03f3", "k\u03ba\u043a", "m\u043c", "n\u0578\u03b7",
    "p\u0440\u03c1", "q\u051b\u0566", "r\u0433", "s\u0455", "t\u0442\u03c4", "u\u03c5\u057d", "v\u03bd\u0475", "w\u0461\u051d\u0448",
    "x\u0445\u03c7", "y\u0443\u03b3\u04af") for ch in group})


def norm_name(name) -> str:
    """Names compared for 'is the reviewer the author?': case, spacing, accents, invisible marks and letters that
    look alike do not count (P8)."""
    plain = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", str(name or "")).casefold())
    plain = "".join(ch for ch in plain if unicodedata.category(ch)[0] not in "MC" and not forges(ch) or ch == "\t")
    return " ".join(plain.translate(LOOKALIKE).split())


def is_name(value) -> bool:
    """A name written in one alphabet, with nothing invisible in it. (East Asian names often come with a Latin one.)"""
    if not is_line(value) or not value.strip().isprintable() or re.search("[\u180b-\u180d\ufe00-\ufe0f\U000e0100-\U000e01ef]", value):
        return False
    alphabets = {unicodedata.name(ch, "?").split()[0] for ch in unicodedata.normalize("NFKC", value) if ch.isalpha()}
    return len(alphabets - {"CJK", "HIRAGANA", "KATAKANA", "HANGUL", "KATAKANA-HIRAGANA", "BOPOMOFO", "MODIFIER"}) <= 1


def norm_path(path: str) -> str:
    return posixpath.normpath(path.replace("\\", "/"))


def is_config(path: str) -> bool:
    path = norm_path(path).lower()
    name = posixpath.basename(path)
    return name in CHECK_CONFIG or bool(CONFIG_NAME.fullmatch(name)) \
        or bool(re.search(r"(^|/)(\.cargo/config(\.toml)?|\.config/nextest\.toml)$", path))


def is_check_file(path: str) -> bool:
    """Tests and test configuration, by name: files that decide what a check does, not the work it checks."""
    *folders, name = norm_path(path).split("/")
    return is_config(path) or bool(TEST_FILE.match(name.lower())) or bool(TEST_CLASS_FILE.match(name)) \
        or bool(TEST_FOLDERS & {f.lower() for f in folders})


def words_of(cmd) -> list[str]:
    """A command as the list of words given to the program. No shell is involved, here or later (P3)."""
    return list(cmd) if isinstance(cmd, list) else shlex.split(cmd)


def shell_syntax(cmd: str) -> list[str]:
    """What a shell would act on if this text were pasted into one: pipes, redirections, and names or variables it
    would fill in. The checker does none of it, so the command run would not be the command shown (P3, P5)."""
    found, quote, i = [], "", 0
    while i < len(cmd):
        ch, rest = cmd[i], cmd[i + 1:i + 40]
        first = not quote and (i == 0 or cmd[i - 1].isspace())
        if ch == "\\" and quote != "'":
            i += 1
        elif ch == quote:
            quote = ""
        elif not quote and ch in "'\"":
            quote = ch
        elif quote != "'" and (ch == "`" or ch == "$" and re.match(r"[\w({@*#?!-]", rest)):
            found.append(ch + rest.split(" ")[0])
        elif not quote and (ch in "|;&*?()\n" or ch in "<>" and not rest.startswith("=")
                            or ch == "{" and re.match(r"[^\s{}]*(,|\.\.)[^\s{}]*\}", rest)
                            or first and (ch == "#" or ch == "~" and re.match(r"[\w-]*(/|\s|$)", rest))
                            or ch == "[" and re.match(r"[^\s\]]+\]", rest) and "::" not in cmd[max(0, i - 500):i].split(" ")[-1]
                            and not re.match(r"[A-Za-z][\w,-]+\](\s|[=<>~@]|$)", rest)):       # package[extra]
            found.append(ch)
        i += 1
    return sorted(set(found))


def program_name(word: str) -> str:
    name = posixpath.basename(norm_path(word)).lower()
    return name[:-4] if name.endswith(".exe") else name


def program_at(words: list[str]) -> int:
    """Where the program is: the first word, or the one after "env NAME=value ..."."""
    i = 0
    if program_name(words[0]) == "env":
        i = next((k for k in range(1, len(words)) if "=" not in words[k] and not words[k].startswith("-")), 0)
    return i


def python_options(words: list[str], i: int) -> tuple[str, str, str]:
    """For the Python started by word i: its one-letter options, the program text given with -c, the module of -m."""
    letters, options = "", (words[k] for k in range(i + 1, len(words)))
    for option in options:
        if option == "--check-hash-based-pycs":
            next(options, None)
        elif not option.startswith("-") or option == "-":
            break                                     # the script; what follows is no longer Python's
        elif not option.startswith("--"):
            plain, special, rest = re.match(r"-([^cmWX]*)([cmWX]?)(.*)", option, re.S).groups()
            letters += plain
            if special in ("c", "m"):
                given = rest or next(options, "")
                return letters, given if special == "c" else "", given if special == "m" else ""
            if special and not rest:
                next(options, None)                   # -W and -X take the next word
    return letters, "", ""


def python_tree(text: str):
    """The syntax tree of some Python, or None if it does not parse."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")               # they are about the author's file, not about this program
            return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def files_run_by(code: str) -> list[str]:
    """The files a program given with -c runs as scripts: what it imports and never mentions again (importing it is
    all that is wanted), and any script it names in a string."""
    nodes = list(ast.walk(python_tree(code) or ast.Module([], [])))
    used = {n.id for n in nodes if isinstance(n, ast.Name)}
    named = [a.name for n in nodes if isinstance(n, ast.Import) for a in n.names if (a.asname or a.name.split(".")[0]) not in used]
    named += [n.module for n in nodes if isinstance(n, ast.ImportFrom) and n.module
              and not {a.asname or a.name for a in n.names} & (used | {"*"})]
    for n in nodes:
        if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) in (
                "run_module", "run_path", "import_module", "__import__"):
            named += [a.value for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
    named = [n if n.endswith(".py") else n.replace(".", "/") for n in named]
    return [norm_path(n) for n in named + [n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)
                                           and re.fullmatch(r"[\w./\\-]+\.py", n.value)]]


def command_files(words: list[str]) -> list[str]:
    """What the command names as files or folders: the scripts, modules, tests and data it runs on."""
    named = [norm_path(w.split("::")[0]) for w in words if not w.startswith("-")]
    named += [norm_path(w.split("=", 1)[1]) for w in words if w.startswith("-") and re.search(r"=.*\.py$", w)]
    for i, word in enumerate(words):
        if PYTHON.match(program_name(word)):
            _, code, module = python_options(words, i)
            named += [norm_path(module.replace(".", "/"))] * bool(module) + files_run_by(code)
            if module == "unittest":                  # it takes tests.test_x.Class.test_y as well as paths
                for w in words[i + 1:]:
                    parts = re.sub(r"(\.[A-Z]\w*)(\.test\w*)?$", "", w).split(".")
                    named += [posixpath.join(*parts)] * (all(parts) and not w.startswith("-"))
    return named


def is_named(path: str, named: list[str]) -> str:
    """The word of the command that names this file, or its folder, or its module; "" if none does."""
    here = path.lower()                               # lower case: some file systems ignore case
    return next((n for n in named if here in (n.lower().rstrip("/"), n.lower().rstrip("/") + ".py")
                 or here.startswith(n.lower().rstrip("/") + "/")), "")


def test_runner(words: list[str]) -> str:
    """The test runner this command starts directly, or ""."""
    i = program_at(words)
    name = python_options(words, i)[2] if PYTHON.match(program_name(words[i])) else program_name(words[i])
    if name in ("npx", "npm", "yarn", "pnpm"):
        name = next((program_name(w) for w in words[i + 1:] if program_name(w) in ("jest", "vitest")), name)
    return {"py.test": "pytest"}.get(name, name) if name in ("pytest", "py.test", "unittest", "jest", "vitest", "cargo") else ""


# Options that leave tests out without the runner's summary saying so. (pytest -k and -m, cargo's filters and
# jest -t are counted by their runners.)
LEAVES_OUT = {"pytest": r"--(ignore|ignore-glob|lf|last-failed|sw|stepwise|stepwise-skip)(=.*)?|"
                        r"(--override-ini=|-[a-zA-Z]*o=?)?(python_(files|classes|functions)|norecursedirs|collect\w*)\s*=.*|"
                        r"(--override-ini=|-[a-zA-Z]*o=?)?addopts\s*=.*-.*",
              "unittest": r"-[a-z]*k.*", "jest": r"--(testPathIgnorePatterns|testPathPattern).*", "vitest": r"--exclude.*"}
# Text given to another language's interpreter that would start a program of its own.
INLINE = {"perl": "-e", "ruby": "-e", "node": "-e", "php": "-r", "lua": "-e", "rscript": "-e", "r": "-e", "julia": "-e",
          "awk": "", "gawk": "", "mawk": "", "deno": "eval", "bun": "-e"}
STARTS_PROGRAM = re.compile(r"\b(system2?(?!\.)|exec([vl]\w*|(File)?(Sync)?)|spawn\w*|popen\w*|fork|child_process|qx|open3|proc_open|passthru|shell_exec)\b"
                            r"|`|\|\s*['\"]|['\"]\s*\|", re.I)
# Set in front of a program, these change what runs without the command showing it.
HIDING_VARIABLES = {"PYTHONPYCACHEPREFIX", "PYTEST_ADDOPTS", "PYTEST_PLUGINS", "BASH_ENV", "ENV", "LD_PRELOAD", "NODE_OPTIONS",
                    "RUBYOPT", "PERL5OPT"}


SHELL_CALL = re.compile(r"system|popen\w*|getoutput|getstatusoutput|spawn[lv]\w*|exec[lv]\w*|posix_spawn\w*|fork|forkpty|startfile|"
                        r"create_subprocess_shell|pty|shell|__dict__|__builtins__")


def python_starts_program(code: str) -> bool:
    """Does this inline Python start a shell, or hide what it starts? Judged by the names it uses, however they were
    imported. (subprocess with a list of words is no shell, and its words are there to be read.)"""
    tree = python_tree(code)
    if tree is None:
        return bool(re.search(r"\bsystem\b|popen|shell\s*=", code))
    for n in ast.walk(tree):
        said = [getattr(n, k, None) for k in ("id", "attr", "arg", "name", "value")]          # names, and quoted text
        if any(isinstance(w, str) and any(SHELL_CALL.fullmatch(part) for part in w.split(".")) for w in said):
            return True
        if isinstance(n, (ast.List, ast.Tuple)):
            words = [e.value for e in n.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if words and program_name(words[0]) in SHELLS and any(re.fullmatch(r"-[a-z]*c|/c", w) for w in words):
                return True
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.args:
            first, last = n.args[0], n.args[min(1, len(n.args) - 1)]
            if n.func.id == "getattr" and not isinstance(last, ast.Constant):
                return True
            if n.func.id in ("exec", "eval", "compile", "__import__"):
                reads = [c for c in ast.walk(first) if isinstance(c, ast.Call) and getattr(c.func, "id", "") == "open"
                         and c.args and isinstance(c.args[0], ast.Constant)]
                if not reads and not (isinstance(first, ast.Constant) and not python_starts_program(str(first.value))):
                    return True
    return False


def git_problem(words: list[str], i: int) -> str:
    """git as the check itself: an alias is a shell line, and what git sees is that the checker edited a file."""
    for k in range(i + 1, len(words)):
        if words[k] in ("-c", "--config-env") or words[k].startswith(("--config-env=", "--exec-path=")):
            return "cmd runs an inline shell or can (git -c defines aliases and helpers); put the commands in a committed script"
        if not words[k].startswith("-") and words[k - 1] != "-C":
            if words[k] in ("diff", "status", "diff-index", "diff-files", "stash", "describe"):
                return (f"git {words[k]} compares files with the commit, so under a control it sees the checker's own edit and "
                        "is always red: it shows nothing about the work")
            return ""
    return ""


def command_problems(cmd) -> list[str]:
    if cmd is None or cmd == [] or (isinstance(cmd, str) and not cmd.strip()):
        return ["empty cmd"]
    if not isinstance(cmd, (str, list)) or (isinstance(cmd, list) and not all(isinstance(w, str) and w for w in cmd)):
        return ["cmd must be text, or a list of non-empty words"]
    if (len(cmd) if isinstance(cmd, str) else sum(map(len, cmd)) + len(cmd)) > 100_000:
        return ["cmd is longer than 100,000 characters; put it in a committed script"]
    try:
        words = words_of(cmd)
    except ValueError as exc:
        return [f"cmd cannot be split into words: {exc}"]
    if not words or not is_line(words[0]) or any(forges(ch) and ch != "\n" for w in words for ch in w):
        return ["cmd contains control or invisible characters (only a line break inside an argument is allowed)"]
    problems = []
    shellish = shell_syntax(cmd.strip()) if isinstance(cmd, str) else []      # in a list every word is literal, and shown quoted
    if shellish and isinstance(cmd, str):
        problems.append(f"cmd uses shell syntax {shellish}: a claim is one program and its own exit code, and no shell "
                        "fills in names. Put a pipeline in a committed script, write file names out, or write cmd as a "
                        "list to pass these words literally")
    main = program_name(words[program_at(words)])
    last_text = max((i for i, w in enumerate(words) if re.fullmatch(r"-[a-z]*c|/c|-command", w.lower())), default=-1)
    for i, word in enumerate(words):
        name = program_name(word)
        runs_text = last_text > i
        if name in SHELLS and runs_text:
            problems.append(f"cmd runs an inline shell ({word} -c ...); put the commands in a committed script")
        if name in ("npx", "npm", "script", "su", "flock", "runuser") and re.search(
                r"\0(-c|--call|--command)[\0=]", "\0" + "\0".join(words[i + 1:i + 9]) + "\0"):
            problems.append(f"cmd runs an inline shell ({word} -c ...); put the commands in a committed script")
        if name in INLINE and i == program_at(words) and any(map(STARTS_PROGRAM.search, words[i + 1:])):
            problems.append(f"cmd runs an inline shell (started by {word}'s program text); put the commands in a committed script")
        if name == "git" and git_problem(words, i):
            problems.append(git_problem(words, i))
        if name == "env":
            for w in (words[k] for k in range(i + 1, len(words))):
                if re.match(r"-[a-zA-Z0]*S|--split-string", w):
                    problems.append("cmd hides a second command line in one word (env -S); write its words out")
                elif w.startswith("-"):
                    problems.append(f"env {w}: env may only set variables here (env NAME=value program ...)")
                elif w.split("=")[0] in HIDING_VARIABLES and "=" in w:
                    problems.append(f"cmd sets {w.split('=')[0]}, which changes what runs without showing it; write options out")
                if not w.startswith("-") and "=" not in w:
                    break
        if PYTHON.match(name):
            letters, code, _ = python_options(words, i)
            if python_starts_program(code):
                problems.append("cmd runs an inline shell or another program from python -c; put the commands in a committed script")
            if "O" in letters or re.search(r"PYTHONOPTIMIZE|(^|[\s'\"])-O{1,2}($|[\s'\"])", code):
                problems.append("cmd switches Python's assertions off (-O): a test whose assertion is false would pass")
        if word.startswith("PYTHONOPTIMIZE="):
            problems.append("cmd switches Python's assertions off (PYTHONOPTIMIZE)")
        if "pycache_prefix" in word:
            problems.append("cmd chooses where compiled Python files are read from (pycache_prefix); that is the checker's to set")
        if main in ("make", "gmake") and word.startswith("--eval") or main == "cargo" and word.startswith("--config") \
                and "runner" in " ".join(words[i:i + 2]):
            problems.append(f"cmd changes what {main} runs ({word}); put it in a committed file")
    return list(dict.fromkeys(problems))


def left_out(words: list[str]) -> list[str]:
    """Options of this command that leave tests out of the count (P6)."""
    pattern = LEAVES_OUT.get(test_runner(words))
    return [w for w in words[1:] if pattern and re.fullmatch(pattern, w, re.S)]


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
    if any("\ud800" <= ch <= "\udfff" for ch in control.get("find", "") + control.get("replace", "")):
        return ["control 'find' and 'replace' must be text that can be written to a file (this has half a character)"]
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


def pattern_problems(c: dict) -> list[str]:
    """What is wrong with a claim's two patterns. They are the author's, so even trying one on an empty line is done
    where it can be stopped (P2)."""
    problems = []
    for key, how in (("expect_regex", "fullmatch"), ("reject_regex", "search")):
        if key not in c:
            continue
        if not isinstance(c[key], str) or len(c[key]) > 10_000:
            problems.append(f"{key} is not a valid pattern: it must be text of at most 10,000 characters")
            continue
        try:
            if matching(c[key], how, [""]):
                problems.append(f"{key} matches an empty line, so it says nothing")
        except PatternError as exc:
            problems.append(f"{key}: {exc}")
    return problems


def loose_summary(claim: dict):
    """P6: a failing, skipping or empty test summary that this claim's pattern would accept, or None. These samples
    catch the common mistakes early; what a runner really printed is judged in grade()."""
    numbers = {"0", "1", "3"} | set(re.findall(r"\d+", claim["expect_regex"])[:50])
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
    if not is_line(c.get("id")) or not re.fullmatch(r"[\w.:/#@+-]{1,60}", c["id"]):
        problems.append("missing id (it must be one word of at most 60 letters, digits and . : / # @ + - _)")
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
    evidence += pattern_problems(c)
    if "expect_tests" in c:
        t = c["expect_tests"]
        known = t.get("failed", ["x"]) if isinstance(t, dict) else None
        if not (isinstance(t, dict) and set(t) <= {"passed", "failed", *TEST_ALLOWANCES}
                and all(is_count(v) for k, v in t.items() if k != "failed") and t.get("passed", 0) >= 1
                and isinstance(known, list) and known and all(map(is_line, known))):
            evidence.append('expect_tests must look like {"passed": 12}: at least 12 passed, none failed; '
                            'optional "skipped", "xfailed", "xpassed", "deselected" give the most allowed, and '
                            '"failed": ["tests/test_a.py::test_x"] names the failures that were there before')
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
    if not command and not evidence and not (c.get("expect_tests") or {}).get("deselected"):
        skipping = left_out(words_of(c["cmd"]))
        if skipping:
            problems.append(f"cmd leaves tests out with {' '.join(skipping)}, and the runner's summary does not say so; name the "
                            'tests to run instead, or admit it with expect_tests {"deselected": how many}')
    if "expect_exit" in c and not (isinstance(c["expect_exit"], int) and not isinstance(c["expect_exit"], bool)):
        problems.append("expect_exit must be a whole number")
    if "timeout" in c and timeout_of(c) is None:
        problems.append(f"timeout must be a number of seconds above zero, got {str(c['timeout'])[:40]!r}")
    if c.get("tier", "fast") not in ("fast", "slow"):
        problems.append(f"bad tier {c.get('tier')!r}")
    for who in ("author", "reviewer"):
        if who in c and not is_name(c[who]):
            problems.append(f"{who} must be a name, in one alphabet and without invisible characters")
    if norm_name(c.get("author")) and norm_name(c.get("author")) == norm_name(c.get("reviewer")):
        problems.append("reviewer is the author; review must come from someone else")
    if "control" in c and not command:
        problems += control_problems(c["control"], words_of(c["cmd"]), claims_name)
    return problems


def read_json(path) -> tuple:
    """(what a JSON file holds, the SHA-256 of exactly the bytes that were read). An object that gives the same key
    twice is refused: a reader sees one, the parser the other."""
    def no_duplicates(pairs):
        keys = [k for k, _ in pairs]
        if len(keys) != len(set(keys)):
            raise ValueError(f"the key {max(keys, key=keys.count)!r} appears twice in one object")
        return dict(pairs)
    if not os.path.isfile(path):
        raise ValueError("no such file" if not os.path.lexists(path) else "not a regular file")
    if os.path.getsize(path) > MAX_BYTES:
        raise ValueError(f"larger than {MAX_BYTES:,} bytes")
    raw = Path(path).read_bytes()
    try:
        return json.loads(raw.decode("utf-8-sig"), object_pairs_hook=no_duplicates), hashlib.sha256(raw).hexdigest()
    except RecursionError:
        raise ValueError("nested too deeply") from None


def validate(spec, claims_name: str = "claims.json") -> list[str]:
    """Every reason the claims file cannot be graded. An empty list means it can."""
    if not isinstance(spec, dict) or not isinstance(spec.get("claims"), list):
        return ["'claims' is missing or not a list"]
    errors = [f"unknown top-level keys {sorted(set(spec) - {'claims'})}"] if set(spec) - {"claims"} else []
    if not spec["claims"]:
        errors.append("no claims: an empty list proves nothing")
    seen, limit = set(), time.monotonic() + READ_SECONDS
    for i, c in enumerate(spec["claims"]):
        if time.monotonic() > limit:
            errors.append(f"index {i}: checking the claims before this one took over {READ_SECONDS}s (slow patterns?); stopped")
            break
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
    except (TypeError, ValueError, OverflowError):
        return None
    return seconds if 0 < seconds < 1e9 else None         # more than 30 years is a mistake, and overflows a clock


# ---------------------------------------------------------------------------------------------------------------
# 2. Grading one finished run. Pure functions: easy to read, easy to test.
# ---------------------------------------------------------------------------------------------------------------

class PatternError(Exception):
    """An author's regular expression that is not one, or that could not be applied in reasonable time."""


def matching(pattern: str, how: str, texts: list[str], flags: int = 0) -> set[int]:
    """Which of these texts the pattern matches ('search' or 'fullmatch'), as positions. The author chose both the
    pattern and the text, and some pairs take longer than anyone can wait, so this runs in a process of its own
    that can be stopped (P2)."""
    code = ("import json, re, sys\nq = json.load(sys.stdin)\ntry:\n    hit = getattr(re.compile(q[0], q[3]), q[1])\n"
            "except Exception as exc:\n    sys.exit(str(exc) or type(exc).__name__)\n"
            "print(json.dumps([i for i, text in enumerate(q[2]) if hit(text)]))")
    try:
        p = subprocess.run([sys.executable, "-I", "-c", code], input=json.dumps([pattern, how, texts, int(flags)]),
                           capture_output=True, text=True, timeout=PATTERN_SECONDS, creationflags=_NO_WINDOW)
    except subprocess.TimeoutExpired:
        raise PatternError(f"pattern {pattern[:200]!r} did not finish matching in {PATTERN_SECONDS}s") from None
    if p.returncode != 0:
        raise PatternError(f"pattern {pattern[:200]!r} is not a valid pattern: {(p.stderr.strip() or 'it crashed').splitlines()[-1][:200]}")
    return set(json.loads(p.stdout))


COUNTED = ("passed", "failed", "error", *TEST_ALLOWANCES)
# What runners call the same things. An outcome that is on neither list is counted as a skipped test: it was not
# plainly passed, and the claim has to allow for it.
SAME_AS = {"errors": "error", "subtests failed": "failed", "subtest failed": "failed", "subtests skipped": "skipped",
           "ignored": "skipped", "todo": "skipped", "pending": "skipped", "disabled": "skipped", "filtered out": "deselected"}
NOT_A_TEST = {"warning", "warnings", "total", "measured", "subtests passed", "subtest passed"}
_ITEM = r"\d{1,9} [a-z]+(?: [a-z]+)?"
SUMMARY = re.compile(rf"(?:([\w .()/\[\]-]{{1,60}}):\s+(?:\w+\.\s+)?)?(no tests ran|{_ITEM}(?:[,;]\s+{_ITEM})*)"
                     r"([,;]?\s+(?:finished )?in \d.{0,60})?\.?")
UNITTEST = re.compile(r"^Ran (\d{1,9}) tests? in [^\n]{0,80}\n\s?(?:OK|FAILED|NO TESTS RAN)(?: \(([^)\n]{0,300})\))?[ \t]*$", re.M)
ANSI = re.compile(r"\x1b\[[0-9;]*m")
HINT = re.compile(r"\d (?:subtests )?(?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|ignored)\b|no tests ran")


def counts_in(line: str, exact: bool):
    """Test counts stated by one line of output, or None. `exact`: only if the whole line is a summary ("1 failed,
    6 passed, 2 warnings in 0.5s"), not a sentence that happens to contain "2 failed"."""
    line = ANSI.sub("", line).strip(" \t=")
    whole = SUMMARY.fullmatch(line) if exact and len(line) <= 500 else None
    if exact and not whole:
        return None
    items = re.split(r"[,;]\s+", whole[2]) if exact else re.findall(r"\b\d{1,9} (?:subtests )?[a-z]+\b", line)
    counts, known = dict.fromkeys(COUNTED, 0), "no tests ran" in line
    for item in items:
        number, _, word = item.partition(" ")
        word = SAME_AS.get(word, word)
        if word in counts:
            known = True
            if word != "passed" or not re.match(r"test (suites|files)\b", line, re.I):    # jest counts files as well
                counts[word] += int(number)
        elif exact and number.isdigit() and word not in NOT_A_TEST:
            counts["skipped"] += int(number)
    return counts if known else None


def runner_summaries(stdout: str, stderr: str = "", runner: str = "") -> list[dict]:
    """The counts in every line that only a test runner writes: pytest's and cargo's end with a time, jest's begin
    with "Tests:" (on standard error), unittest's come after "Ran N tests in". If the command is the runner itself, not
    a script that starts several, only its last word counts: whatever came before was printed by a test."""
    found = []
    for line in (stdout + "\n" + stderr).splitlines():
        if HINT.search(line) and (" in " in line or re.match(r"\W*(Tests|Test Suites|test result):", ANSI.sub("", line))):
            counts = counts_in(line, exact=True)
            prefix = SUMMARY.fullmatch(ANSI.sub("", line).strip(" \t=")) if counts else None
            if counts and (prefix[3] or prefix[1] in ("Tests", "Test Suites", "test result")):
                found.append(counts)
    unit = []
    for ran, extra in UNITTEST.findall(stderr) + UNITTEST.findall(stdout):
        n = {k.strip(): int(v) for k, v in (e.split("=", 1) for e in extra.split(",") if re.fullmatch(r" ?[a-z ]{1,40}=\d{1,9}", e))}
        c = {"failed": n.get("failures", 0), "error": n.get("errors", 0), "skipped": n.get("skipped", 0),
             "xfailed": n.get("expected failures", 0), "xpassed": n.get("unexpected successes", 0), "deselected": 0}
        unit.append({"passed": int(ran) - sum(c.values()), **c})
    return found[-1:] if runner == "pytest" and found else unit[-1:] if runner == "unittest" and unit else found + unit


def test_counts(stdout: str, stderr: str = "", runner: str = ""):
    """What the test runners in this output counted, or None if none did (P6). A command may run several suites:
    every summary counts, so a clean run at the end cannot hide a failed one before it."""
    found = runner_summaries(stdout, stderr, runner)
    lines = [ln for ln in stdout.splitlines() if ln and HINT.search(ln)]
    # Any other runner: lines that are nothing but counts ("12 passed, 1 failed").
    found = found or [c for c in (counts_in(ln, exact=True) for ln in lines) if c]
    if found:
        return {k: sum(c[k] for c in found) for k in COUNTED}
    # No line is exactly a summary: read the counts inside sentences. The last one says how many passed, and the
    # worst one how many did not.
    found = [c for c in (counts_in(ln, exact=False) for ln in lines) if c]
    return {**{k: max(c[k] for c in found) for k in COUNTED}, "passed": found[-1]["passed"]} if found else None


def runner_of(claim: dict) -> str:
    return test_runner(words_of(claim["cmd"])) if claim.get("cmd") else ""


def new_failures(claim: dict, counts: dict, stdout: str) -> str:
    """P6: the failed tests the claim did not name as known, in words; "" if there are none. Names, not a number: one
    old failure repaired and one new one made would leave the number the same."""
    known = set(claim.get("expect_tests", {}).get("failed", []))
    if not counts["failed"] or not known:
        return f"{counts['failed']} failed" if counts["failed"] else ""
    named = set(re.findall(r"^FAILED (.+?)(?: - .*)?$", ANSI.sub("", stdout), re.M))
    if named - known:
        return "failed, and not among the known failures: " + ", ".join(sorted(named - known)[:3])
    return "" if len(named) == counts["failed"] else f"{counts['failed']} failed, but the output names {len(named)} of them"


def count_problems(claim: dict, stdout: str, stderr: str) -> list[str]:
    """P6: what the test counts say against this claim. A claim that uses other evidence than expect_tests is held to
    the summary of a test runner too, if its output has one."""
    runner = runner_of(claim)
    if "expect_tests" not in claim:
        found = runner_summaries(stdout, stderr, runner)
        counts = {k: sum(c[k] for c in found) for k in COUNTED}
        silent = runner in ("pytest", "unittest") and not re.search(r"^--?(co|collect-only|version|V|h|help|fixtures|markers)$",
                                                                    "\n".join(words_of(claim["cmd"])), re.M)
        if not found and silent:
            return [f"{runner} printed no summary, so nobody can see what was skipped; state test results with expect_tests"]
        bad = [f"{n} {k}" for k, n in counts.items() if n and k != "passed"] or ["no test passed"] * (not counts["passed"])
        return [f"a test runner in its output reports {', '.join(bad)}; state test results with expect_tests"] if found and bad else []
    want, counts = claim["expect_tests"], test_counts(stdout, stderr, runner)
    if counts is None:
        return ["no test summary found in the output"]
    problems = []
    if counts["passed"] < want["passed"]:
        problems.append(f"{counts['passed']} tests passed, the claim needs at least {want['passed']}")
    problems += [p for p in (new_failures(claim, counts, stdout), f"{counts['error']} error" * bool(counts["error"])) if p]
    problems += [f"{counts[k]} {k}, the claim allows {want.get(k, 0)}" for k in TEST_ALLOWANCES
                 if counts[k] > want.get(k, 0)]
    return problems


def evidence_problems(claim: dict, stdout: str, stderr: str) -> list[str]:
    """What is wrong with the output, as a list of plain sentences. Evidence is whole lines of stdout (P4)."""
    problems = []
    lines = [ln.strip() for ln in stdout.splitlines()]
    present = set(lines)
    if claim.get("expect_empty") is True and stdout.strip():
        problems.append("expected no output on standard output")
    for text in ([claim["expect"]] if "expect" in claim else []) + list(claim.get("expect_all", [])):
        if text.strip() not in present:
            if len(problems) == 5:
                problems.append("and more")
                break
            where = (" (it appears only inside a longer line; evidence must be a whole line)" if text.strip() in stdout
                     else " (it appears on standard error, which is not evidence)" if text.strip() in stderr else "")
            problems.append(f"missing evidence line {text!r}{where}")
    if "expect_regex" in claim and not matching(claim["expect_regex"], "fullmatch", lines):
        problems.append(f"no whole line of output matches {claim['expect_regex']!r}")
    problems += count_problems(claim, stdout, stderr)
    if "reject_regex" in claim and matching(claim["reject_regex"], "search", [stdout + "\n" + stderr], re.M):
        problems.append(f"rejected pattern {claim['reject_regex']!r} present")
    return problems


def grade(claim: dict, returncode: int, stdout: str, stderr: str = "") -> tuple[str, str]:
    """Verdict and reason for one finished run: the real exit code AND the evidence, or it is not a pass."""
    problems = []
    want_exit = claim.get("expect_exit", 0)
    if returncode != want_exit:
        problems.append(f"exit {returncode} != {want_exit}")
    # A test runner prints the traceback of a failed test on standard output; for expect_tests the counts judge that.
    crash = CRASH in stderr or CRASH in stdout and "expect_tests" not in claim
    if returncode != 0 and crash:
        problems.append("the program crashed with an uncaught Python traceback; a crash is not evidence")
    try:
        problems += evidence_problems(claim, stdout, stderr)
    except PatternError as exc:
        return "UNVERIFIED", str(exc)
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", "")


FRAME = re.compile(r'^\s*File "([^"\n]+)", line \d+(?:, in (\S+))?', re.M)
NOT_LOADED = {"ImportError", "ModuleNotFoundError", "SyntaxError", "IndentationError", "TabError"}
NOT_BUILT = re.compile(r"^(Syntax|Reference)Error\b|Cannot find module|^\S+\.\w+:\d+:(\d+:)? (fatal )?error: |^error\[E\d+\]|"
                       r"could not compile", re.M)


def merely_stopped(claim: dict, code: int, stdout: str, stderr: str, tests: bool = False) -> str:
    """P7: why the red run under the control shows only that the command loads the file, not that its result depends on
    it; "" if it shows more. "from work import total; print('all correct')" goes red when work.py cannot be imported. `tests`: a test runner's
    summary was in the output of the run that passed, so a test has to fail."""
    counts = test_counts(stdout, stderr, runner_of(claim))
    if tests or "expect_tests" in claim or counts and runner_summaries(stdout, stderr):
        if not counts or not new_failures(claim, counts, stdout):
            # Tests that merely stop loading when a file is broken prove that they import the work, not that they
            # test it. The control has to make at least one test run and fail.
            return "no test failed (the tests errored or did not run)"
        return ""
    if code == claim.get("expect_exit", 0) or STATIC & {program_name(w) for w in words_of(claim["cmd"])[:4]}:
        return ""                                     # it ran to its end; a traceback in its output is only text
    trace = stderr if CRASH in stderr else stdout
    if CRASH not in trace:
        return "the work could not be loaded or built" if NOT_BUILT.search(stderr) else ""
    trace = trace[trace.rindex(CRASH):]
    frames = [(("/" + norm_path(name)).endswith("/" + norm_path(claim["control"]["file"])), where) for name, where in FRAME.findall(trace)]
    error = next(iter(re.findall(r"^([A-Za-z_][\w.]*)(?::|$)", trace.split("\n", 1)[1], re.M)), "").split(".")[-1]
    if error in NOT_LOADED or any(ours and where in ("<module>", "") for ours, where in frames):
        return f"the work could not be loaded ({error or 'a crash'})"
    if error == "AssertionError" or claim["control"]["file"].endswith(".py") and not (frames and frames[-1][0]):
        return ""                                     # a check that says no, or one that could not use the wrong result
    return f"the program crashed on the broken file ({error or 'an error'}) before any result was compared"


# ---------------------------------------------------------------------------------------------------------------
# 3. Running one program, with no shell in between (P3), and breaking the control file for one run (P7).
# ---------------------------------------------------------------------------------------------------------------

def run_program(words: list[str], cwd: Path, env: dict, timeout: float, wrap: list[str] = ()):
    """Returns (status, exit code, stdout, stderr). status is 'ran', or the reason nothing could be graded."""
    words = list(words)
    first = program_at(words)
    if PYTHON.match(program_name(words[first])) and env.get("PYTHONPYCACHEPREFIX"):
        # Said on the command line as well, because python -E and -I do not listen to the environment.
        words[first + 1:first + 1] = ["-X", "pycache_prefix=" + env["PYTHONPYCACHEPREFIX"]]
    if words[first] in ("python", "python3"):
        words[first] = sys.executable          # P11: "python" means the Python that is running this checker
    elif "/" in words[first] or os.sep in words[first]:
        words[first] = str(Path(cwd, words[first]))
    if not (shutil.which(words[first], path=env.get("PATH")) or os.path.isfile(words[first])):
        return f"program not found: {words[first]}", None, "", ""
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


def originals_of(root: Path) -> Path:
    """Where the original of a file broken on purpose is kept: outside the tree, so that no check can find it there,
    and in a place that the next run of the checker on this tree finds again."""
    place = hashlib.sha256(os.path.realpath(root).encode("utf-8", "surrogateescape")).hexdigest()[:20]
    return Path(tempfile.gettempdir(), f"done_check_originals_{place}")


@contextlib.contextmanager
def altered(root: Path, names: list[str]):
    """Gives a function write(name, content) that changes these files of the tree (None takes the file away). At the
    end every original is put back, byte for byte. Each version gets a time of its own, later than the last one: make,
    cargo and Python decide by time whether to build again, and must, both for the broken file and for the original."""
    keep = originals_of(root)
    try:
        keep.mkdir(mode=0o700)
    except FileExistsError:
        raise ControlError(f"{keep} is in the way (another run on this folder?)") from None
    kept, last, broken = {}, {}, set()

    def write(name, content, same=False):
        """`same`: this version does what the original does, so nothing built from one is wrong for the other."""
        path = Path(root, name)
        for compiled in path.parent.glob(f"__pycache__/{path.stem}.*.pyc") if name in broken and name.endswith(".py") else ():
            with contextlib.suppress(OSError):           # made from the broken file by a program that cleared its environment
                if compiled.stat().st_mtime_ns >= last[name]:
                    compiled.unlink()
        later = last[name] + 1 if name not in broken or name.endswith(".py") else (last[name] // 10**9 + 1) * 10**9    # for tools that compare seconds
        time.sleep(min(max(0, later - time.time_ns()) / 10**9, 2))
        last[name] = max(time.time_ns(), later)
        (broken.discard if same else broken.add)(name)
        with contextlib.suppress(FileNotFoundError):
            path.unlink()                                # never through a link, nor into another name of the same file
        if content is None:
            return
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, Path):
            shutil.copy2(content, path, follow_symlinks=False)
        else:
            path.write_bytes(content)
            shutil.copymode(kept[name], path)
        with contextlib.suppress(NotImplementedError):
            os.utime(path, ns=(last[name], last[name]), follow_symlinks=False)
    try:
        for i, name in enumerate(names):
            shutil.copy2(Path(root, name), keep / str(i), follow_symlinks=False)
            with open(keep / "README.txt", "a", encoding="utf-8", errors="backslashreplace") as f:
                f.write(f"{i} is the original of {Path(root, name)}\n")
            kept[name], last[name] = keep / str(i), os.lstat(Path(root, name)).st_mtime_ns
        yield write
    finally:
        for name, original in kept.items():
            if name in last:
                write(name, original, same=True)
        shutil.rmtree(keep, ignore_errors=True)


class _LoadShape(ast.NodeTransformer):
    """Reduces a Python file to what happens when it is loaded: function bodies, values and operators are left out."""
    def visit_FunctionDef(self, node):
        node.body = []
        return self.generic_visit(node)
    visit_AsyncFunctionDef = visit_FunctionDef

    def visit_Lambda(self, node):
        return ast.Constant(None)
    visit_Constant = visit_JoinedStr = visit_Lambda

    def visit_List(self, node):                         # a table of values is a value, whatever its length
        shape = self.generic_visit(node)
        parts = [*shape.keys, *shape.values] if isinstance(shape, ast.Dict) else shape.elts
        return ast.Constant(None) if all(isinstance(p, ast.Constant) for p in parts) else shape
    visit_Tuple = visit_Set = visit_Dict = visit_List

    def visit_Expr(self, node):                         # a call made while loading (print("ok")) is kept word for word
        return ast.Pass() if isinstance(node.value, ast.Constant) else node

    def visit_UnaryOp(self, node):
        return self.visit(node.operand)

    def visit_BinOp(self, node):
        node.op = ast.Add()
        return self.generic_visit(node)

    def visit_BoolOp(self, node):
        node.op = ast.And()
        return self.generic_visit(node)

    def visit_Compare(self, node):
        node.ops = [ast.Eq()] * len(node.ops)
        return self.generic_visit(node)


def assertions(tree) -> list[str]:
    """Every assertion in a Python file, and every test function that makes one, as text that can be compared. (A name is
    not enough: test_statistic() may well be the work.)"""
    def asserts(n):
        return isinstance(n, ast.Assert) or isinstance(n, ast.Call) and re.match(
            r"_*assert|(fail(If|Unless)?|raises|warns|AssertionError)$", getattr(n.func, "attr", getattr(n.func, "id", "")))
    return sorted(ast.dump(n) for n in ast.walk(tree) if asserts(n) or isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                  and n.name.startswith("test") and any(map(asserts, ast.walk(n))))


# Programs that read source code and do not run it.
STATIC = {"pyflakes", "flake8", "ruff", "mypy", "pylint", "pyright", "black", "isort", "pycodestyle", "pydocstyle", "vulture", "bandit",
          "compileall", "py_compile", "tsc", "eslint", "shellcheck", "yamllint", "codespell", "clang-tidy", "cppcheck"}
STOPS = re.compile(r"\b(raise|throw|assert\w*|_?exit|quit|abort|panic|die|kill|os\._exit|SystemExit|stop(?=\())\b")


def edit_problem(control: dict, old: str, new: str) -> str:
    """P7: why a run that ends early under this edit would not show that the claim depends on what the work computes; ""
    if it may. "from work import total; print('all correct')" goes red when total() cannot be imported."""
    if control["file"].endswith(".py"):
        before, after = python_tree(old), python_tree(new)
        if before and not after:
            return "the edit leaves a file that is not Python"
        if before:
            if ast.dump(_LoadShape().visit(python_tree(old))) != ast.dump(_LoadShape().visit(python_tree(new))):
                return "the edit changes what happens when the file is loaded, so any command that imports it would go red"
    elif control["file"].lower().endswith(".json"):
        with contextlib.suppress(ValueError, RecursionError):
            json.loads(old)
            try:
                json.loads(new)
            except (ValueError, RecursionError):
                return "the edit leaves a file that is not JSON, so any command that opens it would go red"
    return ""


def adds_a_stop(control: dict) -> bool:
    """Does the author's edit stop the program (raise, exit) instead of changing a result?"""
    return len(STOPS.findall(control.get("replace", ""))) > len(STOPS.findall(control.get("find", "")))


class _OtherValues(ast.NodeTransformer):
    def visit_Constant(self, node):
        other = {str: lambda v: v + "_", bool: lambda v: not v, int: lambda v: v + 1, float: lambda v: v + 1}.get(type(node.value))
        return ast.Constant(other(node.value)) if other else node


def other_words(value):
    """The same JSON value with other text and other yes/no values in it, under the same keys."""
    if isinstance(value, dict):
        return {k: other_words(v) for k, v in value.items()}
    if isinstance(value, list):
        return [other_words(v) for v in value]
    return value + "_" if isinstance(value, str) else not value if isinstance(value, bool) else value


def own_breaks(name: str, text: str) -> list:
    """Breaks of the checker's own, as in planned_control: for a control that names a file and no edit, and
    where the author's edit shows too little. As far as possible the file can still be read, and says something else:
    Python functions do nothing, or the values set outside them are other values; data has other numbers, or other
    words. At last the file is emptied."""
    found, numbers = [], r"(?<![\w.])\d+(\.\d+)?(?=([eE][+-]?\d+)?(?![\w.]))"
    if name.endswith(".py") and python_tree(text):
        tree = python_tree(text)
        functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for n in functions:
            n.body = [ast.Return(ast.Constant(None))]
        found.append((ast.unparse(ast.fix_missing_locations(tree)) + "\n", "its functions do nothing and return None"))
        tree = python_tree(text)
        for owner in [tree] + [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            for n in owner.body:
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value:
                    n.value = _OtherValues().visit(n.value)
        found.append((ast.unparse(ast.fix_missing_locations(tree)) + "\n", "the values set in it replaced by others"))
        found = [f for f in found if ast.dump(python_tree(f[0])) != ast.dump(python_tree(text))]
    elif DATA_FILE.match(name) or COMMENT.get(name.rsplit(".", 1)[-1].lower()):
        found.append((re.sub(numbers, lambda m: re.sub(r"\d", lambda d: str(int(d[0]) % 9 + 1), m[0]), text),
                      "every number in it replaced by another"))
        words = text.swapcase() if DATA_FILE.match(name) else text
        with contextlib.suppress(ValueError, RecursionError):
            if name.lower().endswith(".json"):
                words = json.dumps(other_words(json.loads(text)), indent=1, ensure_ascii=False)
        found.append((words, "every word in it replaced by another"))
        found = [f for f in found if f[0] != text]
    code = not DATA_FILE.match(name) and not DOCUMENT.match(name)
    last = ("", f"{name} emptied", "whatever needs something from an empty file goes red" * code)
    return [(new, f"{name} emptied ({how})", "") for new, how in found] + [last]


def with_comment(name: str, text: str):
    """The same file with a line added that changes nothing, or None for data, where every byte may matter. A check
    that goes red at this looks at the file, not at what the file does (P7)."""
    ending = name.rsplit(".", 1)[-1].lower() if "." in posixpath.basename(name) else "md"
    if ending not in COMMENT:
        return None
    text += "" if text.endswith("\n") or not text else "\n"
    gap = "\n\n" if ending == "py" else "\n"            # as style checkers want it
    return text + (f"{gap}{COMMENT[ending]} A comment added by done_check; it changes nothing.\n" if COMMENT[ending] else "\n")


def planned_control(root: Path, claim: dict) -> tuple[list, bytes]:
    """The breaks to try for this claim's control, each as (the broken file, what was broken, why a run that ends early
    under it shows too little, or ""), and the file with a harmless line added, or None."""
    control = claim["control"]
    path = Path(root, control["file"])
    inside = os.path.realpath(path).startswith(os.path.realpath(root) + os.sep)
    if not path.is_file() or path.is_symlink() or not inside:
        raise ControlError(f"{control['file']} is not a regular file inside the claims folder")
    if path.stat().st_size > 20 * MAX_BYTES:
        raise ControlError(f"{control['file']} is too large to edit")
    try:
        text = path.read_bytes().decode("utf-8")
    except ValueError as exc:
        if "find" in control:
            raise ControlError(f"{control['file']} is not text: {exc}") from None
        return [(b"", f"{control['file']} emptied", "")], None
    breaks = own_breaks(control["file"], text)
    if "find" in control:
        if text.count(control["find"]) != 1:
            raise ControlError(f"'find' text occurs {text.count(control['find'])} times in {control['file']}; "
                               "it must occur exactly once")
        broken = text.replace(control["find"], control["replace"])
        before, after = (python_tree(t) if control["file"].endswith(".py") else None for t in (text, broken))
        if before and after and assertions(before) != assertions(after):
            raise ControlError(f"{describe(control)} edits an assertion or a test, which is the check, not the work")
        # Where the author's edit shows too little, the checker goes on to breaks of its own. (A linter reads the file and
        # never loads it, so there every edit will do.)
        plain = STATIC & {program_name(w) for w in words_of(claim["cmd"])[:4]}
        mine = (broken, describe(control), "" if plain else edit_problem(control, text, broken))
        breaks = [mine] if plain else [mine, *breaks]
    harmless = with_comment(control["file"], text)
    return [(new.encode("utf-8"), what, why) for new, what, why in breaks], harmless and harmless.encode("utf-8")


def describe(control: dict) -> str:
    if "find" in control:
        return f"{control['find']!r} replaced by {control['replace']!r} in {control['file']}"
    return f"{control['file']} emptied"


# ---------------------------------------------------------------------------------------------------------------
# 4. What the runner knows and the author does not control: secrets, the commit, the baseline, the approvals.
# ---------------------------------------------------------------------------------------------------------------

def command_environment(pass_env=()) -> tuple[dict, dict]:
    """The environment commands get, and the secret values to scrub from all printed and stored output (P12). It is the
    same for every run of a claim: a command must not be able to tell the control run from the others by it (P7)."""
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
        p = subprocess.run(["git", "--no-optional-locks", "-c", "core.fsmonitor=false", "-C", str(folder), *args],
                           capture_output=True, timeout=120, env={**os.environ, "GIT_INDEX_FILE": index} if index else None)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def git_names(folder, *args) -> set:
    """The file names a git command lists with -z, or none."""
    return set((git(folder, *args) or b"").decode("utf-8", "replace").split("\0")) - {""}


def git_top(folder):
    top = git(folder, "rev-parse", "--show-toplevel")
    return top.decode("utf-8", "replace").strip() if top else None


def tree_state(root: Path):
    """(a sentence for the report, the checkout's top folder or None, paths in it that are untracked or ignored)."""
    top, head = git_top(root), git(root, "rev-parse", "--short=12", "HEAD")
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
    return f"git commit {commit}, {note}", top, loose


SKIP_FOLDERS = {".git", "__pycache__", ".pytest_cache"}
INSTALLED_FOLDERS = {".venv", "venv", "site-packages", "node_modules", ".tox", ".nox", "target"}


def strays_in(top) -> set:
    """Files of this checkout that are not in any commit and could decide a check: untracked source and configuration, and
    ignored files that are named like a test. Not data, which tests often write themselves. (Outside folders of installed packages.)"""
    if not top:
        return set()
    source = re.compile(r".*\.(py|pyi|sh|js|mjs|cjs|ts|jsx|tsx|c|cc|cpp|h|hpp|rs|go|java|kt|r|jl|rb|pl|lua|f90)$", re.I)
    ignored = {f for f in git_names(top, "ls-files", "-z", "-o", "-i", "--exclude-standard") if is_config(f)
               or TEST_FILE.match(posixpath.basename(f).lower())}
    found = {f for f in git_names(top, "ls-files", "-z", "-o", "--exclude-standard") if source.match(f) or is_config(f)}
    return {f for f in found | ignored if not (SKIP_FOLDERS | INSTALLED_FOLDERS) & set(f.split("/")) and not f.endswith("claims_report.json")}


def not_committed(claim: dict, root: Path, top, loose: set, strays: set = frozenset()):
    """P10: a file that the claim names (in its command or control), as a path, as a module or by its folder, and that
    is untracked or git-ignored, or None."""
    if not top:
        return None
    words = words_of(claim["cmd"])
    names = [claim["control"]["file"]] if "control" in claim else []
    for word in words[1:]:
        names += re.findall(r"[\w.\-/\\]+", word)
    base = os.path.realpath(top)

    def inside(name):
        return os.path.relpath(os.path.realpath(os.path.join(root, name)), base).replace(os.sep, "/")
    for name in names:
        rel = inside(name)
        if not name.strip("./\\") or not os.path.exists(os.path.join(root, name)):
            continue
        if rel in loose or rel + "/" in loose or any(rel.startswith(d) for d in loose if d.endswith("/")):
            return name
    for name in command_files(words):                    # also "tools.check", which is tools/check.py or tools/check/__main__.py
        for file in (name + ".py", posixpath.join(name, "__main__.py"), posixpath.join(name, "__init__.py")):
            if inside(file) in loose and os.path.isfile(os.path.join(root, file)):
                return file
    named = [inside(n) for n in command_files(words)]
    for stray in sorted(strays):
        if is_named(stray, named):
            return stray
    # Tests found by the runner itself: the command names none of the files here.
    whole = test_runner(words) and not any(os.path.exists(os.path.join(root, n)) for n in command_files(words) if n != ".")
    return next((s for s in sorted(strays) if is_check_file(s) and (inside(".") == "." or s.startswith(inside(".") + "/"))), None) \
        if whole else None


def committed_copy(root: Path, commit: str, folders: list):
    """--committed: where `root` is inside a new clean copy of this commit, or None. The copy is in a temporary folder,
    which is added to `folders`, the list of what has to be deleted in the end. Checked out
    through an index of its own: `git archive` would let the change leave files out (export-ignore). Compiled Python
    files are left out: nobody can see whether they match the source (P10)."""
    top = git_top(root)
    tmp = tempfile.mkdtemp(prefix="done_check_committed_")
    folders.append(tmp)
    index, tree = os.path.join(tmp, "index"), os.path.join(tmp, "tree")
    if not top or not commit or git(top, "read-tree", commit, index=index) is None \
            or git(top, "checkout-index", "--all", f"--prefix={tree}/", index=index) is None:
        return None
    for folder, _, files in os.walk(tree):
        for name in files:
            if name.endswith((".pyc", ".pyo")):
                os.unlink(os.path.join(folder, name))
    return Path(tree, os.path.relpath(os.path.realpath(root), os.path.realpath(top)))


def files_of(root, leave_out=None) -> list[str]:
    """Every file under root, as relative paths with '/'. A link to a folder is listed like a file, not followed. A
    virtual environment that git ignores is not part of the change, so it is left out."""
    found, ignored = [], None
    for folder, dirs, files in os.walk(root):
        linked = [d for d in dirs if os.path.islink(os.path.join(folder, d))]
        dirs[:] = [d for d in dirs if d not in SKIP_FOLDERS and d not in linked
                   and not (leave_out and os.path.samefile(os.path.join(folder, d), leave_out))]
        for d in [d for d in dirs if d in INSTALLED_FOLDERS or os.path.isfile(os.path.join(folder, d, "pyvenv.cfg"))]:
            if ignored is None:
                top = git_top(root)
                ignored = {os.path.realpath(os.path.join(top, p)) for p in tree_state(Path(root))[2]} if top else set()
            if os.path.realpath(os.path.join(folder, d)) in ignored:
                dirs.remove(d)
        found += [os.path.relpath(os.path.join(folder, f), root).replace(os.sep, "/") for f in files + linked]
    return found


def text_of(path) -> str:
    """The text of a regular file, at most MAX_BYTES of it, or "" if it cannot be read. (Opening whatever else can carry a
    name, a pipe or a link to an endless device, could take for ever.)"""
    with contextlib.suppress(OSError):
        if os.path.isfile(path):
            with open(path, "rb") as f:
                return f.read(MAX_BYTES).decode("utf-8", "replace")
    return ""


def content_mark(path: str, limit: float = MAX_BYTES):
    """What tells one content of a file from another, or None if it is not a regular file, or a larger one."""
    with contextlib.suppress(OSError):
        if os.path.islink(path):
            return os.readlink(path)
        if os.path.isfile(path) and os.path.getsize(path) <= limit:
            return hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return None


# What compilers and tools write as they run: not looked at when asking whether a command changed the tree.
BUILT = re.compile(r"(^|/)(target|build|dist|\.mypy_cache|\.ruff_cache|\.hypothesis)/|\.(o|a|so|d|pyc|rlib|log|gcda|gcno|class)$"
                   r"|(^|/)\.coverage[^/]*$")


class Watched:
    """The files of a tree as they were before the first command ran. Every claim is graded on these files, and a command
    can overwrite them: then what comes after it would be graded on files nobody has seen (P9, P12)."""

    def __init__(self, folder: Path, top=None, loose=frozenset(), leave_out=None, controls=frozenset()):
        """In a checkout (`top`) everything but the untracked and ignored files (`loose`) is watched; elsewhere everything
        but what build tools write. `controls`: the files that this program itself will write to."""
        self.folder, self.leave_out = folder, leave_out
        self.known = set(self.files())
        exact, under = {p for p in loose if not p.endswith("/")}, tuple(p for p in loose if p.endswith("/"))
        self.before = {f: (self.stat(f), content_mark(os.path.join(folder, f), float("inf") if f in controls else MAX_BYTES))
                       for f in self.known if f not in exact and not f.startswith(under) and (top or not BUILT.search(f))}

    def files(self):
        return [f for f in files_of(self.folder, self.leave_out) if posixpath.basename(f) != "claims_report.json"]

    def stat(self, name):
        with contextlib.suppress(OSError):
            s = os.lstat(os.path.join(self.folder, name))
            return s.st_mtime_ns, s.st_ctime_ns, s.st_size, s.st_ino

    def changed(self) -> list[str]:
        """Files that are gone or hold something else now, and new files that a later test run would load by itself."""
        found = []
        for name, (stat, mark) in self.before.items():
            now = self.stat(name)
            if now != stat:
                if mark is None or content_mark(os.path.join(self.folder, name), float("inf")) != mark:
                    found.append(name)
                else:
                    self.before[name] = (now, mark)
        new = [f for f in self.files() if f not in self.known]
        installed = installed_modules() if new else set()
        return sorted(found) + sorted(f for f in new if is_config(f) or stands_in(f, self.known, self.folder, set(), installed))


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
        # Who wrote it and who must review it hold until somebody else agrees to a change.
        fields += [k for k in ("author", "reviewer") if old.get(k) and norm_name(old[k]) != norm_name(new.get(k))]
        if fields:
            changed[old["id"]] = "changed since the baseline (" + ", ".join(fields) + ")"
    return changed, removed


def common_top(old_root: Path, new_root: Path, claims: list, top=None) -> tuple[Path, Path, str, str]:
    """P9: how far up two trees can be compared when the claims file is in a subfolder: (top of the previous tree, top of
    the new one, the subfolder, what lies above that and cannot be compared). In a checkout that is the whole checkout;
    elsewhere as far up as a command reaches ("../tools/check.py") or a test configuration file is found."""
    old, new = Path(os.path.realpath(old_root)), Path(os.path.realpath(new_root))
    shared = 0
    while old.name and old.name == new.name and old.parent != new.parent:
        old, new, shared = old.parent, new.parent, shared + 1
    here = Path(os.path.realpath(new_root))
    ups = [n.count("../") + n.endswith("..") for c in claims for n in command_files(words_of(c["cmd"])) if n.startswith("..")]
    reach = max(ups, default=0)
    above = len(here.relative_to(os.path.realpath(top)).parts) if top else shared
    for level in range(1, above + 1):
        folder = here.parents[level - 1]
        if top or any(is_config(f) for f in os.listdir(folder)):
            reach = max(reach, level)
    level = min(reach, shared)
    missing = [n for c in claims for n in command_files(words_of(c["cmd"])) if n.count("../") + n.endswith("..") > level]
    missing += [f.name for k in range(level, above) for f in sorted(here.parents[k].iterdir()) if is_config(f.name)]
    old = Path(os.path.realpath(old_root))
    sub = "/".join(here.parts[len(here.parts) - level:]) if level else ""
    return (old.parents[level - 1] if level else old), (here.parents[level - 1] if level else here), sub, ", ".join(missing[:3])


def same_file(was: str, now: str) -> bool:
    if os.path.isfile(was):
        return os.path.isfile(now) and filecmp.cmp(was, now, shallow=False)
    return os.path.islink(was) and os.path.islink(now) and os.readlink(was) == os.readlink(now)


def submodules(root) -> dict:
    """{folder: the commit it is pinned to} for the git submodules of a checkout."""
    return {line.split("\t", 1)[1]: line.split()[1] for line in git_names(root, "ls-files", "-s", "-z") if line.startswith("160000 ")}


def edited_since(old_root, root, checkout=None) -> set:
    """P9: files of the previous tree that are missing or different in the tree being checked, and files that are
    new in it (marked " (new)"). A submodule moved to another commit counts as one edited file, by its folder's name:
    a second checkout of the previous version often leaves the folder empty. (`checkout`: the git checkout that `root` is
    a copy of, if it is one.)"""
    checkout = checkout or root
    old = files_of(old_root)
    edited = {rel for rel in old if not same_file(os.path.join(old_root, rel), os.path.join(root, rel))}
    edited |= {rel + " (new)" for rel in set(files_of(root, leave_out=old_root)) - set(old)}
    was, now = submodules(old_root), submodules(checkout)
    for folder in was:
        moved = now.get(folder) != was[folder] or git(checkout, "status", "--porcelain", "--", folder) != b""
        if moved:
            edited.add(folder)
        elif not os.listdir(os.path.join(old_root, folder)):
            edited = {f for f in edited if not f.startswith(folder + "/")}
    return edited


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


FILE_NAME = re.compile(r"[\w./-]+\.(?:py|sh|r|R|jl|js|json|csv|tsv|txt|ya?ml|toml|ini|cfg|npy|npz)\b")


def words_in(path: str, program: bool) -> set:
    """The words of a file that can name another file. In Python: what it imports, short pieces of quoted text, and
    imports and file names inside longer ones (not every variable and comment). In other languages, or if the Python
    cannot be parsed: every word. A document names nothing, and a data file only the files listed in it."""
    if not program and DOCUMENT.match(path):
        return set()
    text = text_of(path)
    if not program and DATA_FILE.match(path):
        return {"/" + norm_path(n) for n in FILE_NAME.findall(text[:200_000])}
    names = [text]
    tree = python_tree(text) if path.endswith(".py") else None
    if tree:
        nodes = list(ast.walk(tree))
        quoted = [n.value for n in nodes if isinstance(n, ast.Constant) and isinstance(n.value, str)]
        names = [getattr(n, "module", None) or "" for n in nodes if isinstance(n, ast.ImportFrom)]
        names += [a.name for n in nodes if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names]
        names += [q for q in quoted if len(q) <= 200 and "\n" not in q]
        for q in quoted:
            if len(q) > 200 or "\n" in q:
                names += re.findall(r"^[ \t]*(?:from|import)[ \t]+([\w., ]+)", q, re.M) + FILE_NAME.findall(q)
    return names_in(" ".join(names))


def passed_on_by(path: str, seen: set) -> set:
    """The modules from which a package's __init__.py takes the names that a check uses."""
    tree = python_tree(text_of(path))
    found = set()
    for n in ast.walk(tree or ast.Module([], [])):
        if isinstance(n, ast.ImportFrom):
            used = [a.name for a in n.names if a.name == "*" or (a.asname or a.name) in seen]
            found |= {(n.module or name).split(".")[-1] for name in used}
    return found


def pytest_settings(old_root, old_files: list[str]) -> tuple[set, list[str]]:
    """(names in pytest's own settings that can load something, the patterns that make a file a test file)."""
    text = ""
    for f in old_files:
        if posixpath.basename(f).lower() in ("pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg",
                                             "pyproject.toml"):
            sections = re.split(r"^\s*\[(?=[\w.:]+\])", text_of(os.path.join(old_root, f)), flags=re.M)
            text += "\n".join(s.split("]", 1)[1] for s in sections if "]" in s and "pytest" in s.split("]", 1)[0]) + "\n"
    settings = dict(re.findall(r"^[ \t]*(\w+)[ \t]*=[ \t]*(.*(?:\n(?!\s*\w+\s*=).*)*)", text, re.M))
    loads = " ".join(v for k, v in settings.items() if k in ("addopts", "testpaths", "python_files", "required_plugins", "usefixtures"))
    return names_in(loads), re.findall(r"[\w*?.\[\]/-]+", settings.get("python_files", ""))


def read_by_check(claim: dict, old_root, old_files: list[str], sub: str = "") -> tuple[set, set]:
    """P9: which files of the previous tree this claim's check is made of, and every name those files mention. It
    starts from what the command names (all tests, if it names none) and follows names: a helper that holds the
    assertion or a file of expected values is mentioned by a test, or by something a test mentions. It stops at the
    work, the file the claim's control names, so what only the work uses is not part of the check. `sub` is the
    folder of the claims file inside the tree."""
    words = words_of(claim["cmd"])
    named, seen = [norm_path(posixpath.join(sub, n)) for n in command_files(words)], names_in(" ".join(words))
    work = norm_path(posixpath.join(sub, claim["control"]["file"])) if "control" in claim else ""
    packages = {(folder / "__init__.py").as_posix() for folder in Path(work).parents}     # they import the work
    config = {f for f in old_files if is_config(f)}
    patterns = []
    if PYTHON.match(program_name(words[program_at(words)])) or program_name(words[program_at(words)]) in ("pytest", "py.test"):
        set_names, patterns = pytest_settings(old_root, old_files)
        seen |= set_names
        config = {f for f in config if f.endswith("conftest.py")}      # a makefile says what runs only if make runs it
    tests = {f for f in old_files if is_check_file(f) or any(fnmatch.fnmatch(posixpath.basename(f), p) for p in patterns)}
    start = {f for f in old_files if is_named(f, named) or mentioned(f, seen)} - (tests & {f for f in old_files if is_config(f)})
    if not (start & tests if "expect_tests" in claim else start):
        start |= {f for f in tests if not is_config(f)}
    if patterns:
        start |= {f for f in tests if not is_check_file(f)}
    part, todo = set(), (start | config) - {work}
    while todo:
        part |= todo
        for f in todo - packages:
            seen |= words_in(os.path.join(old_root, f), program=bool(is_named(f, named)))
        for f in packages & part:
            seen |= passed_on_by(os.path.join(old_root, f), seen)
        listed = tuple(n[1:] for n in seen if n.startswith("/"))
        todo = {f for f in old_files if f not in part and f != work
                and (mentioned(f, seen) or any(("/" + f).endswith("/" + n) for n in listed))}
    return part, seen


def installed_modules() -> set:
    """Names of the modules that this Python finds outside any project: the standard library and installed packages."""
    names = set(sys.builtin_module_names) | set(getattr(sys, "stdlib_module_names", ()))
    for folder in sys.path:
        with contextlib.suppress(OSError):
            names |= {entry.split(".")[0] for entry in os.listdir(folder or ".") if entry.endswith((".py", ".so", ".pyd")) or "." not in entry}
    return names


def stands_in(name: str, old_files: set, root, script_folders: set, installed: set) -> bool:
    """P9: would Python load this new file instead of something it loaded before: an installed module ("iniconfig.py",
    which pytest imports), or a module of the project ("tests/test_a/__init__.py" goes before "tests/test_a.py")?"""
    folder, base = posixpath.split(name)
    if not base.endswith((".py", ".so", ".pyd")):
        return False
    if base == "__init__.py":
        folder, base = posixpath.split(folder)
    module = base.split(".")[0]
    if posixpath.join(folder, module + ".py") in old_files and not name.endswith("/" + module + ".py"):
        return True
    # Python searches the current folder, those of scripts and of tests, and often "src".
    top_level = folder in script_folders | {"", "src"} or any(posixpath.dirname(f) == folder and is_check_file(f) for f in old_files)
    return top_level and module in installed


def inner_tests(path: str) -> set:
    """Tests that live inside a source file: documented examples (">>> f(2)" and what it prints), and Rust's."""
    text = text_of(path)
    if path.endswith(".rs"):
        examples = re.findall(r"((?:^[ \t]*//[/!].*\n)+)", text, re.M)
        return {e for e in examples if "```" in e} | set(re.findall(r"#\[(?:cfg\(test\)|test)\][\s\S]*", text)[:1])
    return {re.sub(r"[ \t]+", " ", e.strip()) for e in re.findall(r"^[ \t]*>>> .*\n(?:[ \t]*(?!>>>)\S.*\n?)*", text, re.M)}


def weakened_checks(claim: dict, edited: set, old_root, old_files: list[str], root=None, sub: str = "", installed=frozenset()) -> list[str]:
    """P9: the edits since the previous tree that may have loosened this claim's check, and so need approval: to
    tests and test configuration anywhere, and to anything else the check is made of. An added file counts if it is
    test configuration, or would be loaded instead of something the check loads. (Other new tests: see added_tests.)"""
    part, seen = read_by_check(claim, old_root, old_files, sub)
    words = words_of(claim["cmd"])
    named, found, was = [norm_path(posixpath.join(sub, n)) for n in command_files(words)], [], set(old_files)
    scripts = {posixpath.dirname(n) for n in named if n.endswith(".py")} | {sub}
    in_source = "cargo" in map(program_name, words) or "doctest" in " ".join(words) or "doctest" in " ".join(
        pytest_settings(old_root, old_files)[0] if test_runner(words) == "pytest" else ())
    for f in edited:
        if f.endswith(" (new)"):
            f = f[:-6]
            hit = is_config(f) or mentioned(f, seen, folders=False)
            if hit and root and posixpath.basename(f).lower() == "entry_points.txt":
                hit = "pytest11" in text_of(os.path.join(root, f))
            hit = hit or bool(root) and stands_in(f, was, root, scripts, installed)
            f += " (new)"
        else:
            hit = is_check_file(f) or bool(is_named(f, named)) or f in part
            if not hit and in_source and root and inner_tests(os.path.join(old_root, f)) - inner_tests(os.path.join(root, f)):
                hit, f = True, f + " (the tests inside it)"
        if hit:
            found.append(f)
    return sorted(found)


def added_tests(claim: dict, edited: set, root=None, sub: str = "") -> list[str]:
    """P9: new files that a claim's old command may pick up beside the old tests. They run in the same process and can
    loosen or stop the old ones, so the claim also has to pass without them."""
    words, found = words_of(claim["cmd"]), []
    named = [norm_path(posixpath.join(sub, n)) for n in command_files(words)]
    for f in (f[:-6] for f in edited if f.endswith(" (new)")):
        test = is_check_file(f) and not is_config(f)
        if not test and root and test_runner(words) and f.endswith(".py") and is_named(f, named):      # under another name
            test = bool(re.search(r"^\s*(def|class) [Tt]est", text_of(os.path.join(root, f)), re.M))
        found += [f] * test
    return sorted(found)


REVIEW_ALL = "review is required for every claim"


def review_problem(claim: dict, why: str, approvers: set, authors: set = frozenset()) -> str:
    """P8: empty if no review is needed or the runner has confirmed one; otherwise the sentence to print. `authors` are
    the names that count as the author besides the one in the claim: the previous claim's, and those the runner gives."""
    authors = (set(authors) | {norm_name(claim.get("author"))}) - {""}
    others = approvers - authors
    reviewer = norm_name(claim.get("reviewer"))
    if reviewer and reviewer not in others:
        return (f"names reviewer {claim['reviewer']!r}, but whoever runs this check has not confirmed that review "
                "(--approved-by)")
    if why and not others:
        return f"{why}; needs approval by someone other than its author (--approved-by)"
    if why == REVIEW_ALL and not authors:
        return f"{why}, by someone other than its author, and nobody says who that is (add \"author\", or run with --author)"
    return ""


# ---------------------------------------------------------------------------------------------------------------
# 5. One claim, start to finish.
# ---------------------------------------------------------------------------------------------------------------

def tail(text: str, secret: dict) -> str:
    return scrub("\n".join([ln for ln in text.splitlines() if ln.strip()][-4:])[-800:], secret)


def allowed_for(claim: dict, out: str, err: str) -> str:
    """What a PASS on test counts had to look past, for the reader of its line; "" if nothing."""
    counts = test_counts(out, err, runner_of(claim)) if "expect_tests" in claim else None
    used = [f"{n} {k}" for k, n in (counts or {}).items() if n and k != "passed"]
    used += [f"left out: {' '.join(left_out(words_of(claim['cmd'])))}"] * bool(left_out(words_of(claim["cmd"])))
    return f"; allowed: {', '.join(used)}" if used else ""


def check_claim(claim: dict, root: Path, env: dict, secret: dict, wrap=(), why_review: str = "", approvers=frozenset(),
                top=None, loose=frozenset(), strays=frozenset(), authors=frozenset(), added=()) -> dict:
    t0 = time.monotonic()
    words, timeout = words_of(claim["cmd"]), timeout_of(claim)
    result, cache = dict(claim), env.get("PYTHONPYCACHEPREFIX")

    def done(verdict, detail):
        result.update(verdict=verdict, detail=scrub(detail, secret), seconds=round(time.monotonic() - t0, 1))
        return result

    def run():
        if cache:      # every run starts with nothing compiled, so none is faster, or older, than another
            shutil.rmtree(cache, ignore_errors=True)
            os.makedirs(cache, exist_ok=True)
        status, code, out, err = run_program(words, root, env, timeout, wrap)
        return status, code, out, err, *(grade(claim, code, out, err) if status == "ran" else ("UNVERIFIED", status))

    status, code, out, err, verdict, detail = run()
    if status != "ran":
        return done("UNVERIFIED", status)
    result.update(exit=code, stdout_tail=tail(out, secret), stderr_tail=tail(err, secret))
    if verdict != "PASS":
        return done(verdict, detail)
    allowed, tests = allowed_for(claim, out, err), bool(runner_summaries(out, err))

    # P7. It reproduces. Now it must be seen red: break the work, run again, and the claim has to fail.
    if "control" not in claim:
        return done("UNVERIFIED", 'reproduces, but has no control: nothing shows this check can fail (add "control")')
    control = claim["control"]
    try:
        breaks, harmless = planned_control(root, claim)
        original = Path(root, control["file"]).read_bytes()
        with altered(root, [control["file"], *added]) as write:
            green, ended = "", ""        # what it still passed with; what only made it end early
            for i, (broken, what, early) in enumerate(breaks):
                write(control["file"], broken)
                status, code, out, err, red, why = run()
                result["control_run"] = {"broke": what, "status": status, "exit": code}
                if red == "PASS" and "find" in control and not i:
                    return done("FAIL", f"cannot fail: still passes with {what}")
                if red == "UNVERIFIED" and status == "ran":
                    return done(red, f"with {what}: {why}")
                if status != "ran":                                     # the author's edit may itself be what never ends
                    stopped = status if "find" in control and not i else early
                elif "find" in control and not i and adds_a_stop(control):
                    stopped = "the edit stops the program instead of changing a result"
                else:
                    stopped = merely_stopped(claim, code, out, err, tests) or early * (code not in (0, claim.get("expect_exit", 0)))
                if red != "PASS" and not stopped:
                    break
                green, ended = green or what * (red == "PASS"), ended or f"with {what}, {stopped}" * (red != "PASS")
            else:
                if not ended:
                    return done("FAIL", f"cannot fail: still passes with {green or 'an empty file'}")
                return done("UNVERIFIED", f"{ended}{f', and it still passes with {green}' * bool(green)}. That shows that the command "
                                          "uses the file, not that it checks what the file does; give a control whose edit changes a result")
            # The red run came second. If the claim does not pass again now that the work does what it did, then the
            # order, the time, something an earlier run left behind, or the mere fact that somebody edited the file
            # decides the result, and the red says nothing about the work.
            write(control["file"], harmless or original, True)
            status, code, out, err, again, why = run()
            result["repeat_run"] = {"status": status, "exit": code}
            if again != "PASS" and harmless:
                write(control["file"], original, True)
                if run()[4] == "PASS":
                    return done("UNVERIFIED", f"goes red when {control['file']} only gains a comment ({why}): it notices that the "
                                              "file was edited, not what the file does")
            if again != "PASS":
                return done("UNVERIFIED", f"not repeatable: passed, but not again after the control was undone ({why}), so its "
                                          "red run does not show that it tests the work")
            if added:                                                                                 # P9
                write(control["file"], original, True)
                for name in added:
                    write(name, None)
                *_, alone, why = run()
                if alone != "PASS":
                    why_review = f"passes only with test files added since the baseline ({', '.join(added[:4])}): without them, {why}"
    except RecursionError:
        return done("UNVERIFIED", f"control could not be applied: {control['file']} is nested too deeply to be read")
    except (ControlError, OSError) as exc:
        return done("UNVERIFIED", f"control could not be applied: {exc}")

    loose_file = not_committed(claim, root, top, loose, strays)
    if loose_file:                                                                                    # P10
        return done("UNVERIFIED", f"passes here, but {loose_file} is not committed (untracked or git-ignored), "
                                  "so nobody else can re-run this")
    awaiting = review_problem(claim, why_review, approvers, authors)
    if awaiting:                                                                                      # P8, P9
        return done("UNVERIFIED", "passes, awaiting review: " + awaiting)
    if why_review and not authors and not norm_name(claim.get("author")):
        allowed += "; approved, but no author is named, so nobody compared the two"
    return done("PASS", f"red when {control['file']} is {'edited' if 'find' in control and not i else what[len(control['file']) + 1:]}{allowed}")


# ---------------------------------------------------------------------------------------------------------------
# 6. The command line.
# ---------------------------------------------------------------------------------------------------------------

def sha256_of(path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main(argv: "list[str] | None" = None) -> int:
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
    ap.add_argument("--author", action="append", default=[], metavar="NAMES", help="who made this change, as you know "
                    "it (the claims file may say something else): their approval never counts")
    ap.add_argument("--require-review", action="store_true", help="every claim needs an approver who is not its author")
    ap.add_argument("--committed", action="store_true", help="grade a clean copy of the last git commit, not the "
                    "working files; every claim gets a copy of its own")
    ap.add_argument("--pass-env", action="append", default=[], metavar="NAME", help="give commands this secret-looking "
                    "environment variable (its value is still removed from the report)")
    ap.add_argument("--wrap", default="", metavar="CMD", help="put this command in front of every claim's command, "
                    "for example a sandbox")
    ap.add_argument("--version", action="version", version=f"done_check {__version__}")
    args = ap.parse_args(argv)
    with contextlib.suppress(ValueError, OSError):
        signal.signal(signal.SIGTERM, lambda *_: sys.exit(143))    # so a control is undone if the run is stopped

    link = linked_folder(args.claims)
    if link:
        say("CLAIMS FILE INVALID - refusing to grade:")
        say(f"  - the folder {link} is a symbolic link, so this could be another tree than the one it seems to be; "
            "give the real path")
        return 1
    report_dir = Path(args.claims).parent.resolve()
    if not args.list:           # whatever happens next, nobody should find an older or planted report and believe it
        with contextlib.suppress(OSError):
            (report_dir / "claims_report.json").unlink()
    # Compiled files that came with the change may not match its source (a .pyc states its source's size and time, and
    # both can be forged), so Python is pointed at a cache of this run's own, emptied before every command (P10).
    folders = [tempfile.mkdtemp(prefix="done_check_pycache_")]
    try:
        return run_all(args, report_dir, Path(args.claims).name, folders)
    finally:
        for folder in folders:
            shutil.rmtree(folder, ignore_errors=True)


def linked_folder(claims: str) -> str:
    """The first folder on the way to the claims file that is a link the change could have made: one in a path relative
    to the current folder, or one inside a checkout. "" if there is none."""
    for folder in reversed(Path(claims).parents):
        if folder.is_symlink() and (not Path(claims).is_absolute() or git_top(folder.parent)):
            return str(folder)
    return ""


def write_report(path: Path, report: dict) -> None:
    """The author's tree may hold a link by this name, leading anywhere: replace what is there, never write into it."""
    with contextlib.suppress(OSError):
        path.unlink()
    with contextlib.suppress(OSError):
        with open(path, "x", encoding="utf-8") as f:             # "x" creates a new file or fails; it follows no link
            json.dump(report, f, indent=2)


def compare(old_tree: Path, root: Path, top, checkout, old_claims: list, claims: list, own: str, changed: dict) -> dict:
    """P9, given the previous tree: adds to `changed` the claims whose check was edited, and returns {id: the test files
    added beside an unchanged check}."""
    known = [c for c in claims if c["id"] in {o["id"] for o in old_claims}]
    old_top, new_top, sub, missing = common_top(old_tree, root, known, top)
    edited = edited_since(old_top, new_top, checkout)
    edited -= {posixpath.join(sub, n) + new for n in (own, "claims_report.json") for new in ("", " (new)")}  # compared already
    # Nor is the claims file followed as a list of files: it names those of every claim.
    old_files = [f for f in files_of(old_top) if f != posixpath.join(sub, own)] if edited else []
    installed, added = installed_modules() if edited else set(), {}
    for c in known:
        files = weakened_checks(c, edited, old_top, old_files, new_top, sub, installed) if edited else []
        why = [changed.get(c["id"])]
        if files:
            why.append(f"its check files were edited since the baseline ({', '.join(files[:4])}{', ...' if files[4:] else ''})")
        if missing:
            why.append(f"its check may use {missing}, outside the folders that can be compared (give --baseline the same folder "
                       "of a full checkout)")
        if any(why):
            changed[c["id"]] = "; ".join(filter(None, why))
        elif edited:
            # Paths are relative to the common top; the claim runs in the folder `sub` below it.
            added[c["id"]] = [os.path.relpath(f, sub or ".").replace(os.sep, "/") for f in added_tests(c, edited, new_top, sub)]
    return added


def run_all(args, report_dir: Path, name: str, folders: list) -> int:
    path, checkout, commit = report_dir / name, git_top(report_dir), (git(report_dir, "rev-parse", "HEAD") or b"").decode().strip()
    if args.committed:
        path = committed_copy(report_dir, commit, folders)
        if path is None:
            say("--committed needs a git checkout with at least one commit")
            return 2
        path = path / name
    root, sha = path.parent, ""
    try:
        if path.is_symlink():      # it could lead to another tree, for example the trusted one, and grade that instead
            raise ValueError("it is a symbolic link; the claims file must be a regular file")
        spec, sha = read_json(path)
        errors = validate(spec, name)
    except (OSError, ValueError, RecursionError) as exc:
        errors = [f"cannot read {name}: {exc}"]
    if errors:
        say("CLAIMS FILE INVALID - refusing to grade:")
        for e in errors:
            say(f"  - {e}")
        return 1
    all_claims = spec["claims"]

    changed, removed, was_by, added = {}, [], {}, {}
    if args.baseline:
        # A file is the previous claims file. A folder is the previous tree: its claims file, and its tests too.
        old_tree = Path(args.baseline) if os.path.isdir(args.baseline) else None
        try:
            old = read_json(old_tree / name if old_tree else args.baseline)[0]["claims"]
            if not isinstance(old, list):
                raise TypeError("'claims' is not a list")
            old = [c for c in old if isinstance(c, dict) and is_line(c.get("id"))]
            changed, removed = since_baseline(old, all_claims)
            was_by = {c["id"]: norm_name(c.get("author")) for c in old}
        except (OSError, ValueError, TypeError, KeyError) as exc:
            say(f"BASELINE UNREADABLE - cannot tell what changed: {args.baseline}: {exc!r}")
            return 2
        if old_tree:
            added = compare(old_tree, root, folders[-1] + "/tree" if args.committed else checkout, checkout, old, all_claims,
                            name, changed)
    approvers = {norm_name(n) for names in args.approved_by for n in names.split(",")} - {""}
    authors = {norm_name(n) for names in args.author for n in names.split(",")} - {""}
    env, secret = command_environment(args.pass_env)
    env["PYTHONPYCACHEPREFIX"] = folders[0]
    state, top, loose = (f"a clean copy of commit {commit[:12]} (--committed)", None, set()) if args.committed \
        else tree_state(root)
    me = Path(__file__).resolve()
    my_sha = sha256_of(me)
    head = [f"done_check {__version__}  sha256 {my_sha}  {me}",
            f"claims   {report_dir / name}  sha256 {sha}",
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
            say(f"{c['id']:<10}{in_full(c['claim'])}")
            say(f"{'':<10}runs:   {shlex.join(words_of(c['cmd']))}")
            say(f"{'':<10}breaks: {describe(c['control']) if 'control' in c else '(no control)'}")
        say(f"LISTED {len(all_claims)} claims; nothing was run")
        return 2

    left = originals_of(root)
    if os.path.lexists(left):
        say("NOT GRADED - nothing was run:")
        say(f"  - {left} exists. Another run is checking this folder now, or an earlier one was killed while a file was broken "
            "on purpose. README.txt in it says where each original belongs. Put them back, delete the folder, run again")
        return 2

    skipped = [c["id"] for c in all_claims if args.fast and c.get("tier", "fast") == "slow"]
    strays, watched, touched = strays_in(top), None, ""
    if not args.committed:
        base = Path(top) if top else root
        controls = {os.path.relpath(os.path.realpath(root / c["control"]["file"]), os.path.realpath(base)) for c in all_claims if "control" in c}
        watched = Watched(base, top, loose, args.baseline, {f.replace(os.sep, "/") for f in controls})
    results = []
    for i, c in enumerate(c for c in all_claims if c["id"] not in skipped):
        if touched:
            results.append({**c, "verdict": "UNVERIFIED", "detail": f"not graded: {touched}"})
            continue
        if args.committed and i:                       # a command may have changed the copy, so each claim gets its own
            shutil.rmtree(folders.pop(), ignore_errors=True)
            root = committed_copy(report_dir, commit, folders)
            if root is None:
                touched = f"commit {commit[:12]} could not be copied again"
                results.append({**c, "verdict": "UNVERIFIED", "detail": f"not graded: {touched}"})
                continue
        why = changed.get(c["id"], "") or (REVIEW_ALL if args.require_review else "")
        results.append(check_claim(c, root, env, secret, shlex.split(args.wrap), why, approvers, top, loose, strays,
                                   (authors | {was_by.get(c["id"], "")}) - {""}, added.get(c["id"], ())))
        files = watched.changed() if watched else []
        if files:                                                                                      # P9
            touched = f"the command of {c['id']} changed {', '.join(files[:4])}{', ...' if files[4:] else ''}"
            if results[-1]["verdict"] == "PASS":
                results[-1].update(verdict="UNVERIFIED", detail="its command changed files of the tree it is graded on: "
                                   f"{', '.join(files[:4])}{', ...' if files[4:] else ''} (--committed gives every claim a copy of its own)")

    def approved(old):
        return bool(approvers - authors - {norm_name(old.get("author"))})
    for old in removed:                                                                                # P9
        if not approved(old):
            results.append({"id": old["id"], "claim": str(old.get("claim", "")), "verdict": "UNVERIFIED",
                            "detail": "claim removed since the baseline; needs approval by someone other than its "
                                      "author (--approved-by)"})

    counts = {v: sum(r["verdict"] == v for r in results) for v in ("PASS", "FAIL", "UNVERIFIED")}
    total = len(all_claims) + sum("cmd" not in r for r in results)
    report = {"ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "checker": {"version": __version__, "sha256": my_sha, "path": str(me)},
              "claims_file": {"path": str(report_dir / name), "sha256": sha}, "tree": state,
              "baseline": args.baseline, "approved_by": sorted(approvers), "authors": sorted(authors),
              "removed_with_approval": [o["id"] for o in removed if approved(o)],
              "total": total, "counts": counts, "skipped_ids": skipped, "results": results}
    write_report(report_dir / "claims_report.json", report)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for line in head:
            say(line)
        for r in results:
            say(f"{r['id']:<9} {r['verdict']:<11} {in_full(r['claim']):<60}  {r['detail']}")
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
