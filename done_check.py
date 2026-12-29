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
import gzip
import hashlib
import itertools
import json
import posixpath
import re
import shlex
import shutil
import signal
import site
import stat
import subprocess
import tempfile
import threading
import time
import tokenize
import unicodedata
import warnings
import xml.etree.ElementTree
from datetime import datetime, timezone
from pathlib import Path

__version__ = "0.5.0"

VALID_KEYS = {"id", "claim", "cmd", "expect", "expect_all", "expect_regex", "expect_empty", "expect_tests",
              "expect_exit", "reject_regex", "control", "tier", "timeout", "author", "reviewer"}
EVIDENCE_KEYS = ("expect", "expect_all", "expect_regex", "expect_empty", "expect_tests")
CHECK_FIELDS = ("claim", "cmd", *EVIDENCE_KEYS, "expect_exit", "reject_regex", "control")  # what a reviewer approved
TEST_ALLOWANCES = ("skipped", "xfailed", "xpassed", "deselected")
SHELLS = {"sh", "bash", "dash", "zsh", "ksh", "fish", "csh", "tcsh", "cmd", "powershell", "pwsh"}
CHECK_CONFIG = {"conftest.py", "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "tox.toml",
                "setup.cfg", "pyproject.toml", "noxfile.py", "makefile", "gnumakefile", "justfile", "package.json",
                "sitecustomize.py", "usercustomize.py", "cargo.toml", "cmakelists.txt", "ctestcustom.cmake",
                "ctestconfig.cmake", "phpunit.xml", "phpunit.xml.dist", "deno.json", "deno.jsonc", "biome.json", "bunfig.toml",
                "pom.xml", "build.gradle", "build.gradle.kts", "rakefile", "dune-project", "build.rs", ".eslintignore", ".perlcriticrc",
                ".npmrc", ".yarnrc", ".yarnrc.yml", ".pnpmfile.cjs", "node.config.json", "pyvenv.cfg", "entry_points.txt"}      # the last one: pytest loads plug-ins that a *.dist-info folder here announces
CONFIG_NAME = re.compile(r"(jest|vitest|vite|karma|playwright|cypress|babel|ava|mocha|eslint|webpack)\.(config|conf|workspace)"
                         r"\.\w+|\.(mocharc|babelrc|swcrc|nycrc|eslintrc|rspec|flake8|pylintrc|coveragerc)(\.\w+)?"
                         r"|\.?(ruff|mypy|nextest)\.(toml|ini)|[jt]sconfig([.-][\w.-]+)?\.json|\.golangci\.\w+|phpstan\.neon(\.dist)?")
TEST_FILE = re.compile(r"(test[_-].*|tests?\.\w+|test\w*\.py|.*[_.-](test|spec)s?\.\w+|.*\.(snap|snapshot|golden|t)|.*\.approved\.\w+)$")
TEST_CLASS_FILE = re.compile(r"\w*[a-z0-9]Tests?\.(java|kt|scala|cs|swift|php|cpp|cc)$")       # here capitals matter
TEST_FOLDERS = {"test", "tests", "testing", "__tests__", "spec", "specs", "t", "__snapshots__", "snapshots", "testdata", "e2e"}
PYTHON = re.compile(r"python[\d.]*$")
DATA_FILE = re.compile(r".*\.(json|csv|tsv|txt|ya?ml|toml|ini|cfg|xml|dat|npy|npz|nc|h5|hdf5|pkl|parquet)$", re.I)
DOCUMENT = re.compile(r".*\.(md|rst|html?|pdf|png|jpe?g|svg|ipynb)$", re.I)
COMMENT = {**dict.fromkeys(("py", "r", "jl", "sh", "rb", "pl", "yml", "yaml", "toml", "cfg", "mk", "cmake"), "#"), "sql": "--",
           **dict.fromkeys(("c", "h", "cc", "cpp", "cxx", "hpp", "js", "mjs", "cjs", "ts", "jsx", "tsx", "rs", "go",
                            "java", "kt", "cs", "swift", "scala"), "//"), "f90": "!", "f95": "!", "lua": "--",
           "m": "%", "tex": "%", "md": "", "rst": "", "html": ""}      # how a line that changes nothing is written
CODE = {k for k in COMMENT if k not in ("yml", "yaml", "toml", "cfg", "mk", "cmake", "tex", "md", "rst", "html")}       # what a program is written in
# Endings of files that hold a program, also in languages that no other list here knows. Text found in one says what is written.
SOURCE = CODE | {"pyx", "pxd", "pxi", "pyi", "f", "for", "f03", "f08", "mm", "s", "asm", "zig", "cu", "cuh", "adb", "ads", "pas", "d", "nim", "hs", "ml",
                 "mli", "php", "vue", "svelte", "ex", "exs", "erl", "clj", "cljs", "groovy", "dart", "vb", "fs", "fsx", "ps1", "bat", "cmd", "zsh", "bash",
                 "fish", "awk", "tcl", "v", "sv", "vhd", "vhdl", "lisp", "el", "scm", "rkt", "coffee", "sol", "proto", "glsl", "hlsl", "wgsl", "cl", "hh",
                 "hxx", "inl", "ipp", "tpp", "m4", "y", "l", "sage", "do", "ado", "stan", "bug", "jags", "mod", "gms", "sas", "wl", "pro", "cob", "cbl"}


def is_source(path: str) -> bool:
    return "." in posixpath.basename(path) and path.rsplit(".", 1)[-1].lower() in SOURCE


def is_data(path: str) -> bool:
    """A file of values, of whatever kind: a table, an archive, an image of the sky (.fits). Known by what it is not."""
    ending = posixpath.basename(path).lstrip(".").rpartition(".")[2] if "." in posixpath.basename(path).lstrip(".") else ""
    return bool(DATA_FILE.match(path)) or bool(ending) and not (is_source(path) or DOCUMENT.match(path) or re.fullmatch(
        r"pyc|pyo|so|pyd|dll|dylib|o|a|obj|exe|class|rlib|mk|cmake|tex|lock|log|\d+", ending.lower()))


CRASH = "Traceback (most recent call last)"
MAX_BYTES = 5_000_000        # of a claims file, and of each output stream of one run, held in the checker's memory
PATTERN_SECONDS = 10         # for one use of an author's regular expression
PATTERN_MEMORY = 1_000_000_000        # bytes, for the same
READ_SECONDS = 60            # for reading and checking the whole claims file, before anything runs
GRADE_SECONDS = 90           # for reading what one run printed
COMPARE_SECONDS = 900        # for the comparison with the previous version
PIPE_GRACE = 1.0             # seconds to wait for output after the program itself has ended
SECRET_NAME = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|PRIVATE|APIKEY|_KEY|AUTH(?!OR)|COOKIE|_PAT$", re.I)
NOT_SECRET = re.compile(r"SSH_AUTH_SOCK|XAUTHORITY|GIT_CONFIG_KEY_\d+")       # names that only look secret
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class TooSlow(Exception):
    """This program's own reading of something the author wrote takes longer than anybody can wait."""


@contextlib.contextmanager
def time_limit(seconds: float, what: str):
    """P2: ends this program's own work after so many seconds, wherever it is, by an alarm. (Where there are no alarms, on
    Windows or outside the main thread, only the limits inside that work are left.)"""
    if not hasattr(signal, "setitimer") or threading.current_thread() is not threading.main_thread():
        yield
        return

    def stop(*_):
        raise TooSlow(f"{what} took over {seconds:g}s; stopped")
    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, seconds)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, before or signal.SIG_DFL)


# ---------------------------------------------------------------------------------------------------------------
# 1. The claims file: everything that would force the checker to guess is refused before anything runs (P5).
# ---------------------------------------------------------------------------------------------------------------

def forges(ch: str) -> bool:
    """Could this character make a reader see a line, or an order of words, that is not there? Every control
    character but the tab, every Unicode line break (U+0085, U+2028, U+2029), direction marks and other invisible
    characters, variation selectors, letters that print as nothing, and half characters. The two joiners that ordinary
    writing needs are allowed."""
    return ch not in "\t\u200c\u200d" and (unicodedata.category(ch) in ("Cc", "Cf", "Cs", "Zl", "Zp")
                                           or ch in "\u034f\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180f\u2800\u3164\uffa0"
                                           or "\ufe00" <= ch <= "\ufe0f" or "\U000e0100" <= ch <= "\U000e01ef")


EMOJI = re.compile("(?<=[\u2000-\u33ff\U0001f000-\U0001faff])\ufe0f")            # the mark that asks for the coloured form of a symbol


def is_line(value) -> bool:
    """One non-empty line of text with nothing in it that could forge what a reader sees (P5)."""
    return isinstance(value, str) and bool(value.strip()) and not any(map(forges, EMOJI.sub("", value)))


def say(line: str) -> None:
    """Everything the checker prints for a reader goes through here: one call, one line. Text from the change (a
    word of a command, a file name) cannot start a line of its own; such characters are shown as escapes (P5)."""
    line = re.sub(r"^(\s*)(::|##\[)", lambda m: f"{m[1]}\\{m[2]}", str(line))        # a CI service would take it for a command to itself
    print("".join(ch.encode("unicode_escape").decode() if forges(ch) else ch for ch in line))


def plain_letters(ch: str) -> str:
    """The Latin letter that a letter is a variant of, by its name in the Unicode table: "l" for the Polish one with a
    stroke, "o" for a small capital O or an open o. Anything else as it is."""
    kind = re.match(r"LATIN (?:SMALL |CAPITAL |LETTER )+(?:[A-Z]{2,} )*([A-Z])(?= |$)", unicodedata.name(ch, "")) if ord(ch) > 127 else None
    return kind[1].lower() if kind else ch


def misread(ch: str) -> bool:
    """Could a reader take this character for another one, or for none, or see it in another place than where it is?"""
    if ord(ch) < 128:
        return forges(ch)
    same = ch.translate(LOOKALIKE_CAPITALS).lower().translate(LOOKALIKE)
    return forges(ch) or ch in "\u200c\u200d" or not ch.isalnum() or same.isascii() or unicodedata.normalize("NFKC", ch) != ch \
        or unicodedata.bidirectional(ch) in ("R", "AL", "AN") or "WITH" not in unicodedata.name(ch, "") and plain_letters(ch) != ch


def shown(text: str) -> str:
    """A command, or the name of a file, so that no two that differ look the same (P3): what can be misread becomes an
    escape, and so do line breaks; a backslash that is really there is then doubled."""
    text = re.sub(r"\\(?=[\\nrtxuUN0-9\n])", r"\\\\", str(text))
    return "".join(ch.encode("unicode_escape").decode() if misread(ch) else ch for ch in text)


def quoted(name: str) -> str:
    """The name of a file inside a sentence of this program. One that could be read as part of the sentence is in quotes (P5)."""
    return shown(name) if re.fullmatch(r"[\w./@+\-\[\]]*", name) else '"' + shown(name).replace('"', '\\"') + '"'


def listed(names, most: int = 4) -> str:
    names, notes = list(names), r"(.*?)( \((?:new|the claim's own control: .*|it asks whether .*|it reaches into .*|a result; .*|compiled; .*|the tests inside it)\))?"
    found = [re.fullmatch(notes, n, re.S) for n in names[:most]]
    return ", ".join(quoted(m[1]) + shown(m[2] or "") for m in found) + ", ..." * bool(names[most:])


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


# The same for capitals, which can look alike where the small letters do not: Greek, Cyrillic, Armenian, Cherokee, Lisu.
LOOKALIKE_CAPITALS = str.maketrans(
    "\u0391\u0392\u0395\u0396\u0397\u0399\u039a\u039c\u039d\u039f\u03a1\u03a4\u03a5\u03a7\u03dc\u03f9\u037f"
    "\u0410\u0412\u0415\u0405\u0406\u0408\u041a\u041c\u041d\u041e\u0420\u0421\u0422\u0423\u0425\u04ae\u04c0\u050c\u051a\u051c\u0555\u054d\u054f"
    "\u13a0\u13a1\u13a2\u13a9\u13aa\u13ab\u13ac\u13b3\u13b7\u13bb\u13bd\u13be\u13c0\u13c3\u13d2\u13d4\u13d5\u13d9\u13da\u13de\u13df\u13e2\u13e6\u13e7\u13f4"
    "\ua4d0\ua4d1\ua4d3\ua4d4\ua4d6\ua4d7\ua4d9\ua4da\ua4dc\ua4dd\ua4df\ua4e0\ua4e1\ua4e2\ua4e3\ua4e6\ua4e7\ua4ea\ua4eb\ua4ec\ua4ee\ua4f0\ua4f2\ua4f3\ua4f4",
    "ABEZHIKMNOPTYXFCJ" "ABESIJKMHOPCTYXYIGQWOUS" "DRTYAJEWMHYOGZRWSVSLCPKJB" "BPDTGKJCZFMNLSRVHWXYAEIOU")


def norm_name(name) -> str:
    """Names compared for 'is the reviewer the author?': case, spacing, accents, invisible marks, an @ in front and
    letters that look alike do not count (P8), nor does punctuation: "mary-jane" is "mary jane"."""
    def dropped(ch):                                 # accents; not the vowel signs of Indian writing, nor the voicing marks of kana
        kind = unicodedata.name(ch, "")
        return forges(ch) or unicodedata.category(ch)[0] == "C" or unicodedata.category(ch)[0] == "M" and kind.startswith(
            ("COMBINING", "HEBREW", "ARABIC")) and "KATAKANA" not in kind
    plain = unicodedata.normalize("NFKD", unicodedata.normalize("NFKC", str(name or "")).casefold())
    plain = "".join(ch if ch.isalnum() or unicodedata.category(ch)[0] == "M" else " " for ch in map(plain_letters, plain) if not dropped(ch) or ch == "\t")
    return " ".join(plain.translate(LOOKALIKE).split())


class Person:
    """One name as it was given, equal to every name that a reader could take for the same: in either case, with its words
    in another order ("Smith Alice") or run together ("alicesmith"). What stands beside a name in brackets may be a second
    name or where somebody works: it can equal a name, but not what stands in the brackets of somebody else."""

    def __init__(self, shown: str):
        self.shown = " ".join(shown.split())
        beside = [b for b in re.findall(r"[(\[{]([^()\[\]{}]*)[)\]}]", shown) if "@" not in b]
        name = re.sub(r"[(\[{][^()\[\]{}@]*[)\]}]", " ", shown)
        mail = re.findall(r"(?<=<)[^\s<>()]+@[^\s<>()]+(?=>)|[^\s<>()]+@[^\s<>()]+\.\w+", name)
        for address in mail:
            name = name.replace(address, " ")
        self.keys = self.of(name).union(*map(self.of, mail))
        self.beside = set().union(*map(self.of, beside))
        if not self.keys:
            self.keys, self.beside = self.beside, set()

    @staticmethod
    def of(name: str) -> set:
        names = (norm_name(name), norm_name(unicodedata.normalize("NFKD", name).translate(LOOKALIKE_CAPITALS)))
        return {"".join(words) for n in names for words in (n.split(), sorted(n.split()))} - {""}

    def among(self, others) -> bool:
        return any(self.keys & (other.keys | other.beside) or self.beside & other.keys for other in others)


def people(*given) -> list[Person]:
    """Everybody named in these texts. "Smith, Alice", "alice & bob" and "Bob <bob@lab.org>" are split the same way
    wherever they stand, in the claims file or on the command line, so that nobody can be two people (P8)."""
    texts = [unicodedata.normalize("NFKC", text) for text in given if isinstance(text, str)]
    parts = [p for text in texts for p in re.split(r"[,;&+/\u3001\u060c]| and ", text)]
    found = [who for who in map(Person, parts) if who.keys]
    for whole in [w for text in texts for w in map(Person, re.findall(r"[^,;&+/]+, [^,;&+/]+", text)) if w.keys]:
        first = next((who for who in found if whole.shown.startswith(who.shown)), None)                # "Smith, Alice" is Alice Smith, too
        if first:
            first.keys |= whole.keys
    return found


def approvers_in(given: list[str]) -> list[Person]:
    """The people named with --approved-by. "alice,bob" is two; "Smith, Alice", with a space after the comma, may be one
    person or two, so it is one entry that does not count if any part of it is an author."""
    found = []
    for text in (part for names in given for part in re.split(r",(?!\s)", unicodedata.normalize("NFKC", names))):
        who = Person(text)
        who.keys = set().union(who.keys, *(p.keys for p in people(text)))
        who.beside = set().union(who.beside, *(p.beside for p in people(text)))
        found += [who] * bool(who.keys)
    return found


def is_name(value) -> bool:
    """A name written in one alphabet, with nothing invisible in it. (East Asian names often come with a Latin one.)"""
    if not is_line(value) or not value.strip().isprintable() or any(map(forges, value)) or not people(value):
        return False
    if not any(map(str.isalnum, value)):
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


# Programs whose work is to start another one, which is then what the claim is about.
LAUNCHERS = {"env", "timeout", "gtimeout", "nice", "ionice", "nohup", "stdbuf", "setsid", "time", "chrt", "taskset", "numactl", "xvfb-run",
             "unbuffer", "coverage", "kcov", "valgrind", "strace", "perf", "firejail", "bwrap", "unshare", "setarch", "sudo", "doas",
             "mpirun", "mpiexec", "srun", "exec", "command", "busybox", "flock", "bundle", "xargs", "catchsegv", "caffeinate"}
OWN_PYTHON = {"uv", "uvx", "poetry", "pipenv", "pdm", "hatch", "rye", "pixi", "conda", "mamba", "micromamba", "tox", "nox"}     # they bring their own
LAUNCHERS |= OWN_PYTHON
RUNNERS = {"pytest": "pytest", "py.test": "pytest", "unittest": "unittest", "jest": "jest", "vitest": "vitest", "cargo": "cargo",
           "mocha": "mocha", "prove": "prove", "ctest": "ctest", "rspec": "rspec", "doctest": "doctest"}
# Python modules that run another module or script, and whether its exit code is lost on the way.
RUN_BY_MODULE = {"coverage": False, "cProfile": True, "profile": True, "trace": True, "pdb": True, "runpy": False, "xdoctest": False,
                 "pyinstrument": False, "memory_profiler": True, "line_profiler": True, "kernprof": True, "viztracer": False}


# Which options of a launcher take the next word as their value, and how many plain words of its own it wants before the
# program ("timeout 100"). For those marked "all" the list of options is complete: any other option is only a switch.
TAKES_VALUE = {name: set(options.split()) for names, options in {
    "timeout gtimeout": "all -k -s --kill-after --signal", "nice": "all -n --adjustment", "ionice": "all -c -n -p -P -u --class --classdata",
    "stdbuf": "all -i -o -e --input --output --error", "env": "all -u -C --unset --chdir", "time": "all -f -o --format --output",
    "setsid": "all", "nohup": "all", "taskset": "all", "chrt": "all -T -P -D", "flock": "all -w -E --timeout --conflict-exit-code",
    "numactl": "-C -m -N -i -p --physcpubind --membind --cpunodebind --interleave --preferred", "xvfb-run": "-e -f -n -p -s -w",
    "coverage": "--rcfile --source --omit --include --data-file --context --concurrency --debug", "strace": "-o -e -p -s -u -E -a -S -b -I -O -P -X",
    "uv uvx": "--with --with-requirements --with-editable --python -p --extra --group --only-group --package --project --directory --env-file --from --index-url",
    "conda mamba micromamba": "-n -p --name --prefix --cwd", "poetry pdm": "-C -P -p --directory --project", "hatch pixi": "-e --env --environment --manifest-path",
    "sudo doas": "-u -g -h -p -C -r -t -T -U -D -R", "mpirun mpiexec srun": "-n -np -N -c -H -t -J -A --host --hostfile --map-by --bind-to",
    "xargs": "-n -I -P -L -s -d -a -E", "perf": "-e -o -p -r", "unshare": "-S -G -R -w", "caffeinate": "-t -w"}.items() for name in names.split()}
OWN_WORDS = {"timeout": 1, "gtimeout": 1, "flock": 1, "taskset": 1, "chrt": 1, "kcov": 1}


def is_program(word: str) -> bool:
    """Is this the name of a program that some rule here knows, or a file rather than the value of an option?"""
    name = program_name(word)
    return bool(PYTHON.match(name)) or "/" in word or bool(re.search(r"\.(py|sh|pl|rb|js)$", name)) or any(name in known for known in (
        RUNNERS, INLINE, STATIC, SHELLS, LAUNCHERS, ("make", "gmake", "git", "npx", "npm", "yarn", "pnpm", "go", "find", "sed")))


def started_by(words: list[str], i: int) -> int:
    """Where the program is that the launcher at i starts, or i. Each word is looked at once (P2)."""
    launcher = program_name(words[i])
    options, wanted = TAKES_VALUE.get(launcher, set()), OWN_WORDS.get(launcher, 0)
    k, doubtful = i + 1, i
    while k < len(words):
        word, value = words[k], words[k + 1] if k + 1 < len(words) else "-"
        if word.startswith("-") and word != "-":
            # An option that is not on the list may or may not take the next word ("--frob name").
            unsure = "all" not in options and word != "--" and "=" not in word and (word.startswith("--") or len(word) == 2)
            taken = word in options or unsure and not value.startswith("-") and not is_program(value)
            if taken and word not in options and doubtful == i:
                doubtful = k + 1
            k += 2 if taken else 1
        elif re.match(r"\w+=", word) or launcher in OWN_PYTHON | {"coverage", "bundle", "perf"} and re.fullmatch("run|exec|x|stat|record", word):
            k += 1
        elif wanted:
            wanted, k = wanted - 1, k + 1
        else:
            return k
    return doubtful


def program_at(words: list[str]) -> int:
    """Where the program is that does the work: the first word, or what "env NAME=value", "timeout 100", "uv run" and
    the like start."""
    i = 0
    while program_name(words[i]) in LAUNCHERS:
        k = started_by(words, i)
        if k == i:
            break
        i = k
    # Behind a launcher that is not on the list, a test runner is still found by "python -m pytest".
    return i if PYTHON.match(program_name(words[i])) else next((k for k in range(i, len(words) - 2) if words[k + 1] == "-m" and words[
        k + 2] in RUNNERS and PYTHON.match(program_name(words[k]))), i)


def what_runs(words: list[str]) -> str:
    """The name of the program, or of the Python module, that does the work: "pytest" for "timeout 9 python -m pytest"
    and for "coverage run -m pytest", "check.py" for "python check.py"."""
    i = program_at(words)
    name = program_name(words[i])
    if PYTHON.match(name):
        _, code, module = python_options(words, i)
        rest = words[i + 1:]
        while module in RUN_BY_MODULE:
            rest = rest[rest.index(module) + 1:] if module in rest else rest[1:]
            k = next((k for k, w in enumerate(rest) if w == "-m" and k + 1 < len(rest)), None)
            if k is None:
                return next((program_name(w) for w in rest if w.endswith(".py") or program_name(w) in RUNNERS), module)
            module = rest[k + 1]
        if module or code:
            return module or "-c"
        return next((program_name(w) for w in rest if not w.startswith("-")), name)
    if name in ("npx", "npm", "yarn", "pnpm"):
        return next((program_name(w) for w in words[i + 1:] if program_name(w) in RUNNERS or program_name(w) in STATIC), name)
    if name in ("node", "go") and re.search(r"\0(--test|test)\0", "\0" + "\0".join(words[i + 1:]) + "\0"):
        return name + " test"
    return name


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


def static_tool(words: list[str], root=None) -> bool:
    """Is this a known program that reads source code and does not run it? One that comes with the change is not, whatever
    it is called: "python tools/ruff", "./black", or "python -m ruff" where there is a ruff.py."""
    name, i = what_runs(words), program_at(words)
    if name not in STATIC:
        return False
    if PYTHON.match(program_name(words[i])):
        module = python_options(words, i)[2]
        return bool(module) and not (root and any(os.path.lexists(os.path.join(root, module + end)) for end in (".py", "/__init__.py")))
    return all("/" not in w or os.path.isabs(w) for w in words[i:] if program_name(w) == name)


def python_text(raw: bytes) -> tuple[str, str]:
    """(the text of a Python file, its encoding) as Python itself would read it: with the encoding that its first lines
    name, or a byte order mark. Raises ValueError if Python could not."""
    try:
        encoding = tokenize.detect_encoding(iter(raw.splitlines(True)).__next__)[0]
        return raw.decode(encoding), encoding
    except (SyntaxError, LookupError, StopIteration) as exc:
        raise ValueError(str(exc)) from None


def python_tree(text: str):
    """The syntax tree of some Python, or None if it does not parse."""
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")               # they are about the author's file, not about this program
            return ast.parse(text.lstrip("\ufeff"))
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
    named += [norm_path(w.split("=", 1)[1]) for w in words if w.startswith("-") and "=" in w and w.endswith(".py")]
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


def inline_python(words: list[str]) -> str:
    """The program text that this command gives to Python with -c, or ""."""
    i = program_at(words)
    return python_options(words, i)[1] if PYTHON.match(program_name(words[i])) else ""


def test_runner(words: list[str]) -> str:
    """The test runner this command starts, directly or through a launcher, or ""."""
    name, code = what_runs(words), inline_python(words)
    if code:
        return next((r for r in ("pytest", "unittest") if re.search(rf"\b{r}\b[\s\S]*\b(main|TextTestRunner)\b", code)), "")
    return RUNNERS.get(name, name if name in ("node test", "go test") else "")


# Options that leave tests out without the runner's summary saying so. (pytest -k and -m, cargo's filters and
# jest -t are counted by their runners.)
LEAVES_OUT = {"pytest": r"--(ignore|ignore-glob|lf|last-failed|sw|stepwise|stepwise-skip|doctest-ignore-import-errors)(=.*)?|"
                        r"-[a-zA-Z]*p ?no:(?!(cacheprovider|warnings|logging|capture|randomly|random_order|xdist|sugar|cov|benchmark|faulthandler|"
                        r"junitxml|pastebin|terminalprogress|threadexception|unraisableexception)$).*|"
                        r"(--override-ini=|-[a-zA-Z]*o=?)?(python_(files|classes|functions)|norecursedirs|collect\w*)\s*=.*|"
                        r"(--override-ini=|-[a-zA-Z]*o=?)?addopts\s*=.*-.*|--noconftest|--confcutdir.*",
              "unittest": r"-[a-z]*k.*|(-p|--pattern)[ =](?!test\*(\.py)?$).*", "jest": r"--(testPathIgnorePatterns|testPathPattern).*", "vitest": r"--exclude.*",
              "node test": r"--test-(name|skip)-pattern.*|--test-only", "go test": r"--?(test\.)?(run|skip|short)(=.*)?",
              "mocha": r"-g|--grep.*|-f|--fgrep.*|-i|--invert|--exclude.*", "ctest": r"-[A-Z]*[RELI].*|--(tests-regex|exclude|label).*",
              "rspec": r"-e|--example.*|-t|--tag.*|--exclude-pattern.*|--only-failures"}
# Options that run one test several times, so that a count of tests says little.
REPEATS = re.compile(r"--(keep-duplicates|keepduplicates|count|repeat|flake-finder|flake-runs|dist[= ]each)\b.*")
# Options that run a failing test again until it passes, so that work which fails now and then looks right.
RETRIES = re.compile(r"--(retries|retry|reruns|force-flaky|max-runs|only-rerun|flaky-test-attempts)\b(?![ =]0$).*")
# Options under which a runner only says what it would run.
RUNS_NONE = re.compile(r"--?(version|help|fixtures|fixtures-per-test|markers|h|V|co|collect-only|collectonly|setup-plan|setuponly|setup-only|listTests|"
                       r"list-tests|list|no-run|show-only|N|dry-run)(=.*)?")


def runs_none(words: list[str], lists: bool = False) -> bool:
    """Does an option keep this test runner from running tests? `lists`: and does it list them, as if they had passed?"""
    runner, found = test_runner(words), [m[1] for m in map(RUNS_NONE.fullmatch, words[program_at(words) + 1:]) if m]
    return bool(runner) and any(not (n == "V" and runner == "ctest") and not (lists and n in (
        "version", "help", "fixtures", "fixtures-per-test", "markers", "h", "V")) for n in found)
# Text given to another language's interpreter that would start a program of its own.
INLINE = {"perl": "-e", "ruby": "-e", "node": "-e", "php": "-r", "lua": "-e", "rscript": "-e", "r": "-e", "julia": "-e",
          "awk": "", "gawk": "", "mawk": "", "deno": "eval", "bun": "-e"}
STARTS_PROGRAM = re.compile(r"\b(system2?(?!\.)|exec([vl]\w*|(File)?(Sync)?)|spawn\w*|popen\w*|fork|child_process|qx|open3|proc_open|passthru|shell_exec)\b"
                            r"|`|\|\s*['\"]|['\"]\s*\|", re.I)
# Set in front of a program, these change what runs without the command showing it.
HIDING_VARIABLES = re.compile(r"PYTHON(?!(PATH|HASHSEED|UNBUFFERED|WARNINGS|IOENCODING|UTF8|DEVMODE|FAULTHANDLER|DONTWRITEBYTECODE|NODEBUGRANGES|"
                              r"TRACEMALLOC|_\w+)$)\w*|PYTEST_\w+|GIT_\w+|LD_\w+|DYLD_\w+|NODE_(?!ENV$)\w+|PERL\w*|RUBY\w*|GEM_\w+|BUNDLE_\w+|"
                              r"BASH\w*|ENV|SHELL|PATH|HOME|XDG_\w+|IFS|G?N?U?MAKE(FLAGS|FILES|OVERRIDES)|(_?JAVA\w*|JDK_JAVA)_OPTIONS|CLASSPATH|"
                              r"RUSTC\w*|RUSTDOC\w*|RUSTFLAGS|CARGO_(?!TARGET_DIR$|TERM_\w+$|INCREMENTAL$)\w+|LUA\w*|AWKPATH|AWKLIBPATH|"
                              r"R_(PROFILE|ENVIRON|LIBS)\w*|JULIA_(LOAD_PATH|DEPOT_PATH)|COVERAGE_\w+|TOX_\w+|PIP_\w+|UV_\w+|\w*PAGER|\w*EDITOR|"
                              r"GREP_OPTIONS|RIPGREP_CONFIG_PATH|GOFLAGS|CTEST_\w+|JEST_\w+")
# A line for a shell inside one word, whatever program it is given to: a program with arguments, and then a pipe, a
# redirection or a second command, any of which can lose its exit code or change what it said (P3).
SHELL_LINE = re.compile(r"(^|[^\w./-])((\./|/)?[\w./-]*/)?(python[\d.]*|pytest|py\.test|cargo|node|npm|npx|make|ctest|go|sh|bash|dash|tox|nox|perl|ruby|uv)"
                        r"[ \t][^|;&<>\n]{1,2000}(\|\|?|&&|;|>)[ \t]*[\w./&]")


def sed_runs(script: str) -> bool:
    """Does this sed script run a program: the command e, or the flag e of a replacement (s/a/b/e)? Each separator is
    looked for once, so a long script takes no longer than its length (P2)."""
    if re.search(r"(^|[;{}!\s\d$/,+~])e(\s|$|;)", script):
        return True
    marks = sorted(set(re.findall(r"s([^\w\s\\])", script)))
    for mark in marks[:50]:
        ends = [m.start() for m in re.finditer(re.escape(mark) + r"[gIpmM\d]*e", script)]
        if ends and mark in script[script.index("s" + mark) + 2:ends[-1]]:
            return True
    return len(marks) > 50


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


def python_drops_exit(code: str) -> str:
    """P3: how inline Python loses the exit code of what it runs, or "": a started program whose result nobody looks at, an
    exit that is caught, or one that is replaced."""
    tree = python_tree(code)
    if tree is None:
        return ""
    raised = {id(x) for n in ast.walk(tree) if isinstance(n, (ast.Raise, ast.Call)) for x in ast.walk(n.func if isinstance(n, ast.Call) else n)
              if isinstance(n, ast.Raise) or getattr(n.func, "id", "") == "SystemExit"}
    ends = {id(x) for n in ast.walk(tree) if isinstance(n, ast.Assert) or isinstance(n, ast.Call) and getattr(
        n.func, "attr", getattr(n.func, "id", "")) in ("exit", "SystemExit") for x in ast.walk(n)}
    for n in ast.walk(tree):
        name = getattr(n, "attr", getattr(n, "id", getattr(n, "value", "") if isinstance(n, ast.Constant) else ""))
        if isinstance(n, ast.ExceptHandler) and n.type is None or name in ("BaseException", "SystemExit") and id(n) not in raised:
            return "it catches the exit of what it runs"
        if name in ("_exit", "atexit", "excepthook", "threading", "multiprocessing", "_thread"):
            return f"{name} can replace or lose the exit code"
        if isinstance(n, ast.Call) and getattr(n.func, "attr", getattr(n.func, "id", "")) in ("run", "call", "Popen") and re.search(r"\bsubprocess\b", code):
            checked = any(k.arg == "check" and getattr(k.value, "value", None) is True for k in n.keywords)
            if not checked and id(n) not in ends and "returncode" not in code:
                return "it starts a program and does not look at its exit code (use check=True)"
    return ""


def git_problem(words: list[str], i: int) -> str:
    """git as the check itself: an alias is a shell line, and what git sees is that the checker edited a file."""
    for k in range(i + 1, len(words)):
        if words[k] in ("-c", "--config-env") or words[k].startswith(("--config-env=", "--exec-path=")):
            return "cmd runs an inline shell or can (git -c defines aliases and helpers); put the commands in a committed script"
        if not words[k].startswith("-") and words[k - 1] != "-C":
            plain = words[k] == "ls-files" and not any(w.startswith("-") for w in words[k + 1:])
            if words[k] not in GIT_READS and not plain:
                return (f"git {words[k]} can compare files with the commit, so under a control it would see the checker's own edit and "
                        "be red: it shows nothing about the work (accepted are " + ", ".join(sorted(GIT_READS)) + ")")
            return ""
    return ""


# git commands that say what is in a commit or in a file, not whether a file was edited.
GIT_READS = {"grep", "show", "log", "cat-file", "rev-list", "rev-parse", "ls-tree", "merge-base", "shortlog", "for-each-ref", "show-ref",
             "apply", "check-ignore", "check-attr", "fsck", "verify-commit", "verify-tag", "tag", "branch"}


def exit_code_lost(words: list[str]) -> str:
    """P3: the option or program in this command that ends with 0 whatever the program it runs said, or ""."""
    i = program_at(words)
    name, rest = program_name(words[i]), words[i + 1:]
    for k in range(i + 1):
        launcher = program_name(words[k])
        if launcher == "setsid" and not any(re.fullmatch(r"-[a-z]*w[a-z]*|--wait", w) for w in words[k + 1:i + 1]):
            return "setsid without --wait returns before the program has ended, and"
        if launcher in ("daemonize", "start-stop-daemon", "systemd-run", "screen", "tmux", "script", "at", "batch"):
            return launcher
    if PYTHON.match(name):
        letters, code, module = python_options(words, i)
        if python_drops_exit(code):
            return "python -c: " + python_drops_exit(code) + ", and"
        lost = "i" in letters or RUN_BY_MODULE.get(module) or module in ("code", "IPython", "timeit")
        return f"{words[i]} {'-i' if 'i' in letters else '-m ' + module}" if lost else ""
    if name in ("make", "gmake") and any(re.fullmatch(r"-[a-hj-zA-Z]*i\w*|--ignore-errors", w) and not re.match(r"-[CfIoWjl]", w) for w in rest):
        return f"{name} -i"
    if name == "find" and any(w in ("-exec", "-execdir", "-ok", "-okdir") for w in rest) and rest[-1] != "+":
        return "find -exec ... ;"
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
    at, runner = program_at(words), test_runner(words)          # (found once: a command can be long)
    main = program_name(words[at])
    lost = exit_code_lost(words)
    if lost:
        problems.append(f"cmd loses the exit code of what it runs ({lost} ends with 0 when that fails); run the program itself")
    if any(SHELL_LINE.search(w) for w in words):
        problems.append("cmd has a line for a shell inside one word; put the commands in a committed script")
    if main in ("sed", "gsed") and any(map(sed_runs, words[at + 1:])) and "--sandbox" not in words:
        problems.append("cmd runs an inline shell (sed's command e, or something that looks like it); add --sandbox, or use a committed script")
    if runner == "pytest" and re.search(r"\0-[a-zA-Z]*p\0?no:junitxml", "\0" + "\0".join(words)):
        problems.append("cmd switches off the record that pytest keeps of its tests (-p no:junitxml), which this checker reads")
    if runner == "pytest" and any(w.startswith("@") for w in words):
        problems.append("cmd keeps options in a file (@file), where a reader of the command does not see them; write them out")
    targets = [norm_path(w) for w in words[at + 1:] if not w.startswith("-") and (re.search(r"\.py(::|$)|/|^tests?\b", w)
                                                                             or runner == "unittest")]
    if runner == "unittest":                          # tests/test_a.py is tests.test_a, and holds tests.test_a.T.test_x
        targets = [re.sub(r"\.py$", "", w).replace("/", ".") for w in targets]
        targets += [t for t in set(targets) if any(t[:m.start()] in targets for m in re.finditer(r"\.", t[:1000]))]
    pairs = words + [" ".join(p) for p in zip(words, words[1:])]
    if runner and any(map(RETRIES.fullmatch, pairs)):
        problems.append("cmd runs a failing test again until it passes, so work that fails now and then would look right; run each test once")
    if runner and (any(map(REPEATS.fullmatch, pairs)) or len(set(targets)) < len(targets)):
        problems.append("cmd runs the same tests more than once (or names them twice), so the number that passed says little")
    last_text = max((i for i, w in enumerate(words) if re.fullmatch(r"-[a-z]*c|/c|-command", w.lower())), default=-1)
    for i, word in enumerate(words):
        name = program_name(word)
        runs_text = last_text > i
        if name in SHELLS and runs_text:
            problems.append(f"cmd runs an inline shell ({word} -c ...); put the commands in a committed script")
        if name in ("npx", "npm", "script", "su", "flock", "runuser") and re.search(
                r"\0(-c|--call|--command)[\0=]", "\0" + "\0".join(words[i + 1:i + 9]) + "\0"):
            problems.append(f"cmd runs an inline shell ({word} -c ...); put the commands in a committed script")
        if name in INLINE and i == at and any(map(STARTS_PROGRAM.search, words[i + 1:])):
            problems.append(f"cmd runs an inline shell (started by {word}'s program text); put the commands in a committed script")
        if name == "git" and git_problem(words, i):
            problems.append(git_problem(words, i))
        if name == "env":
            for w in (words[k] for k in range(i + 1, len(words))):
                if re.match(r"-[a-zA-Z0]*S|--split-string", w):
                    problems.append("cmd hides a second command line in one word (env -S); write its words out")
                elif w.startswith("-"):
                    problems.append(f"env {w}: env may only set variables here (env NAME=value program ...)")
                elif "=" in w and HIDING_VARIABLES.fullmatch(w.split("=")[0]):
                    problems.append(f"cmd sets {w.split('=')[0]}, which changes what runs without showing it; write options out")
                if not w.startswith("-") and "=" not in w:
                    break
        if PYTHON.match(name):
            letters, code, _ = python_options(words, i)
            if python_starts_program(code):
                problems.append("cmd runs an inline shell or another program from python -c; put the commands in a committed script")
            if "O" in letters or re.search(r"PYTHONOPTIMIZE|(^|[\s'\"])-O{1,2}($|[\s'\"])", code):
                problems.append("cmd switches Python's assertions off (-O): a test whose assertion is false would pass")
        if name == "timeit" and "-m" in words and any(map(python_starts_program, words[i + 1:])):
            problems.append("cmd runs an inline shell or another program from python -m timeit; put the commands in a committed script")
        if main in ("make", "gmake") and re.search(r"\$\(shell|\$\{shell|^\.?SHELL(FLAGS)?\s*[:?+]*=", word):
            problems.append(f"cmd changes what {main} runs ({word}); put it in a committed file")
        if word.startswith("PYTHONOPTIMIZE="):
            problems.append("cmd switches Python's assertions off (PYTHONOPTIMIZE)")
        if "pycache_prefix" in word:
            problems.append("cmd chooses where compiled Python files are read from (pycache_prefix); that is the checker's to set")
        if runner == "pytest" and re.search(r"\bcache_dir\s*=", word):
            problems.append("cmd chooses where pytest keeps results of earlier runs (cache_dir); every run has to start with none")
        if main in ("make", "gmake") and word.startswith("--eval") or main == "cargo" and word.startswith("--config") \
                and "runner" in " ".join(words[i:i + 2]):
            problems.append(f"cmd changes what {main} runs ({word}); put it in a committed file")
    return list(dict.fromkeys(problems))


def left_out(words: list[str]) -> list[str]:
    """Options of this command that leave tests out of the count (P6)."""
    pattern = LEAVES_OUT.get(test_runner(words))
    if not pattern:
        return []
    words = words[1:] + [n.value for n in ast.walk(python_tree(inline_python(words)) or ast.Module([], []))
                         if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    pairs = [f"{a} {b}" for a, b in zip(words, words[1:]) if re.fullmatch(r"-[a-zA-Z]*p|--pattern", a)]      # "-p no:unittest"
    return [w for w in words + pairs if re.fullmatch(pattern, w, re.S)]


def settings_left_out(claim: dict, root) -> tuple[list[str], list[str]]:
    """The same for options kept in a settings file of pytest: (those in a file that the command chooses with -c, those in
    the file that pytest finds by itself)."""
    words = words_of(claim["cmd"])
    if test_runner(words) != "pytest":
        return [], []
    given = "\0".join(words)
    chosen = [f for f in re.findall(r"\0(?:-[a-zA-Z]*?c|--config-file)[\0=]?([^\0]+)", given[given.find("pytest"):]) if os.path.isfile(os.path.join(root, f))]
    found = [f for f in [pytest_settings_file(root)[0]] if f]

    def options(files, narrow):
        settings = pytest_options("\n".join(pytest_section(text_of(os.path.join(root, f)), f in chosen) for f in files))
        given = re.findall(r"[^\s\[\],\"']+", settings.get("addopts", ""))
        # A file chosen for this claim also narrows what counts as a test; in the project's own file that is ordinary.
        return left_out(["pytest", *given]) + [f"{k}={v.strip()}" for k, v in settings.items() if narrow and k in (
            "python_files", "python_classes", "python_functions", "norecursedirs", "testpaths", "collect_imported_tests")]
    own = pytest_options("\n".join(pytest_section(text_of(f)) for f in found))
    ignored = [f"-c {f} (instead of {posixpath.basename(found[0])})" for f in chosen if found and not os.path.samefile(os.path.join(root, f), found[0])]
    if own.get("addopts", "").strip() and any(re.fullmatch(r"(--override-ini=|-[a-zA-Z]*o=?)?addopts\s*=.*", w) for w in words):
        ignored.append("addopts= (instead of the project's)")
    return options(chosen, True) + ignored, options(found if not chosen else [], False)


def pytest_settings_file(root) -> tuple[str, str]:
    """The file in which pytest finds its settings when it is started in this folder: (one inside the checkout or "", one
    in a folder above the checkout, if there is none inside, or "")."""
    inside, folder = True, Path(root)
    for place in [folder, *folder.parents]:
        for n in ("pytest.toml", ".pytest.toml", "pytest.ini", ".pytest.ini", "pyproject.toml", "tox.ini", "setup.cfg"):
            if (place / n).is_file() and ("pytest" in text_of(place / n) if inside else re.search(
                    r"^\s*\[(tool[.:])?pytest", text_of(place / n), re.M) or n.lstrip(".").startswith("pytest")):
                return (str(place / n), "") if inside else ("", str(place / n))
        inside = inside and not (place / ".git").exists()
    return "", ""


def retries_in_settings(words: list[str], root) -> str:
    """The same for a test that is run again until it passes, in a settings file of these runners; or ""."""
    if test_runner(words) not in ("mocha", "vitest", "cargo", "jest", "ctest") and "playwright" not in map(program_name, words):
        return ""
    names = [n for n in sorted(os.listdir(root)) if CONFIG_NAME.fullmatch(n.lower())] + [".config/nextest.toml", "package.json"]
    return next((n for n in names if re.search(r"\bretr(y|ies)\b[\"']?\s*[:=]\s*[1-9{]", text_of(os.path.join(root, n)))), "")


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
    if not is_line(c.get("id")) or not re.fullmatch(r"[\w.:/#@+-]{1,60}", c["id"]) or "::" in c["id"] or any(map(misread, c["id"])):
        problems.append("missing id (it must be one word of at most 60 letters, digits and . : / # @ + - _, without ::)")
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
    if any(who.among(people(c.get("author"))) for who in people(c.get("reviewer"))):
        problems.append("reviewer is the author; review must come from someone else")
    if "control" in c and not command:
        problems += control_problems(c["control"], words_of(c["cmd"]), claims_name)
    return problems


def read_json(path) -> tuple:
    """(what a JSON file holds, the SHA-256 of exactly the bytes that were read). An object that gives the same key
    twice is refused: a reader sees one, the parser the other."""
    def no_duplicates(pairs):
        found = {}
        for key, value in pairs:
            if key in found:
                raise ValueError(f"the key {key[:200]!r} appears twice in one object")
            found[key] = value
        return found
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
    errors: list[str] = []
    try:
        with time_limit(READ_SECONDS + 3, "checking the claims file"):
            errors += spec_problems(spec, claims_name)
    except TooSlow as exc:
        errors.append(str(exc))
    return errors


def spec_problems(spec, claims_name: str) -> list[str]:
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
    code = ("import json, re, sys\ntry:\n    import resource\n    resource.setrlimit(resource.RLIMIT_AS, (%d, %d))\n"
            "except (ImportError, OSError, ValueError):\n    pass\nq = json.load(sys.stdin)\ntry:\n    hit = getattr(re.compile(q[0], q[3]), q[1])\n"
            "except Exception as exc:\n    sys.exit(str(exc) or type(exc).__name__)\n"
            "print(json.dumps([i for i, text in enumerate(q[2]) if hit(text)]))") % (PATTERN_MEMORY, PATTERN_MEMORY)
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
ANSI = re.compile(r"\x1b(\[[0-?]*[ -/]*[@-~]|\][^\x07\x1b\n]{0,2000}(\x07|\x1b\\))")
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


# What other runners write: a pattern for one line, and what each number in it counts.
OTHER_SUMMARIES = [(re.compile(pattern), names) for pattern, names in (
    (r"\s*(\d{1,9}) passing\b.*", "passed"), (r"\s*(\d{1,9}) pending", "skipped"), (r"\s*(\d{1,9}) failing", "failed"),               # mocha
    (r"(\d{1,9}) examples?, (\d{1,9}) failures?(?:, (\d{1,9}) pending)?.*", "all failed skipped"),                                        # rspec
    (r".*Tests run: (\d{1,9}), Failures: (\d{1,9}), Errors: (\d{1,9}), Skipped: (\d{1,9}).*Time.*", "all failed error skipped"),        # maven, per class
    (r"OK \((\d{1,9}) tests?, \d+ assertions?\)", "passed"),                                                                            # phpunit
    (r"Tests: (\d{1,9}), Assertions: \d+(?:, Errors: (\d{1,9}))?(?:, Failures: (\d{1,9}))?.*?(?:, Skipped: (\d{1,9}))?.*", "all error failed skipped"),
    (r".*Failed:\s+(\d{1,9}), Passed:\s+(\d{1,9}), Skipped:\s+(\d{1,9}), Total:.*", "failed passed skipped"),                          # dotnet
    (r"\d+% tests passed, (\d{1,9}) tests failed out of (\d{1,9})", "failed all"), (r"\s*\d+ - .* \((?:Skipped|Disabled|Not Run)\)", "one:skipped"),   # ctest
    (r"\s*--- PASS: .*", "one:passed"), (r"\s*--- FAIL: .*", "one:failed"), (r"\s*--- SKIP: .*", "one:skipped"),                          # go test -v
    )]
NODE_LINE = re.compile(r"[#\u2139] (tests|pass|fail|cancelled|skipped|todo) (\d{1,9})")
VITEST_LINE = re.compile(r"\s*Tests\s+(\d{1,9} [a-z ]+?(?: \| \d{1,9} [a-z ]+?)*) \(\d+\)")
TAP_LINE = re.compile(r"\s*(not )?ok \d+\b(?:(?!#).)*(?:# *(skip|todo)\b.*)?", re.I)


def other_summaries(output: str, runner: str = "") -> list[dict]:
    """The counts of node's runner, mocha, rspec, go, ctest and others, and of any output in the Test Anything
    Protocol (a plan "1..4", and then "ok 1 ...")."""
    counts, node, tap, plan = dict.fromkeys(COUNTED, 0), {}, dict.fromkeys(COUNTED, 0), False
    everything, seen, lines = 0, False, output.splitlines()
    for line in lines:
        if len(line) > 500:
            continue
        vitest = VITEST_LINE.fullmatch(line)
        for item in vitest[1].split(" | ") if vitest else ():
            seen, (number, _, word) = True, item.partition(" ")
            word = "xfailed" if word == "expected fail" else SAME_AS.get(word, word)
            counts[word if word in counts else "skipped"] += int(number)
        word = NODE_LINE.fullmatch(line.strip())
        if word:
            node[word[1]] = int(word[2])               # the last block is the runner's own
        tap["skipped"] += bool(re.match(r"\s*1\.\.0 +# *skip", line, re.I))                    # a whole file left out
        plan = plan or bool(re.fullmatch(r"\s*1\.\.\d+( .*)?", line))
        test = TAP_LINE.fullmatch(line)
        if test:
            tap["skipped" if test[2] else "failed" if test[1] else "passed"] += 1
        for pattern, names in OTHER_SUMMARIES:
            hit = pattern.fullmatch(line)
            if not hit:
                continue
            seen = True
            for name, number in zip(names.split(), hit.groups() or ("1",)):
                if name == "all":
                    everything += int(number)
                else:
                    counts[name.replace("one:", "")] += int(number or 0)
            break
    if {"pass", "fail"} <= set(node):
        return [{**dict.fromkeys(COUNTED, 0), "passed": node["pass"], "failed": node["fail"] + node.get("cancelled", 0),
                 "skipped": node.get("skipped", 0) + node.get("todo", 0)}]
    if seen:
        counts["passed"] += max(0, everything - sum(counts.values()))
        return [counts]
    return [tap] if plan and any(tap.values()) else []


def runner_summaries(stdout: str, stderr: str = "", runner: str = "") -> list[dict]:
    """The counts in every line that only a test runner writes: pytest's and cargo's end with a time, jest's begin
    with "Tests:" (on standard error), unittest's come after "Ran N tests in". If the command is the runner itself, not
    a script that starts several, only its last word counts, and only where that runner writes (pytest on standard output,
    unittest on standard error): everything else was printed by a test."""
    found = []
    stdout, stderr = ("" if runner == "unittest" else stdout), ("" if runner == "pytest" else stderr)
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
    # Rust compiles an example marked no_run and says "ok" without running it.
    compiled = len(re.findall(r"^test .* - compile \.\.\. ok$", stdout, re.M)) if found else 0
    found += [{**dict.fromkeys(COUNTED, 0), "passed": -compiled, "skipped": compiled}] * bool(compiled)
    return found[-1:] if runner == "pytest" and found else unit[-1:] if runner == "unittest" and unit \
        else found + unit or other_summaries(stdout + "\n" + stderr, runner)


def test_counts(stdout: str, stderr: str = "", runner: str = ""):
    """What the test runners in this output counted, or None if none did (P6). A command may run several suites:
    every summary counts, so a clean run at the end cannot hide a failed one before it."""
    found = runner_summaries(stdout, stderr, runner)
    lines = [ln for ln in stdout.splitlines() if ln and HINT.search(ln)] if runner not in ("pytest", "unittest") else []
    # Any other runner: lines that are nothing but counts ("12 passed, 1 failed").
    found = found or [c for c in (counts_in(ln, exact=True) for ln in lines) if c]
    if found:
        counts = {k: sum(c[k] for c in found) for k in COUNTED}
    else:      # No line is exactly a summary: read the counts inside sentences. The last one says how many passed, and the
        found = [c for c in (counts_in(ln, exact=False) for ln in lines) if c]                     # worst one how many did not.
        if not found:
            return None
        counts = {**{k: max(c[k] for c in found) for k in COUNTED}, "passed": found[-1]["passed"]}
    if runner == "doctest":                           # it counts an example marked +SKIP as passed, but does not say "Trying" for it
        skipped = min(counts["passed"], max(0, counts["passed"] + counts["failed"] - len(re.findall(r"^Trying:$", stdout, re.M))))
        counts.update(passed=counts["passed"] - skipped, skipped=counts["skipped"] + skipped)
    return counts


def runner_of(claim: dict) -> str:
    return test_runner(words_of(claim["cmd"])) if claim.get("cmd") else ""


def new_failures(claim: dict, counts: dict, stdout: str) -> str:
    """P6: the failed tests the claim did not name as known, in words; "" if there are none. Names, not a number: one
    old failure repaired and one new one made would leave the number the same."""
    known = set(claim.get("expect_tests", {}).get("failed", []))
    if not counts["failed"] or not known:
        return f"{counts['failed']} failed" if counts["failed"] else ""
    # "FAILED name - reason", where a parameter in the name may hold " - " as well: the name ends where its brackets do.
    named, new = set(), []
    for line in re.findall(r"^FAILED (.+)$", ANSI.sub("", stdout), re.M):
        cuts = [line[:m.start()] for m in list(re.finditer(" - ", line))[:50]] + [line]
        names = [c for c in cuts if "[" not in c.split("::", 1)[-1] or c.endswith("]")] or [line]
        named.add(next((n for n in names if n in known), names[0]))
        new += [names[0]] * (not known & set(names))
    if new:
        return "failed, and not among the known failures: " + ", ".join(sorted(new)[:3])
    if re.search(r"^!+ (stopping after|xdist|Interrupted)", stdout, re.M):
        return "the run was stopped at a failure, so nobody can see what the other tests would have said"
    return "" if len(named) == counts["failed"] else f"{counts['failed']} failed, but the output names {len(named)} of them"


def count_problems(claim: dict, stdout: str, stderr: str) -> list[str]:
    """P6: what the test counts say against this claim. A claim that uses other evidence than expect_tests is held to
    the summary of a test runner too, if its output has one."""
    runner = runner_of(claim)
    if "expect_tests" not in claim:
        found = runner_summaries(stdout, stderr, runner)
        counts = {k: sum(c[k] for c in found) for k in COUNTED}
        silent = runner in ("pytest", "unittest", "node test", "go test", "ctest", "prove", "vitest", "jest", "mocha", "rspec") \
            and not runs_none(words_of(claim["cmd"]))
        if not found and silent:
            return [f"{runner} printed no counts that can be read, so nobody can see what was skipped"
                    + ("; add -v" if runner in ("go test", "prove") else "; state test results with expect_tests")]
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


def ends_in_crash(stderr: str) -> bool:
    """Is a traceback the very last thing on standard error? Then the program did not end well, whatever its exit code:
    something swallowed it. (One that was caught and written to a log has a line of the log in front of it.)"""
    before, _, last = stderr.rpartition(CRASH)
    head = before.rstrip("\n").rsplit("\n", 1)[-1]
    if not last or re.match(r"Exception ignored|.*\b(DEBUG|INFO|WARN(ING)?|ERROR|CRITICAL)\b", head[:500]):
        return False
    after = [ln for ln in last.split("\n")[1:] if ln.strip()]
    after = list(itertools.dropwhile(lambda ln: ln.startswith(" "), after))
    return len(after) == 1 and bool(re.match(r"[A-Za-z_][\w.]*(:|$)", after[0]))


def grade(claim: dict, returncode: int, stdout: str, stderr: str = "") -> tuple[str, str]:
    """Verdict and reason for one finished run: the real exit code AND the evidence, or it is not a pass."""
    problems = []
    want_exit = claim.get("expect_exit", 0)
    if returncode != want_exit:
        problems.append(f"exit {returncode} != {want_exit}")
    # A test runner prints the traceback of a failed test on standard output; for expect_tests the counts judge that.
    crash = CRASH in stderr or CRASH in stdout and "expect_tests" not in claim
    if crash and (returncode != 0 or ends_in_crash(stderr) and "expect_tests" not in claim):
        problems.append("the program crashed with an uncaught Python traceback; a crash is not evidence")
    try:
        problems += evidence_problems(claim, stdout, stderr)
    except PatternError as exc:
        return "UNVERIFIED", str(exc)
    return ("FAIL", "; ".join(problems)) if problems else ("PASS", "")


FRAME = re.compile(r'^[ \t]*File "([^"\n]+)", line \d+(?:, in (\S+))?', re.M)
NOT_LOADED = {"ImportError", "ModuleNotFoundError", "SyntaxError", "IndentationError", "TabError"}
NOT_BUILT = re.compile(r"^(Syntax|Reference)Error\b|Cannot find module|^\S+\.\w+:\d+:(\d+:)? (fatal )?error: |^error\[E\d+\]|"
                       r"could not compile", re.M)


KILLED = re.compile(r"Segmentation fault|Bus error|Floating point exception|Illegal instruction")
JS_FRAME = re.compile(r"^\s+at (?:.*\()?(?:file://)?([^()\n]+?):\d+:\d+\)?$", re.M)


def crashed_inside(claim: dict, code: int, stdout: str, stderr: str) -> str:
    """P7: the broken file itself crashed, in JavaScript or in a compiled language, or "". (For Python, see below.)"""
    name = claim["control"]["file"]
    if code in [-getattr(signal, s) for s in ("SIGSEGV", "SIGBUS", "SIGFPE", "SIGILL") if hasattr(signal, s)] or code and KILLED.search(stderr):
        return "the program was killed by a crash before any result was compared"
    if name.endswith((".js", ".mjs", ".cjs", ".ts", ".jsx", ".tsx")):
        first = JS_FRAME.search(stderr) or JS_FRAME.search(stdout)
        if first and ("/" + norm_path(first[1])).endswith("/" + norm_path(name)) and not re.search(r"^\S*AssertionError", stderr + stdout, re.M):
            return "the program crashed on the broken file before any result was compared"
    return ""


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
        return crashed_inside(claim, code, stdout, stderr)
    if code == claim.get("expect_exit", 0) or static_tool(words_of(claim["cmd"])):
        return ""                                     # it ran to its end; a traceback in its output is only text
    trace = stderr if CRASH in stderr else stdout
    if CRASH not in trace:
        return "the work could not be loaded or built" if NOT_BUILT.search(stderr) else crashed_inside(claim, code, stdout, stderr)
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
    brought = OWN_PYTHON & {program_name(w) for w in words[:first]}               # "uv run python" has a Python of its own
    if words[first] in ("python", "python3") and not brought:
        words[first] = sys.executable          # P11: "python" means the Python that is running this checker
    for i in {0} if brought else {0, first}:
        if "/" in words[i] or os.sep in words[i]:
            words[i] = str(Path(cwd, words[i]))
        if not (shutil.which(words[i], path=env.get("PATH")) or os.path.isfile(words[i])):
            return f"program not found: {words[i]}", None, "", ""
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
    # Without colours: they are for a reader's eyes, and would hide the words from every rule below.
    out, err = (ANSI.sub("", bytes(b).decode("utf-8", "replace")).replace("\r\n", "\n").replace("\r", "\n") for b in kept)
    return "ran", p.returncode, out, err


class ControlError(Exception):
    pass


def originals_of(root: Path) -> Path:
    """Where the original of a file broken on purpose is kept: outside the tree, so that no check can find it there,
    and in a place that the next run of the checker on this tree finds again."""
    place = hashlib.sha256(os.path.realpath(root).encode("utf-8", "surrogateescape")).hexdigest()[:20]
    return Path(tempfile.gettempdir(), f"done_check_originals_{place}")


def notice_of(root: Path) -> Path:
    """A second place, which says that a file of this tree is broken on purpose and holds its original (compressed, so
    that no search through the tree finds it). The temporary folder can be another one in the next run, or be emptied:
    this is in the checkout's own .git folder, or in the user's cache folder if there is no checkout."""
    own = git(root, "rev-parse", "--absolute-git-dir")
    if own:
        return Path(own.decode("utf-8", "surrogateescape").strip(), "done_check_originals")
    return Path(os.path.expanduser("~"), ".cache", originals_of(root).name)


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
    notice = notice_of(root)
    with contextlib.suppress(OSError):                   # a folder that cannot be written to has only the first place
        notice.mkdir(mode=0o700, parents=True)
    kept, last, broken = {}, {}, set()

    def write(name, content, same=False):
        """`same`: this version does what the original does, so nothing built from one is wrong for the other."""
        path = Path(root, name)
        for compiled in path.parent.glob(f"__pycache__/{path.stem}.*.pyc") if name.endswith(".py") else ():
            with contextlib.suppress(OSError):           # made from the version before this one, by a program that cleared its environment
                compiled.unlink()
        later = last[name] + 1 if name not in broken or name.endswith(".py") else (last[name] // 10**9 + 1) * 10**9    # for tools that compare seconds
        time.sleep(min(max(0, later - time.time_ns()) / 10**9, 2))
        last[name] = max(time.time_ns(), later)
        (broken.discard if same else broken.add)(name)
        with contextlib.suppress(FileNotFoundError):
            path.unlink()                                # never through a link, nor into another name of the same file
        if content is None:
            for folder in path.parents:                  # a folder that is only there for this file ("baselines/v2") goes with it
                if folder == Path(root) or Path(root) not in folder.parents:
                    break
                try:
                    folder.rmdir()
                except OSError:
                    break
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
            with contextlib.suppress(OSError):
                saved = keep / str(i)
                (notice / f"{i}.gz").write_bytes(gzip.compress(os.readlink(saved).encode() if saved.is_symlink() else saved.read_bytes()))
                with open(notice / "README.txt", "a", encoding="utf-8", errors="backslashreplace") as f:
                    f.write(f"{i}.gz (compressed) and {keep / str(i)} are the original of {Path(root, name)}\n")
            kept[name], last[name] = keep / str(i), os.lstat(Path(root, name)).st_mtime_ns
        yield write
    finally:
        for name, original in kept.items():
            if name in last:
                write(name, original, same=True)
        shutil.rmtree(keep, ignore_errors=True)
        shutil.rmtree(notice, ignore_errors=True)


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


def without_docstrings(tree) -> str:
    """A Python file as text that can be compared, without its documentation (and comments, which no tree has)."""
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and n.body and ast.get_docstring(n, False) is not None:
            n.body = n.body[1:]
    return ast.dump(tree)


# Programs that show or compare the text of a file. For source code that says what is written, not what it does.
READS_TEXT = {"grep", "egrep", "fgrep", "zgrep", "rg", "ag", "ack", "cat", "head", "tail", "sed", "gsed", "awk", "gawk", "mawk", "strings", "cut", "nl",
              "wc", "sort", "uniq", "tac", "less", "more", "bat", "diff", "cmp", "comm", "paste", "tr", "od", "xxd", "hexdump", "git"}


def edit_problem(control: dict, old: str, new: str, doctests: bool = False) -> str:
    """P7: why a run that ends early under this edit would not show that the claim depends on what the work computes; ""
    if it may. "from work import total; print('all correct')" goes red when total() cannot be imported."""
    if control["file"].endswith(".py"):
        before, after = python_tree(old), python_tree(new)
        if not before:
            return "this checker cannot read the file as Python, so it cannot tell a changed result from a file that no longer loads"
        if not after:
            return "the edit leaves a file that is not Python"
        else:
            if not doctests and without_docstrings(python_tree(old)) == without_docstrings(python_tree(new)):
                return "the edit changes only a comment or a docstring, nothing that the work does"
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


def needs_a_second(control: dict, text: str) -> str:
    """P7: why a red under the author's own edit is not enough, so that the claim also has to notice a break of the
    checker's; or "". In Python that is asked of any file with functions, because they can always be broken. Elsewhere only if the edit puts
    something that is no number, or is NaN, in the place of one: "9.7" replaced by "abc" stops whoever reads numbers."""
    old, new = control["find"], control["replace"]
    if control["file"].endswith(".py") and re.search(r"^[ \t]*(async[ \t]+)?def\b", text, re.M):
        return "a function that is broken in another way"
    if re.search(r"\bnan\b", new, re.I) and not re.search(r"\bnan\b", old, re.I):
        return "a value other than NaN, which is not even equal to itself"
    numbers = r"(?<![\w.])[-+]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?(?![\w.])"
    return "another number" if len(re.findall(numbers, new)) < len(re.findall(numbers, old)) else ""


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


def longer_lists(value):
    """The same JSON value with the last entry of every list given twice."""
    if isinstance(value, dict):
        return {k: longer_lists(v) for k, v in value.items()}
    return [longer_lists(v) for v in value + value[-1:]] if isinstance(value, list) else value


def functions_of(tree, inside: bool) -> list:
    """The functions of a file; with `inside` (tests of this command are in the same file) all but those tests: a test that
    does nothing passes."""
    kept = [f for c in ast.walk(tree) if inside and isinstance(c, ast.ClassDef) and (c.name.startswith("Test") or any(
        getattr(b, "attr", getattr(b, "id", "")) == "TestCase" for b in c.bases)) for f in ast.walk(c)]
    return [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not (
        inside and (n.name.startswith("test") or any(n is k for k in kept)))]


def own_breaks(name: str, text: str, inside: bool = False) -> list:
    """Breaks of the checker's own, as in planned_control: for a control that names a file and no edit, and
    where the author's edit shows too little. As far as possible the file can still be read, and says something else:
    Python functions do nothing, or give a number that nobody expects, or the values in them or outside them are other values;
    data has other numbers, other words, or an entry more. At last the file is emptied."""
    found, numbers = [], r"(?<![\w.])\d+(\.\d+)?(?=([eE][+-]?\d+)?(?![\w.]))"
    if name.endswith(".py") and python_tree(text):
        tree = python_tree(text)
        for value, how in ((None, "its functions do nothing and return None"), (987654321, "its functions only return 987654321")):
            tree = python_tree(text)
            for n in functions_of(tree, inside):        # what is written about them stays
                n.body = n.body[:ast.get_docstring(n, False) is not None] + [ast.Return(ast.Constant(None if n.name.startswith("__") else value))]
            found.append((ast.unparse(ast.fix_missing_locations(tree)) + "\n", how))
        tree = python_tree(text)
        for owner in [tree] + [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
            for n in owner.body:
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value:
                    n.value = _OtherValues().visit(n.value)
        found.append((ast.unparse(ast.fix_missing_locations(tree)) + "\n", "the values set in it replaced by others"))
        tree = python_tree(text)
        for n in functions_of(tree, inside):
            keep = ast.get_docstring(n, False) is not None
            n.body = n.body[:keep] + [_OtherValues().visit(s) for s in n.body[keep:] if not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))] \
                + [s for s in n.body[keep:] if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef))]
        found.append((ast.unparse(ast.fix_missing_locations(tree)) + "\n", "the values inside its functions replaced by others"))
        found = [f for f in found if ast.dump(python_tree(f[0])) != ast.dump(python_tree(text))]
    elif DATA_FILE.match(name) or COMMENT.get(name.rsplit(".", 1)[-1].lower()):
        # Not the exit code of a C program: another one would make any command red.
        exits = (r"\b(?:return|exit)\s*\(?\s*0\s*\)?\s*;|" if re.search(r"\bmain\s*\(", text) else r"(?!)|") + numbers
        found.append((re.sub(exits, lambda m: m[0] if m[0].endswith(";") else re.sub(r"\d", lambda d: str(int(d[0]) % 9 + 1), m[0]), text),
                      "every number in it replaced by another"))
        words = text.swapcase() if DATA_FILE.match(name) else text
        with contextlib.suppress(ValueError, RecursionError):
            if name.lower().endswith(".json"):
                words = json.dumps(other_words(json.loads(text)), indent=1, ensure_ascii=False)
        found.append((words, "every word in it replaced by another"))
        more = text
        if name.lower().endswith(".json"):
            with contextlib.suppress(ValueError, RecursionError):
                more = json.dumps(longer_lists(json.loads(text)), indent=1, ensure_ascii=False)
        elif re.search(r"\.(csv|tsv|txt|dat)$", name.lower()) and text.strip():
            more = text.rstrip("\n") + "\n" + text.rstrip("\n").rsplit("\n", 1)[-1] + "\n"
        found.append((more, "its last entry given twice"))
        found = [f for f in found if f[0] != text]
    code = not is_data(name) and not DOCUMENT.match(name)
    last = ("", f"{quoted(name)} emptied", "whatever needs something from an empty file goes red" * code)
    return [(new, f"{quoted(name)} emptied ({how})", "") for new, how in found] + [last]


def with_comment(name: str, text: str):
    """The same file with a line added that changes nothing, or None for data, where every byte may matter. A check
    that goes red at this looks at the file, not at what the file does (P7)."""
    ending = name.rsplit(".", 1)[-1].lower() if "." in posixpath.basename(name) else "md"
    if ending not in COMMENT:
        return None
    text += "" if text.endswith("\n") or not text else "\n"
    gap = "\n\n" if ending == "py" else "\n"            # as style checkers want it
    return text + (f"{gap}{COMMENT[ending]} A comment added by done_check; it changes nothing.\n" if COMMENT[ending] else "\n")


def planned_control(root: Path, claim: dict, ran: "Record | None" = None) -> tuple[list, bytes]:
    """The breaks to try for this claim's control, each as (the broken file, what was broken, why a run that ends early
    under it shows too little, or ""), and the file with a harmless line added, or None. `ran`: the tests of its first run."""
    control = claim["control"]
    path = Path(root, control["file"])
    inside = os.path.realpath(path).startswith(os.path.realpath(root) + os.sep)
    if not path.is_file() or path.is_symlink() or not inside:
        raise ControlError(f"{quoted(control['file'])} is not a regular file inside the claims folder")
    if path.stat().st_size > 20 * MAX_BYTES:
        raise ControlError(f"{control['file']} is too large to edit")
    raw, encoding = path.read_bytes(), "utf-8"
    try:
        text, encoding = python_text(raw) if control["file"].endswith(".py") else (raw.decode("utf-8"), encoding)
    except ValueError as exc:
        if b"\0" in raw or control["file"].endswith(".py"):
            if "find" in control:
                raise ControlError(f"{quoted(control['file'])} is not text: {exc}") from None
            return [(b"", f"{quoted(control['file'])} emptied", "whatever needs something from an empty file goes red" * is_source(control["file"]))], None
        text, encoding = raw.decode("latin-1"), "latin-1"               # every byte is a character in it, so nothing is lost
    words, module = words_of(claim["cmd"]), re.sub(r"\.\w+$", "", control["file"]).replace("/", ".")
    breaks = own_breaks(control["file"], text, module in (ran.files if ran else ()) or test_runner(words) == "unittest" and any(
        w == module or w.startswith(module + ".") for w in [w.replace("/", ".") for w in words]))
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
        plain = static_tool(words_of(claim["cmd"]), root)
        mine = (broken, describe(control), "" if plain else edit_problem(
            control, text, broken, "doctest" in " ".join(words_of(claim["cmd"]))))
        breaks = [mine] if plain else [mine, *breaks]
    harmless = with_comment(control["file"], text)

    def written(new):                                    # a Python file written anew has lost the line that names its encoding
        kept = not control["file"].endswith(".py") or new in (harmless, breaks[0][0] if "find" in control else None)
        return new.encode(encoding if kept else "utf-8", "backslashreplace")
    return [(written(new), what, why) for new, what, why in breaks], harmless and written(harmless)


def only_errors(record: "Record", stdout: str, stderr: str) -> bool:
    """P7: is this red only an error on the way (int("None") fails), and no comparison that came out wrong? A check that writes
    its own reference value and then reads it back stops at a value it cannot read, and accepts every one it can."""
    if record.read:
        said = [record.why[name] for name, kind in record.items() if kind == "failed"]
    else:
        said = [ln for text in (stdout, stderr) if CRASH in text for ln in [ln for ln in text.splitlines() if ln.strip()][-1:]]
    return bool(said) and all(re.match(r"[\w.]*(Error|Exception)\b", s) and not re.match(r"[\w.]*AssertionError\b", s) for s in said)


def loads(name: str, root: Path, env: dict, timeout: float, wrap=()) -> bool:
    """Can this file of the work be loaded by itself, as it is now? Asked for Python and JavaScript, about a break that
    turned a claim red without a crash to be seen: "try: import work ... except: print('failed')" goes red at any file
    that cannot be loaded, and says nothing about what the work does (P7)."""
    path = Path(root, name)
    if name.endswith(".py"):
        folder, module = path.parent, [] if path.name == "__init__.py" else [path.stem]
        while (folder / "__init__.py").is_file():
            folder, module = folder.parent, [folder.name, *module]
        words = ["python", "-c", "import importlib, sys; sys.path[:0] = [sys.argv[1]]; importlib.import_module(sys.argv[2])",
                 str(folder), ".".join(module)]
    else:
        words = ["node", "-e", "import(require('url').pathToFileURL(process.argv[1])).then(() => process.exit(0), () => process.exit(7))", str(path)]
    return run_program(words, root, env, min(timeout, 60), wrap)[1] == 0


def describe(control: dict) -> str:
    if "find" in control:
        return f"{control['find']!r} replaced by {control['replace']!r} in {quoted(control['file'])}"
    return f"{quoted(control['file'])} emptied"


# ---------------------------------------------------------------------------------------------------------------
# 4. What the runner knows and the author does not control: secrets, the commit, the baseline, the approvals.
# ---------------------------------------------------------------------------------------------------------------

# git tells hooks with these which repository it is working on, and they win over the folder a command names.
REPOSITORY_VARIABLES = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_PREFIX", "GIT_OBJECT_DIRECTORY", "GIT_NAMESPACE",
                        "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_SHALLOW_FILE", "GIT_GRAFT_FILE", "GIT_REPLACE_REF_BASE",
                        "GIT_INTERNAL_SUPER_PREFIX", "GIT_IMPLICIT_WORK_TREE", "GIT_CEILING_DIRECTORIES", "GIT_LITERAL_PATHSPECS",
                        "GIT_GLOB_PATHSPECS", "GIT_NOGLOB_PATHSPECS", "GIT_ICASE_PATHSPECS", "GIT_CONFIG", "GIT_QUARANTINE_PATH")


# Settings of the runner's own shell that change which tests a test runner or make runs, or what a failure means, without
# the command showing it (P6). They are not passed on, unless --pass-env names them.
UNSEEN_SETTINGS = re.compile(r"PYTEST_ADDOPTS|PYTEST_PLUGINS|G?N?U?MAKEFLAGS|MFLAGS|MAKEFILES|PYTHONINSPECT|(GTEST|CTEST|VITEST|JEST)_\w+|MOCHA_\w+")


def command_environment(pass_env=()) -> tuple[dict, dict]:
    """The environment commands get, and the secret values to scrub from all printed and stored output (P12). It is the
    same for every run of a claim: a command must not be able to tell the control run from the others by it (P7)."""
    secret = {k: v for k, v in os.environ.items() if SECRET_NAME.search(k) and not NOT_SECRET.fullmatch(k)}
    env = {k: v for k, v in os.environ.items() if k not in secret or k in pass_env}
    for name in REPOSITORY_VARIABLES:      # commands run in the folder of the claims, whatever repository we were called from
        env.pop(name, None)
    for name in [n for n in env if UNSEEN_SETTINGS.fullmatch(n) and n not in pass_env]:
        env.pop(name)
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
    env = {k: v for k, v in os.environ.items() if k not in REPOSITORY_VARIABLES}
    env.update({"GIT_NO_REPLACE_OBJECTS": "1"}, **({"GIT_INDEX_FILE": index} if index else {}))
    try:
        p = subprocess.run(["git", *GIT_PLAINLY, "-C", str(folder), *args], capture_output=True, timeout=120, env=env)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


# Settings of this machine or this checkout with which git would not look, or refuse to look because the folder belongs to
# another user (as it does in a container that a checkout is mounted into).
GIT_PLAINLY = ("--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.trustctime=true", "-c", "core.checkStat=default", "-c",
               "core.ignoreStat=false", "-c", "safe.directory=*")


def git_silent(folder) -> str:
    """P10: why git says nothing about a folder that is in a checkout, or "". It must not be taken for "not a checkout"."""
    if git_top(folder) or not any(os.path.lexists(place / ".git") for place in [Path(folder), *Path(folder).parents]):
        return ""
    try:
        said = subprocess.run(["git", *GIT_PLAINLY, "-C", str(folder), "status"], capture_output=True, timeout=120).stderr.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"git cannot be run ({exc})"
    # An empty folder named .git is no repository. One that has a history in it was one.
    real = any(os.path.isfile(place / ".git") or os.path.isdir(place / ".git/objects") for place in [Path(folder), *Path(folder).parents])
    return "" if "not a git repository (or any" in said and not real else f"git says: {' '.join(said.split())[:300]}"


def git_names(folder, *args) -> set:
    """The file names a git command lists with -z, or none."""
    return set((git(folder, *args) or b"").decode("utf-8", "replace").split("\0")) - {""}


def git_top(folder):
    top = git(folder, "rev-parse", "--show-toplevel")
    return top.decode("utf-8", "replace").strip() if top else None


def tree_state(root: Path):
    """(a sentence for the report, the checkout's top folder or None, paths in it that are untracked or ignored)."""
    top, head = git_top(root), git(root, "rev-parse", "--short=12", "HEAD")
    # What the settings of this machine or of the change would leave out is asked for in so many words.
    status = git(root, "status", "--porcelain", "--ignored", "-z", "--untracked-files=normal", "--ignore-submodules=none") if top else None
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
    # "assume-unchanged" and "skip-worktree" make git look away; an index of our own has no such marks.
    marked = {f[2:] for f in git_names(top, "ls-files", "-v", "-z") if f[0].islower() or f[0] == "S"}
    gone = absent(top)
    if head and any(os.path.lexists(os.path.join(top, f)) for f in marked):
        with tempfile.TemporaryDirectory(prefix="done_check_index_") as tmp:
            index = os.path.join(tmp, "index")
            git(top, "read-tree", "HEAD", index=index)
            changed += sum(os.path.lexists(os.path.join(top, f)) and git(
                top, "diff", "--no-ext-diff", "--name-only", "HEAD", "--", ":(literal)" + f, index=index) != b"" for f in marked)
    for folder in submodules(top):
        if os.path.lexists(os.path.join(top, folder, ".git")):
            inner = tree_state(Path(top, folder))[2]
            loose |= {posixpath.join(folder, f) for f in inner}
    commit = head.decode().strip() if head else "(no commit yet)"
    note = "working files match it" if not changed and not gone else f"{len(gone)} part(s) of it are not on this disk ({listed(gone, 3)})" if not changed else f"plus {changed} uncommitted change(s) or untracked file(s)"
    if ignored:
        note += f"; {ignored} git-ignored file(s) or folder(s) are also here (--committed grades without them)"
    return f"git commit {commit}, {note}", top, loose


def absent(top, tree=None) -> list[str]:
    """Parts of the commit that are not on this disk, without git calling that a change: a submodule that was never fetched,
    a file that a sparse checkout leaves out. `tree`: a copy of the commit to look in instead of the checkout (P10)."""
    if not top:
        return []
    there = tree or top
    empty = [f for f in submodules(top) if not os.path.isdir(os.path.join(there, f)) or not os.listdir(os.path.join(there, f))]
    left = [] if tree else [f[2:] for f in git_names(top, "ls-files", "-v", "-z") if f[0] in "Ss" and not os.path.lexists(os.path.join(top, f[2:]))]
    return sorted(empty) + sorted(left)


def absent_part(claim: dict, root: Path, top, gone: list[str]) -> str:
    """The first of these parts that this claim's command would use if it were here, or "": one that it names, one in a
    folder that it names, or any if a test runner looks for the tests itself."""
    words = words_of(claim["cmd"])
    base = os.path.realpath(top) if top else ""
    named = [os.path.relpath(os.path.realpath(os.path.join(root, n)), base).replace(os.sep, "/") for n in command_files(words)] if gone else []
    whole = test_runner(words) and not any(os.path.exists(os.path.join(root, n)) for n in command_files(words) if n != ".")
    return next((f for f in gone if whole or is_named(f, named) or any(n.startswith(f + "/") for n in named)), "")


SKIP_FOLDERS = {".git", "__pycache__", ".pytest_cache"}
INSTALLED_FOLDERS = {".venv", "venv", "site-packages", "node_modules", ".tox", ".nox", "target"}


def strays_in(top) -> set:
    """Files of this checkout that are not in any commit and could decide a check: untracked source and configuration, and
    ignored files that are named like a test. Not data, which tests often write themselves. (Outside folders of installed packages.)"""
    if not top:
        return set()
    inner = {posixpath.join(folder, f) for folder in submodules(top) if os.path.lexists(os.path.join(top, folder, ".git"))
             for f in strays_in(os.path.join(top, folder))}
    source = re.compile(r".*\.(py|pyi|sh|js|mjs|cjs|ts|jsx|tsx|c|cc|cpp|h|hpp|rs|go|java|kt|r|jl|rb|pl|lua|f90)$", re.I)
    ignored = {f for f in git_names(top, "ls-files", "-z", "-o", "-i", "--exclude-standard") if is_config(f)
               or TEST_FILE.match(posixpath.basename(f).lower())}
    found = {f for f in git_names(top, "ls-files", "-z", "-o", "--exclude-standard") if source.match(f) or is_config(f)}
    return inner | {f for f in found | ignored if not (SKIP_FOLDERS | INSTALLED_FOLDERS) & set(f.split("/")) and not f.endswith("claims_report.json")}


def leads_out(path: str, top: str) -> bool:
    """Is this an existing file that others do not get with the repository: outside it, itself or through a link? What
    every machine has under /usr, /dev and the like, and the Python in use, does not count."""
    real = os.path.realpath(path)
    if (real + os.sep).startswith("/dev/shm/"):
        return os.path.exists(real)
    common = ("/usr/", "/bin/", "/sbin/", "/lib", "/dev/", "/etc/", "/proc/", "/sys/", *(os.path.realpath(p) + os.sep for p in (sys.prefix, sys.base_prefix)))
    return os.path.exists(real) and real != top and not real.startswith((top.rstrip(os.sep) + os.sep, *common)) \
        and (os.path.isfile(real) or os.path.islink(path) or os.path.isdir(real) and not (top + os.sep).startswith(real.rstrip(os.sep) + os.sep)
             and real != os.path.realpath(tempfile.gettempdir()) and any(files for _, _, files in itertools.islice(os.walk(real), 1000)))


def outside_links(top) -> str:
    """The first committed link that leads to something on this machine outside the repository, or "" (P10)."""
    base = os.path.realpath(top)
    links = [e.split("\t", 1)[1] for e in git_names(top, "ls-files", "-s", "-z") if e.startswith("120000 ")] if git_top(top) \
        else [f for f in files_of(top) if os.path.islink(os.path.join(top, f))]
    return next((f for f in sorted(links) if leads_out(os.path.join(top, f), base)), "")


COMPILED = (b"\x7fELF", b"!<arch>", b"MZ", b"\xca\xfe\xba\xbe", b"\xcf\xfa\xed\xfe", b"\xce\xfa\xed\xfe", b"\0asm")
SOURCE_OF = CODE | {"pyx", "f", "for", "f03", "f08", "m", "mm", "s", "asm", "zig", "cu", "adb", "pas", "d", "nim", "hs", "ml"}


def compiled_files(top, files: list[str]) -> dict:
    """{a compiled file among these: the source files with its name}. Tools such as make use one that is not older than its
    source without asking whether it was made from it (P10)."""
    sources, found = {}, {}
    for f in files:
        stem, _, ending = posixpath.basename(f).rpartition(".")
        if ending.lower() in SOURCE_OF and stem:
            sources.setdefault(stem, []).append(f)
    for f in files if sources else ():
        stem = re.sub(r"\$.*", "", posixpath.basename(f).split(".")[0])
        made_from = sources.get(stem) or sources.get(re.sub("^lib", "", stem))
        path = os.path.join(top, f)
        if made_from and f not in made_from and os.path.isfile(path) and not os.path.islink(path):
            with contextlib.suppress(OSError), open(path, "rb") as opened:
                if opened.read(8).startswith(COMPILED):
                    found[f] = made_from
    return found


def not_committed(claim: dict, root: Path, top, loose: set, strays: set = frozenset()):
    """P10: a file that the claim names (in its command or control), as a path, as a module or by its folder, and that
    is untracked or git-ignored, or None."""
    if not top:
        return None
    words = words_of(claim["cmd"])
    names = [claim["control"]["file"]] if "control" in claim else []
    quoted = [n.value for n in ast.walk(python_tree(inline_python(words)) or ast.Module([], []))
              if isinstance(n, ast.Constant) and isinstance(n.value, str)]
    first = program_at(words)
    for i, word in enumerate(words + quoted):
        if i > first or "/" in word:          # a program without a folder is looked up on this machine
            names += [word, *word.split("=", 1)[1:], word.split("::")[0], *re.findall(r"[\w.\-/\\]+", word)]
    base = os.path.realpath(top)

    def inside(name):
        return os.path.relpath(os.path.realpath(os.path.join(root, name)), base).replace(os.sep, "/")

    def is_loose(rel):                                 # git names a folder in which nothing is committed only once
        return rel in loose or rel + "/" in loose or any(rel.startswith(d) for d in loose if d.endswith("/"))
    for name in dict.fromkeys(names):
        if "\0" in name or len(name) > 4000 or not name.strip("./\\") or not os.path.exists(os.path.join(root, name)):
            continue
        rel = inside(name)
        if is_loose(rel):
            return name
        if leads_out(os.path.join(root, name), base) and not PYTHON.match(program_name(name)):
            return name + ", which is outside the repository,"
    for name in command_files(words):                    # also "tools.check", which is tools/check.py or tools/check/__main__.py
        for file in (name + ".py", posixpath.join(name, "__main__.py"), posixpath.join(name, "__init__.py")):
            if is_loose(inside(file)) and os.path.isfile(os.path.join(root, file)):
                return file
    named = [inside(n) for n in command_files(words)]
    for stray in sorted(strays):
        if is_named(stray, named):
            return stray
    # Configuration that the program loads by itself: from the folder it starts in, those above, and those of the files it is given.
    program, folders = what_runs(words), {inside(".")} | {posixpath.dirname(n) for n in named} | set(named)
    above = {p.as_posix() for f in folders for p in [Path(f), *Path(f).parents]}
    own = next((pattern for names, pattern in LOADED_UNASKED if program in names), None)
    for stray in sorted(strays):
        if own and re.fullmatch(own, posixpath.basename(stray).lower()) and (posixpath.dirname(stray) or ".") in above:
            return stray
    # Tests found by the runner itself: the command names none of the files here.
    whole = test_runner(words) and not any(os.path.exists(os.path.join(root, n)) for n in command_files(words) if n != ".")
    return next((s for s in sorted(strays) if is_check_file(s) and (inside(".") == "." or s.startswith(inside(".") + "/"))), None) \
        if whole else None


LOADED_UNASKED = [(("pytest",), r"conftest\.py|\.?pytest\.(ini|toml)|tox\.ini|setup\.cfg|pyproject\.toml"), (("make", "gmake"), r"(gnu)?makefile"),
                  (("npm", "yarn", "pnpm", "npx", "node", "node test", "jest", "vitest", "mocha"), r"package\.json|\.npmrc|\.yarnrc.*|.*\.config\.\w+|\.mocharc.*|\.babelrc.*"),
                  (("cargo",), r"cargo\.toml|build\.rs|config\.toml"), (("ruff", "mypy", "flake8", "pylint", "black", "eslint", "tsc"), r".*\.(ini|toml|cfg|json|js)|\..*rc.*"),
                  (("just",), r"justfile"), (("tox", "nox"), r"tox\.\w+|noxfile\.py|pyproject\.toml|setup\.cfg"), (("ctest", "cmake"), r"cmakelists\.txt|ctest.*\.cmake")]


def fill_submodules(top, commit: str, tree: str, index: str) -> None:
    """Puts the submodules of this commit into a copy of it, each at the commit it is pinned to, as far as they were fetched."""
    for entry in git_names(top, "ls-tree", "-r", "-z", commit):
        mode, _, rest = entry.partition(" ")
        if mode == "160000":
            pinned, folder = rest.split()[1], rest.split("\t", 1)[1]
            source, copy = os.path.join(top, folder), os.path.join(tree, folder)
            if os.path.lexists(os.path.join(source, ".git")) and git(source, "read-tree", pinned, index=index + "_") is not None \
                    and git(source, "checkout-index", "--all", f"--prefix={copy}/", index=index + "_") is not None:
                os.unlink(index + "_")
                fill_submodules(source, pinned, copy, index + "_")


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
    fill_submodules(top, commit, tree, index)
    for folder, dirs, files in os.walk(tree):
        if ".pytest_cache" in dirs:                      # results of an earlier run, which pytest would hand to the tests
            shutil.rmtree(os.path.join(folder, ".pytest_cache"))
            dirs.remove(".pytest_cache")
        for name in files:
            path = os.path.join(folder, name)
            if name.endswith((".pyc", ".pyo")):
                os.unlink(path)
            elif not os.path.islink(path) and not is_source(name) and not text_of(path, 2) == "#!":
                os.utime(path, (946684800, 946684800))   # older than any program, so that build tools make every result again
    return Path(tree, os.path.relpath(os.path.realpath(root), os.path.realpath(top)))


def installed_from(top) -> list[str]:
    """Folders of this checkout that are on Python's search path because the project was installed in development mode
    ("pip install -e ."), as paths inside the checkout."""
    base, found = os.path.realpath(top), []

    def add(path):
        real = os.path.realpath(path)
        if os.path.isdir(real) and (real + os.sep).startswith(base + os.sep):
            found.append(os.path.relpath(real, base))
    program = shutil.which("pytest") or shutil.which("python3") or ""
    sites = {p for p in sys.path if p} | {site.getusersitepackages()} | {str(p) for p in Path(program).parent.parent.glob("lib/python3*/site-packages")}
    for place in [*sites, *filter(None, os.environ.get("PYTHONPATH", "").split(os.pathsep))]:
        add(place)
        for file in sorted(Path(place).glob("*.pth")) + sorted(Path(place).glob("*__editable__*.py")) if os.path.isdir(place) else ():
            text = text_of(file)
            for line in text.splitlines() if file.suffix == ".pth" else ():
                if line.strip() and not line.startswith(("import ", "import\t", "#")):
                    add(os.path.join(place, line.strip()))
            for path in re.findall(r"['\"](/[^'\"\n]+|[A-Za-z]:[^'\"\n]+)['\"]", text) if file.suffix == ".py" else ():
                add(os.path.dirname(path))
        for file in Path(place).glob("*.dist-info/direct_url.json"):
            url = re.search(r'"url":\s*"file://([^"]+)"', text_of(file))
            if url and re.search(r'"editable":\s*true', text_of(file)):
                add(url[1])
                add(url[1] + "/src")
    return list(dict.fromkeys(found))


WHERE = ("import importlib.metadata, importlib.util, json, sys\nfound = {}\nfor name in sys.argv[1:]:\n    try:\n        spec = importlib.util.find_spec(name)\n"
         "    except (ImportError, ValueError, AttributeError):\n        continue\n    if spec and spec.origin:\n        found[name] = spec.origin\nprint(json.dumps(found))")


def loaded_elsewhere(root: Path, top: str, checkout, env: dict, wrap=()) -> dict:
    """P10: {a module of this project: why Python would not load it from the tree that is graded}. Python is asked. An
    installed project may be loaded from the checkout instead of the copy of the commit, by a hook that comes before every
    search path (meson-python), or from an installed copy, which matters if it is not the same as the files here."""
    files, base, modules = [f for f in files_of(top) if f.endswith(".py")], os.path.realpath(top), {}
    packages = {posixpath.dirname(f) for f in files if posixpath.basename(f) == "__init__.py"}
    for f in files:
        folder, name = posixpath.split(f)
        if name == "__init__.py" and posixpath.dirname(folder) not in packages and folder and not is_check_file(f):
            modules.setdefault(posixpath.basename(folder), folder)
        elif folder in ("", "src") and name != "setup.py" and not is_check_file(f):
            modules.setdefault(name[:-3], f)
    asked = [m for m in modules if m.isidentifier()][:200]
    status, code, out, _ = run_program(["python", "-c", WHERE, *asked], root, env, 60, wrap) if asked else ("", 1, "", "")
    try:
        origins = json.loads(out.strip().splitlines()[-1]) if status == "ran" and code == 0 else {}
    except (ValueError, IndexError):
        return {}
    called = {re.sub(r"[-_.]+", "-", n).lower() for f in ("pyproject.toml", "setup.cfg", "setup.py") for n in re.findall(
        r"\bname\s*=\s*[\"']?([\w.-]+)", text_of(os.path.join(top, f)))}
    found = {}
    for name, origin in origins.items():
        real = os.path.realpath(origin)
        if real.startswith(base + os.sep):
            continue
        if checkout and real.startswith(os.path.realpath(checkout) + os.sep) and not INSTALLED_FOLDERS & set(Path(real).parts):
            found[name] = f"from the working files ({origin}), because the project is installed from them"
            continue
        installed = Path(real).parent if os.path.basename(real).startswith("__init__.") else Path(real)
        owners = {re.sub(r"[-_.]+", "-", d.name.split("-")[0]).lower() for d in installed.parent.glob("*.dist-info")
                  if any(line.startswith((name + "/", name + ".py,")) for line in text_of(d / "RECORD").splitlines())}
        if owners & (called | {name.replace("_", "-").lower()}):
            place = os.path.join(top, modules[name])
            ours = [f for f in files if f.startswith(modules[name] + "/") and not is_check_file(f)] if os.path.isdir(place) else [modules[name]]
            other = next((f for f in ours if text_of(os.path.join(top, f)) != text_of(
                installed / posixpath.relpath(f, modules[name]) if os.path.isdir(place) else installed)), "")
            if other:
                found[name] = f"from an installed copy ({installed}), in which {quoted(posixpath.basename(other))} is not the one here"
    return found


def search_copy(env: dict, installed: list[str], copy) -> dict:
    """The environment in which a project installed from the checkout is loaded from this copy of it instead."""
    folders = [os.path.normpath(os.path.join(copy, f)) for f in installed]
    return {**env, "PYTHONPATH": os.pathsep.join(filter(None, [*folders, env.get("PYTHONPATH")]))} if folders else env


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


def bytes_of(path, most: int = MAX_BYTES):
    """The first bytes of a regular file, or None. Opening whatever else can carry a name, a pipe or a link to an endless
    device, could take for ever, and what has a name can be replaced at any moment: so it is opened first, without waiting,
    and then looked at (P2)."""
    with contextlib.suppress(OSError, ValueError):
        opened = os.open(path, os.O_RDONLY | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0))
        with open(opened, "rb") as f:
            if stat.S_ISREG(os.fstat(opened).st_mode):
                return f.read(most)
    return None


def text_of(path, most: int = MAX_BYTES) -> str:
    """The text of a regular file, or "" if it cannot be read. Python is read in the encoding that Python would use."""
    raw = bytes_of(path, most) or b""
    if str(path).endswith(".py"):
        with contextlib.suppress(ValueError):
            return python_text(raw)[0]
    return raw.decode("utf-8", "replace")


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
            with contextlib.suppress(ValueError, TypeError, AttributeError):
                return words_of(a) == words_of(b)
        return a == b
    current = {str(c.get("id")): c for c in new_claims}
    changed, removed = {}, []
    for old in old_claims:
        new = current.get(old["id"])
        if new is None:
            removed.append(old)
            continue
        fields = [k for k in CHECK_FIELDS if not same(k, old.get(k), new.get(k))]
        # Who wrote it and who must review it hold until somebody else agrees to a change.
        # A name that nobody had given before is a change, too.
        fields += [k for k in ("author", "reviewer") if (old.get(k) or new.get(k)) and not (
            old.get(k) == new.get(k) or Person(str(old.get(k) or "")).among([Person(str(new.get(k) or ""))]))]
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
    data file by its name or that of a folder it is in ("baselines" for baselines/v1/m31.json)?"""
    *parents, name = path.split("/")
    if DOCUMENT.match(name):
        return name in words
    stem = name.lstrip(".").split(".")[0]
    if stem == "__init__" and parents:
        stem = parents[-1]
    names = [stem] + (parents if folders and is_data(name) else [])
    return any(part and part <= words for part in (set(re.findall(r"\w+", n)) for n in names))


FILE_NAME = re.compile(r"(?<![\w./-])[\w./-]+\.(?:py|sh|r|R|jl|js|json|csv|tsv|txt|ya?ml|toml|ini|cfg|npy|npz)\b")


def words_in(path: str, program: bool) -> set:
    """The words of a file that can name another file. In Python: what it imports, short pieces of quoted text, and
    imports and file names inside longer ones (not every variable and comment). In other languages, or if the Python
    cannot be parsed: every word. A document names nothing, and a data file only the files listed in it."""
    if not program and DOCUMENT.match(path):
        return set()
    text = text_of(path)
    if not program and is_data(path):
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
    """The names that a package's __init__.py takes from other modules for what a check uses of it: what it hands on, and
    what the functions and values defined there need themselves."""
    tree = python_tree(text_of(path)) or ast.Module([], [])
    used, before = set(seen), -1
    while len(used) != before:
        before = len(used)
        for n in tree.body:
            targets = {n.name} if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) else {
                t.id for t in ast.walk(n) if isinstance(t, ast.Name) and isinstance(t.ctx, ast.Store)}
            if targets & used:
                used |= {t.id for t in ast.walk(n) if isinstance(t, ast.Name)}
    found = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            names = [a.name for a in n.names if a.name == "*" or (a.asname or a.name) in used]
            found |= {(n.module or "").split(".")[-1], *names} - {"", "*"} if names else set()
        elif isinstance(n, ast.Import):
            found |= {a.name.split(".")[-1] for a in n.names if (a.asname or a.name.split(".")[0]) in used}
    return found


def pytest_section(text: str, whole: bool = False) -> str:
    """The part of a settings file that is about pytest."""
    sections = re.split(r"^[ \t]*\[(?=[\w.:]+\])", text, flags=re.M)
    return "\n".join(s.split("]", 1)[1] for s in sections if "]" in s and (whole or "pytest" in s.split("]", 1)[0]))


def pytest_options(text: str) -> dict:
    """{name: value} for these settings; a value may go on over the next, indented lines."""
    settings, name = {}, ""
    for line in text.splitlines():
        start = re.match(r"[ \t]*(\w+)[ \t]*=[ \t]*(.*)", line)
        if start:
            name = start[1]
            settings[name] = start[2]
        elif name and line.strip():
            settings[name] += "\n" + line
    return settings


def pytest_settings(old_root, old_files: list[str]) -> tuple[set, list[str], list[str]]:
    """(names in pytest's own settings that can load something, the patterns that make a file a test file, the folders
    that pytest adds to Python's search path)."""
    settings = pytest_options("\n".join(
        pytest_section(text_of(os.path.join(old_root, f))) for f in old_files if posixpath.basename(f).lower() in (
            "pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "pyproject.toml")))
    loads = " ".join(v for k, v in settings.items() if k in ("addopts", "testpaths", "python_files", "required_plugins", "usefixtures"))
    return names_in(loads), re.findall(r"[\w*?.\[\]/-]+", settings.get("python_files", "")), \
        [norm_path(p) for p in re.findall(r"[\w./-]+", settings.get("pythonpath", ""))]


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
    if PYTHON.match(program_name(words[program_at(words)])) or test_runner(words) == "pytest":
        set_names, patterns, _ = pytest_settings(old_root, old_files)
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


def stands_in(name: str, old_files: set, root, script_folders: set, installed: set, typed: bool = False) -> bool:
    """P9: would Python load this new file instead of something it loaded before: an installed module ("iniconfig.py",
    which pytest imports), or a module of the project ("tests/test_a/__init__.py" goes before "tests/test_a.py")? A
    package can be a link to a folder, and a module a compiled file alone. `typed`: a type checker reads x.pyi before x.py."""
    folder, base = posixpath.split(name)
    linked = os.path.islink(os.path.join(root, name)) and os.path.isdir(os.path.join(root, name))
    if name in script_folders and not linked:             # PYTHONPATH may name an archive
        return True
    if not linked and not base.endswith((".py", ".so", ".pyd", ".pyc", *[".pyi"] * typed)):
        return False
    if base.startswith("__init__.") and folder:
        folder, base = posixpath.split(folder)
    module = base.split(".")[0]
    if posixpath.join(folder, module + ".py") in old_files and not name.endswith("/" + module + ".py"):
        return True
    # Python searches the current folder, those of scripts and of tests, and often "src".
    top_level = folder in script_folders | {"", "src"} or any(posixpath.dirname(f) == folder and is_check_file(f) for f in old_files)
    return top_level and module in installed


def inner_tests(path: str, own_tests: bool = False) -> set:
    """Tests that live inside a source file: documented examples (">>> f(2)" and what it prints) with the function they
    are written about, Rust's with everything that switches code on or off, and, if `own_tests`, functions named test*."""
    text = text_of(path)
    if path.endswith(".rs"):
        examples = re.findall(r"((?:^[ \t]*//[/!].*\n)+)", text, re.M)
        tests = re.search(r"^(?:[ \t]*#!?\[.*\n)*[ \t]*#\[(?:cfg\(test\)|test)\][\s\S]*", text, re.M)
        return {e for e in examples if "```" in e} | ({tests[0]} if tests else set()) \
            | {ln.strip() for ln in re.findall(r"^[ \t]*(?:#!?\[cfg.*|(?:pub(?:\([^)\n]*\))?[ \t]+)?mod[ \t]+\w+[ \t]*;)", text, re.M)}

    def examples_in(quoted):
        return {re.sub(r"[ \t]+", " ", e.strip()) for e in re.findall(r"^[ \t]*>>> .*\n?(?:[ \t]*(?!>>>)\S.*\n?)*", quoted, re.M)}
    tree = python_tree(text) if path.endswith(".py") else None
    if not tree:
        return examples_in(text)
    found = set()

    def visit(node, place):
        for n in ast.iter_child_nodes(node):
            here = f"{place}.{getattr(n, 'name', type(n).__name__)}"
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                found.update(f"{here} {e}" for e in examples_in(ast.get_docstring(n) or ""))
                if own_tests and n.name.lower().startswith("test"):
                    found.add(f"{here} {ast.dump(n)}")
            if own_tests and isinstance(n, (ast.Assign, ast.Delete)) and re.search(r"__test__|\btest", ast.unparse(n)):
                found.add(f"{here} {ast.dump(n)}")
            if isinstance(n, ast.stmt):
                visit(n, here)
    found.update(examples_in(ast.get_docstring(tree) or ""))
    visit(tree, "")
    return found


CHANGES = {"update", "append", "extend", "insert", "pop", "popitem", "clear", "setdefault", "remove", "discard", "add", "sort", "reverse", "__setitem__",
           "__delitem__", "setattr", "patch", "fill", "put", "itemset"}         # methods that change what they belong to
COMPARES = {"__eq__", "__ne__", "__lt__", "__le__", "__gt__", "__ge__"}
# Variables that test runners set, by which work can tell that it is being tested.
SEEN_IN_TESTS = re.compile(r"\b(PYTEST_(?:CURRENT_TEST|VERSION|XDIST\w*)|JEST_WORKER_ID|VITEST\w*|NODE_TEST_CONTEXT|MOCHA_\w+|CTEST_\w+|RUST_TEST\w*|TOX_ENV_\w+)\b")


def says_yes(tree) -> set:
    """Comparisons defined here that do not look at both sides: such a value is equal to whatever a test expects."""
    found = set()
    for owner in [n for n in ast.walk(tree) if isinstance(n, ast.ClassDef)]:
        for n in owner.body:
            named = [t.id for t in n.targets if isinstance(t, ast.Name)] if isinstance(n, ast.Assign) else []
            code = n if isinstance(n, ast.FunctionDef) else n.value if named and isinstance(n.value, ast.Lambda) else None
            name = n.name if isinstance(n, ast.FunctionDef) else next(iter(named), "")
            if name not in COMPARES or code is None:
                continue
            asks_none = {id(x) for c in ast.walk(code) if isinstance(c, ast.Compare) and all(isinstance(o, (ast.Is, ast.IsNot)) for o in c.ops) for x in ast.walk(c)}
            used = {x.id for x in ast.walk(code) if isinstance(x, ast.Name) and id(x) not in asks_none}
            if not {a.arg for a in code.args.args} <= used:
                found.add(f"{owner.name}.{name}, which does not look at both sides")
    return found


def only_values(old: str, new: str) -> bool:
    """Do two versions of a Python file differ only in the values that are set outside its functions?"""
    def rest(text):
        tree = python_tree(text)
        for owner in [n for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.ClassDef))] if tree else ():
            for n in owner.body:
                if isinstance(n, (ast.Assign, ast.AnnAssign)) and n.value:
                    n.value = ast.Constant(None)
        return without_docstrings(tree) if tree else text
    return rest(old) == rest(new)


TEST_TOOLS = {"pytest", "_pytest", "unittest", "pluggy", "nose", "doctest"}


def rewires(text: str) -> set:
    """What this Python changes in other modules when it runs ("pytest.approx = ..."), and the test tools it reaches for.
    A file of the work that does so can loosen a check without touching it."""
    tree, found, comes_from = python_tree(text), set(), {}
    nodes = list(ast.walk(tree)) if tree else []
    for n in nodes:
        if isinstance(n, ast.Import):
            comes_from.update({a.asname or a.name.split(".")[0]: a.name if a.asname else a.name.split(".")[0] for a in n.names})
        elif isinstance(n, ast.ImportFrom):
            comes_from.update({a.asname or a.name: f"{n.module or ''}.{a.name}" for a in n.names})
    for n in nodes:                                          # "limits = checks.LIMITS": another name for the same thing
        if isinstance(n, ast.Assign) and isinstance(n.value, (ast.Attribute, ast.Subscript)):
            parts, t = [], n.value
            while isinstance(t, (ast.Attribute, ast.Subscript)):
                parts, t = [getattr(t, "attr", "")] + parts, t.value
            if isinstance(t, ast.Name) and t.id in comes_from:
                comes_from.update({x.id: ".".join([comes_from[t.id], *filter(None, parts)]) for x in n.targets if isinstance(x, ast.Name)})
    for n in nodes:
        said = n.value if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) < 100 else ""
        targets = [t for t in ast.walk(n) if isinstance(t, (ast.Attribute, ast.Subscript)) and isinstance(t.ctx, (ast.Store, ast.Del))] \
            if isinstance(n, ast.stmt) and not hasattr(n, "body") else []
        if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) in ("setattr", "delattr", "__setattr__") and n.args:
            targets.append(n.args[0])
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in CHANGES:
            targets.append(n.func.value)
        for t in targets:
            first = getattr(t, "attr", "")
            while isinstance(t, (ast.Attribute, ast.Subscript)):
                first, t = getattr(t, "attr", ""), t.value
            if isinstance(t, ast.Name) and t.id in comes_from:
                found.add(f"{comes_from[t.id]}.{first}".strip("."))
        if said.split(".")[0] in TEST_TOOLS:
            found.add(said)
    return found | (says_yes(tree) if tree else set()) | {m for m in comes_from.values() if m.split(".")[0] in TEST_TOOLS}


def search_path_of(claim: dict, sub: str = "") -> set:
    """The folders that this command itself puts on Python's search path (PYTHONPATH=lib)."""
    given = [w.split("=", 1)[1] for w in words_of(claim["cmd"]) if w.startswith("PYTHONPATH=")]
    given += re.findall(r"pythonpath\s*=\s*([^\0]+)", "\0".join(words_of(claim["cmd"])))
    return {norm_path(posixpath.join(sub, p)).replace("./", "") for g in given for p in re.split(r"[:;\s]+", g) if p}


BUILD_TOOLS = {"make", "gmake", "ninja", "snakemake", "just", "cmake", "ctest", "doit", "scons", "meson", "dvc", "nextflow", "redo", "tup"}


def values_of_the_check(work: str, part: set, old_root, old_files: list[str], root, named: list[str]) -> bool:
    """P9: is the file that a claim gives as its control rather the measure than the work? Only values in it were edited (a
    tolerance, a file of expected numbers), and a script or test that reads it also uses another file of the project."""
    before, after = (text_of(os.path.join(tree, work)) for tree in (old_root, root))
    if not (is_data(work) or work.endswith(".py") and only_values(before, after)):
        return False
    others = [f for f in old_files if f.endswith(".py") and f != work and not is_check_file(f) and posixpath.basename(f) != "__init__.py" and not is_named(f, named)]
    for f in part:
        if (is_check_file(f) or is_named(f, named)) and not is_config(f):
            words = words_in(os.path.join(old_root, f), program=False)
            if mentioned(work, words) and any(mentioned(o, words) for o in others):
                return True
    return False


def weakened_checks(claim: dict, edited: set, old_root, old_files: list[str], root=None, sub: str = "", installed=frozenset(),
                    compiled=None) -> list[str]:
    """P9: the edits since the previous tree that may have loosened this claim's check, and so need approval: to
    tests and test configuration anywhere, and to anything else the check is made of. An added file counts if it is
    test configuration, or would be loaded instead of something the check loads. So do a file of the work that changes
    other modules, and a compiled file that may not match its source. (Other new files: see added_tests.)"""
    part, seen = read_by_check(claim, old_root, old_files, sub)
    words = words_of(claim["cmd"])
    named, found, was = [norm_path(posixpath.join(sub, n)) for n in command_files(words)], [], set(old_files)
    work = norm_path(posixpath.join(sub, claim["control"]["file"])) if "control" in claim else ""
    runner, settings = test_runner(words), pytest_settings(old_root, old_files)
    static, builds = static_tool(words, root), what_runs(words) in BUILD_TOOLS
    if work in edited and work in was and root and values_of_the_check(work, part, old_root, old_files, root, named):
        found.append(f"{work} (the claim's own control: only values in it were edited, and what checks another file of the work reads them)")
    scripts = {posixpath.dirname(n) for n in named if n.endswith(".py")} | {sub} | search_path_of(claim, sub)
    scripts |= {"" if p == "." else p for p in settings[2]} if runner == "pytest" else set()
    in_source = "cargo" in map(program_name, words) or "doctest" in " ".join(words) or runner == "pytest" and "doctest" in " ".join(settings[0])
    for f in edited:
        new = f.endswith(" (new)")
        f = f[:-6] if new else f
        if new:
            hit = is_config(f) or mentioned(f, seen, folders=False)
            if hit and root and posixpath.basename(f).lower() == "entry_points.txt":
                hit = "pytest11" in text_of(os.path.join(root, f))
            hit = hit or bool(root) and stands_in(f, was, root, scripts, installed, static)
        else:
            hit = is_check_file(f) or bool(is_named(f, named)) or f in part
            if not hit and root and (in_source or runner == "pytest") and not (f.endswith(".py") and not in_source and not inner_tests(
                    os.path.join(old_root, f), True)):
                before, after = (inner_tests(os.path.join(tree, f), runner == "pytest") for tree in (old_root, root))
                gone = before - after if in_source else {t for t in before - after if ">>>" not in t}
                if gone or f.endswith(".rs") and in_source and any("cfg" in t for t in after - before):
                    hit, f = True, f + " (the tests inside it)"
        hit = hit or static and posixpath.basename(f) in (".gitignore", ".ignore", ".prettierignore", ".dockerignore")      # files it does not look at
        if not hit and root and is_source(f):
            knows = [set(SEEN_IN_TESTS.findall(text_of(os.path.join(tree, f)))) for tree in (root, old_root)]
            if knows[0] - (set() if new else knows[1]):
                hit, f = True, f"{f} (it asks whether it is being tested: {', '.join(sorted(knows[0])[:3])})"
        if not hit and root and f.endswith(".py") and not is_check_file(f):
            changes = rewires(text_of(os.path.join(root, f))) - (set() if new else rewires(text_of(os.path.join(old_root, f))))
            changes = sorted(c for c in changes if " " in c or c.split(".")[0] in TEST_TOOLS | {"builtins", "sys", "math", "operator"} or set(c.split(".")) & seen
                             and c.split(".")[-1] not in ("rcParams", "environ"))
            if changes:
                hit, f = True, f"{f} (it reaches into {', '.join(changes[:3])})"
        if hit:
            found.append(f + " (new)" * new)
    if builds and root:                                  # results that make takes for new, beside the source they were made from
        stems = {posixpath.basename(f).split(".")[0]: f for f in edited if is_source(f)}
        found += [f"{f} (a result; it may not match {stems[posixpath.basename(f).split('.')[0]]})" for f in files_of(root) if is_data(f)
                  and posixpath.basename(f).split(".")[0] in stems and f not in found and f != work]
    for f, sources in (compiled or {}).items():
        if f in edited or f + " (new)" in edited or (set(sources) & edited) - {work}:
            found.append(f"{f} (compiled; it may not match {sources[0]})")
    return sorted(set(found))


def added_tests(claim: dict, edited: set, root=None, sub: str = "", old_root=None, old_files: list[str] = ()) -> list[str]:
    """P9: new files that a claim's old command may pick up beside the old ones: tests, any file that pytest loads while it
    looks for tests, and data next to the data a check reads (the newest reference may be the one it compares with). They
    can loosen or stop the old checks, so the claim also has to pass without them."""
    words, found = words_of(claim["cmd"]), []
    named = [norm_path(posixpath.join(sub, n)) for n in command_files(words)]
    new = sorted(f[:-6] for f in edited if f.endswith(" (new)"))
    settings = pytest_settings(old_root, old_files) if old_root else (set(), [], [])
    patterns = settings[1] + re.findall(r"[\w*?.\[\]/-]+", " ".join(re.findall(r"python_files\s*=\s*([^\0]*)", "\0".join(words))))
    loads_all = test_runner(words) == "pytest" and "doctest" in " ".join([*words, *settings[0]])
    part = read_by_check(claim, old_root, list(old_files), sub)[0] if old_root else set()
    data, seen = set(), read_by_check(claim, old_root, list(old_files), sub)[1] if old_root else set()
    for f in (f for f in part if is_data(f) and "/" in f):                 # its folder, or the highest one that the check names
        folders = [p.as_posix() for p in reversed(Path(f).parents) if p.name]
        data.add(next((p for p in folders if set(re.findall(r"\w+", posixpath.basename(p))) <= seen), posixpath.dirname(f)))
    # What the work itself imports has to stay.
    needed = set()
    for f in edited if root else ():
        f = f[:-6] if f.endswith(" (new)") else f
        if f.endswith(".py") and not is_check_file(f):
            needed |= {w for w in words_in(os.path.join(root, f), program=False) if w != posixpath.basename(f)[:-3]}
    for f in new:
        test = is_check_file(f) and not is_config(f)
        if not test and root and test_runner(words) and f.endswith(".py") and is_named(f, named):      # under another name
            test = bool(re.search(r"^[ \t]*(def|class) [Tt]est", text_of(os.path.join(root, f)), re.M))
        if not test and test_runner(words) == "pytest" and f.endswith(".py") and not mentioned(f, needed):
            test = loads_all or any(fnmatch.fnmatch(posixpath.basename(f), p) for p in patterns)
        found += [f] * (test or is_data(f) and any(f.startswith(d + "/") for d in data))
    return found


REVIEW_ALL = "review is required for every claim"


def independent(approvers: list, authors: list) -> list:
    """The approvers whose word counts: nobody who made the change."""
    return [who for who in approvers if not who.among(authors)]


def review_problem(claim: dict, why: str, approvers: list, authors: list = (), everything: bool = False, unsaid: bool = False) -> str:
    """P8: empty if no review is needed or the runner has confirmed one; otherwise the sentence to print. `authors` are
    those that count as the author besides the one in the claim: the previous claim's, and those the runner names.
    `everything`: review is required for every claim, so also for this one, changed or not. `unsaid`: the previous claim
    named no author and this change adds one, so that name is only what the change says."""
    known = authors or [] if unsaid else [*authors, *people(claim.get("author"))]
    authors = [*authors, *people(claim.get("author"))]
    others = independent(approvers, authors)
    if not all(who.among(others) for who in people(claim.get("reviewer"))):
        return (f"names reviewer {claim['reviewer']!r}, but whoever runs this check has not confirmed that review "
                "(--approved-by)")
    why = why or REVIEW_ALL * everything
    if why and not others:
        return f"{why}; needs approval by someone other than its author (--approved-by)"
    if everything and not known:
        return (f"{REVIEW_ALL}, by someone other than its author, and nobody says who that is (add \"author\" to a new claim, or run "
                "with --author)")
    return ""


# ---------------------------------------------------------------------------------------------------------------
# 5. One claim, start to finish.
# ---------------------------------------------------------------------------------------------------------------

def tail(text: str, secret: dict) -> str:
    return "\n".join([ln for ln in scrub(text, secret).splitlines() if ln.strip()][-4:])[-800:]          # first withheld, then cut


class Record(dict):
    """{test: "failed" or "skipped" or "xfailed" or ""} from the record that pytest writes with --junitxml. `why`: the first
    line of what each failure said, without its numbers. `read`: there was a record. `files`: the modules a test ran from."""

    def __init__(self, path: str = ""):
        super().__init__()
        self.why, self.read, self.files = {}, False, set()
        raw = bytes_of(path, 20 * MAX_BYTES) if path else None
        if not raw or b"<!ENTITY" in raw or b"<!DOCTYPE" in raw:
            return
        with contextlib.suppress(xml.etree.ElementTree.ParseError, ValueError):
            for case in xml.etree.ElementTree.fromstring(raw).iter("testcase"):
                bad = [e for e in case if e.tag in ("failure", "error", "skipped")]
                kinds = ["xfailed" if "xfail" in (e.get("type") or "") else {"error": "failed", "failure": "failed"}.get(e.tag, e.tag) for e in bad]
                place = case.get("classname") or ""
                name = re.sub(r"0x[0-9a-fA-F]{6,}", "0x", place + "::" + (case.get("name") or ""))
                self[name] = kinds[0] if kinds else self.get(name, "")
                self.why[name] = re.sub(r"\d+", "#", (bad[0].get("message") or "").split("\n")[0])[:300] if bad else ""
                parts = (place or case.get("name") or "").split(".")
                self.files |= {".".join(parts[:k]) for k in range(1, len(parts) + 1)}
            self.read = True

    def number(self, kind: str) -> int:
        return sum(k == kind for k in self.values())


def as_recorded(test: str) -> str:
    """The name of a test as pytest prints it ("tests/test_a.py::T::test_x[1]") in the form of its record."""
    path, bracket, rest = test.partition("[")
    names = path.split("::")
    names[0] = re.sub(r"\.py$", "", names[0].replace("/", "."))
    names[-1] += bracket + rest
    return re.sub(r"0x[0-9a-fA-F]{6,}", "0x", ".".join(names[:-1]) + "::" + names[-1])


def record_problems(claim: dict, record: Record, stdout: str) -> list[str]:
    """P6: where pytest's own record of a run says something else than what the run printed. Anything that runs with the
    tests can print a summary, or the line "FAILED tests/test_old.py::test_old"."""
    want, counts = claim.get("expect_tests", {}), test_counts(stdout, "", "pytest") or dict.fromkeys(COUNTED, 0)
    failed, skipped = record.number("failed"), record.number("skipped") + record.number("xfailed")
    if failed > counts["failed"] + counts["error"]:
        return [f"pytest's record has {failed} failed test(s), and what was printed says {counts['failed'] + counts['error']}"]
    if skipped > sum(counts[k] for k in ("skipped", "xfailed")):
        return [f"pytest's record has {skipped} skipped or expected failure(s), more than what was printed says"]
    if record.number("") < want.get("passed", 0):
        return [f"pytest's record has {record.number('')} passed test(s), the claim needs at least {want['passed']}"]
    known = set(map(as_recorded, want.get("failed", [])))
    new = sorted(n for n, kind in record.items() if kind == "failed" and n not in known) if known else []
    return ["failed by pytest's record, and not among the known failures: " + ", ".join(new[:3])] if new else []


def without_a_test(claim: dict, root: Path, record: Record) -> list[str]:
    """P6: test files in the folders this command runs from which no test ran, whatever kept them out: a setting, a list in
    a conftest.py, another pattern of names. For the reader of the line."""
    words = words_of(claim["cmd"])
    given = [norm_path(w) for w in words[program_at(words) + 1:] if not w.startswith("-") and os.path.exists(os.path.join(root, w.split("::")[0]))]
    folders = [g for g in given if os.path.isdir(os.path.join(root, g))] or ["."] * (not given)
    if not record.read or any("::" in w for w in words) or any(re.match(r"-[a-zA-Z]*[km]$|--deselect", w) for w in words[words.index("pytest") + 1 if "pytest" in words else 1:]):
        return []
    found = []
    for folder in folders:
        for f in files_of(os.path.join(root, folder)):
            path = norm_path(posixpath.join(folder, f))
            if re.match(r"(test_.*|.*_test)\.py$", posixpath.basename(f)) and not INSTALLED_FOLDERS & set(path.split("/")):
                name = path[:-3].replace("/", ".").lstrip(".")
                if not any(r == name or r.endswith("." + name) for r in record.files) and re.search(
                        r"^[ \t]*(async )?(def test|class Test)", text_of(os.path.join(root, path)), re.M):
                    found.append(path)
    return sorted(set(found))


class Swept:
    """P7: every run of a claim starts with the files that were there before the first one. Whatever a run leaves behind, a
    reference to compare with next time or a compiled file, is put aside before the next, and so are the results that
    pytest and Python keep of earlier runs. In the end the folder gets back what it would otherwise miss."""
    KEEPS = re.compile(r"(^|/)(target/([\w-]+/)?(debug|release|doc|tmp)/|target/(\.rustc_info\.json|CACHEDIR\.TAG)|\.mypy_cache/|\.ruff_cache/)")    # building all again takes too long
    CACHES = ("__pycache__", ".pytest_cache")
    OTHERS = {".git", ".venv", "venv", "site-packages", "node_modules", ".tox", ".nox"}

    def __init__(self, folder, copy=False, leave=()):
        """`copy`: this is a copy of the commit, in which a file that a run changed or deleted is put back as well. (In the
        working files that ends the run instead: see Watched.) `leave`: the files that the control changes."""
        self.folder, self.aside, self.box = str(folder), [], tempfile.mkdtemp(prefix="done_check_aside_")
        self.known, self.folders = set(self.files(True)), {f for f, _, _ in self.walk()}
        self.leave, self.saved = {os.path.realpath(f) for f in leave}, os.path.join(self.box, "tree") if copy else ""
        if copy:
            shutil.copytree(self.folder, self.saved, symlinks=True, ignore=shutil.ignore_patterns(".git"), ignore_dangling_symlinks=True)
            self.looks = {f: self.look(f) for f in self.known}

    @staticmethod
    def look(path):
        with contextlib.suppress(OSError):
            s = os.lstat(path)
            return s.st_ino, s.st_size, s.st_mode, s.st_mtime_ns, s.st_ctime_ns     # (a program can choose all but the last)
        return None

    def walk(self):
        for folder, dirs, files in os.walk(self.folder):
            dirs[:] = [d for d in dirs if d not in self.OTHERS and not os.path.isfile(os.path.join(folder, d, "pyvenv.cfg"))]
            yield folder, dirs, files

    def put_aside(self, path: str):
        saved = os.path.join(self.box, str(len(self.aside)))
        with contextlib.suppress(OSError):
            shutil.move(path, saved)
            self.aside.append((path, saved))

    def files(self, first=False):
        for folder, dirs, files in self.walk():
            for d in [d for d in dirs if d in self.CACHES]:
                dirs.remove(d)
                if first:
                    self.put_aside(os.path.join(folder, d))
                else:
                    shutil.rmtree(os.path.join(folder, d), ignore_errors=True)
            yield from (os.path.join(folder, f) for f in files + [d for d in dirs if os.path.islink(os.path.join(folder, d))])

    def sweep(self):
        for path in self.looks if self.saved else ():
            if self.look(path) != self.looks[path] and os.path.realpath(path) not in self.leave:
                with contextlib.suppress(OSError):
                    os.unlink(path)
                with contextlib.suppress(OSError):
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    shutil.copy2(os.path.join(self.saved, os.path.relpath(path, self.folder)), path, follow_symlinks=False)
                self.looks[path] = self.look(path)
        done = {path for path, _ in self.aside}
        for path in [f for f in self.files() if f not in self.known]:
            if self.KEEPS.search(os.path.relpath(path, self.folder).replace(os.sep, "/")) or os.path.basename(path) == "claims_report.json":
                continue
            if path in done:
                with contextlib.suppress(OSError):
                    os.unlink(path)
            else:
                self.put_aside(path)
        for folder in sorted((f for f, _, _ in self.walk() if f not in self.folders), reverse=True):
            with contextlib.suppress(OSError):
                os.rmdir(folder)

    def back(self):
        for path, saved in self.aside:
            with contextlib.suppress(OSError):
                if os.path.basename(path) in self.CACHES:
                    shutil.rmtree(path, ignore_errors=True)
                if not os.path.lexists(path):
                    os.makedirs(os.path.dirname(path), exist_ok=True)
                    shutil.move(saved, path)
        shutil.rmtree(self.box, ignore_errors=True)


def allowed_for(claim: dict, out: str, err: str, record: dict, settings: tuple = ((), ()), silent=()) -> str:
    """What a PASS had to look past, for the reader of its line; "" if nothing."""
    counts = test_counts(out, err, runner_of(claim)) if "expect_tests" in claim else None
    used = [f"{n} {k}" for k, n in (counts or {}).items() if n and k != "passed"]
    names = sorted(name for name, kind in record.items() if kind)
    used[-1:] = [f"{u} ({', '.join(names[:4])}{', ...' if names[4:] else ''})" for u in used[-1:]] if names else used[-1:]
    used += [f"exit code {claim.get('expect_exit')}"] * bool(claim.get("expect_exit"))
    used += [f"left out: {' '.join([*left_out(words_of(claim['cmd'])), *settings[0]])}"] * bool(left_out(words_of(claim["cmd"])) or settings[0])
    used += [f"left out by pytest's settings: {' '.join(settings[1])}"] * bool(settings[1])
    return (f"; allowed: {', '.join(used)}" if used else "") + (f"; no test ran from {listed(silent)}" if silent else "")


def unseen_code(claim: dict, root: Path) -> str:
    """P3: a file that Python runs by itself before the program, from a folder that the command puts on its path; or ""."""
    return next((posixpath.join(folder, n) for folder in sorted(search_path_of(claim)) for n in ("sitecustomize.py", "usercustomize.py")
                 if os.path.exists(os.path.join(root, folder, n))), "")


def check_claim(claim: dict, root: Path, env: dict, secret: dict, wrap=(), why_review: str = "", approvers=(),
                top=None, loose=frozenset(), strays=frozenset(), authors=(), added=(), everything: bool = False, previous=None,
                unsaid: bool = False, copy: bool = False) -> dict:
    """One claim. (The files its runs leave behind are put aside between them, and back in the end.)"""
    swept = Swept(top or root, copy, [os.path.join(root, f) for f in [*added, claim.get("control", {}).get("file", "")] if f])
    try:
        return _check_claim(claim, root, env, secret, wrap, why_review, approvers, top, loose, strays, authors, added, everything, previous, unsaid, swept)
    finally:
        swept.back()


def _check_claim(claim, root, env, secret, wrap, why_review, approvers, top, loose, strays, authors, added, everything, previous, unsaid, swept) -> dict:
    t0 = time.monotonic()
    words, timeout = words_of(claim["cmd"]), timeout_of(claim)
    result, cache = dict(claim), env.get("PYTHONPYCACHEPREFIX")
    lists_only = runs_none(words, True)
    # pytest is asked to write down which tests ran and what became of them, in every run alike: its printed summary can be
    # imitated, and says little (P6). The last --junitxml counts, so one in the command does not switch this off.
    want, record, last = claim.get("expect_tests", {}), os.path.join(os.path.dirname(cache), "record.xml") if cache else "", Record()
    if record and test_runner(words) == "pytest" and not inline_python(words) and not runs_none(words):
        end = words.index("--", program_at(words)) if "--" in words[program_at(words):] else len(words)
        words[end:end] = ["--junitxml=" + record]
    else:
        record = ""

    def done(verdict, detail):
        result.update(verdict=verdict, detail=scrub(detail, secret), seconds=round(time.monotonic() - t0, 1))
        return result

    def run(root=root, env=env):
        nonlocal last
        swept.sweep()
        if cache:      # every run starts with nothing compiled and an empty temporary folder, so none is faster than another
            shutil.rmtree(cache, ignore_errors=True)
            shutil.rmtree(env["TMPDIR"], ignore_errors=True) if env.get("TMPDIR", "").startswith(os.path.dirname(cache) + os.sep) else None
            for folder in (cache, env.get("TMPDIR") or cache):
                os.makedirs(folder, exist_ok=True)
        with contextlib.suppress(OSError):
            os.unlink(record)
        status, code, out, err = run_program(words, root, env, timeout, wrap)
        last = Record(record)
        if status != "ran":
            return status, code, out, err, "UNVERIFIED", status
        try:
            with time_limit(GRADE_SECONDS, "reading the output"):
                verdict, why = grade(claim, code, out, err)
                if record and verdict == "PASS":
                    wrong = record_problems(claim, last, out) if last.read else []
                    if not last.read and not wrap:
                        verdict, why = "UNVERIFIED", "pytest's own record of this run is missing, so only what was printed says how it went"
                    elif wrong:
                        verdict, why = "FAIL", "; ".join(wrong)
        except TooSlow as exc:
            verdict, why = "UNVERIFIED", str(exc)
        return status, code, out, err, verdict, why

    if unseen_code(claim, root):
        return done("UNVERIFIED", f"Python would run {quoted(unseen_code(claim, root))} before the command, unseen, because the command sets PYTHONPATH")
    settings = settings_left_out(claim, root)
    if settings[0] and not want.get("deselected"):                                                    # P6
        return done("UNVERIFIED", f"the command chooses a settings file that leaves tests out ({' '.join(settings[0])}); name the tests "
                                  'to run instead, or admit it with expect_tests {"deselected": how many}')
    if retries_in_settings(words, root):
        return done("UNVERIFIED", f"{quoted(retries_in_settings(words, root))} lets a failing test run again until it passes, so work that fails now and then would look right")
    above = pytest_settings_file(root)[1] if top and test_runner(words) == "pytest" and not re.search(r"\0(-[a-zA-Z]*c|--config-file)[\0=]", "\0".join(words)) else ""
    if above:                                                                                         # P10
        return done("UNVERIFIED", f"pytest would take its settings from {quoted(above)}, outside the checkout, so others would get another result")
    if test_runner(words) == "doctest" and not want.get("skipped") and not re.search(r"\0(-v|--verbose)\0", "\0".join(["", *words, ""])):
        marked = next((n for n in command_files(words) if re.search(r"doctest:.*\+\s*SKIP", text_of(os.path.join(root, n)))), "a -o SKIP" * ("SKIP" in words))
        if marked:
            return done("UNVERIFIED", f"{quoted(marked)} has examples marked +SKIP, which doctest leaves out without a word; add -v and state the tests with expect_tests")
    status, code, out, err, verdict, detail = run()
    if status != "ran":
        return done("UNVERIFIED", status)
    result.update(exit=code, stdout_tail=tail(out, secret), stderr_tail=tail(err, secret))
    if verdict != "PASS":
        return done(verdict, detail)
    now = last
    silent = without_a_test(claim, root, now) if record else []
    allowed, tests = allowed_for(claim, out, err, now, settings, silent), bool(runner_summaries(out, err, runner_of(claim)))

    # P7. It reproduces. Now it must be seen red: break the work, run again, and the claim has to fail.
    if "control" not in claim:
        return done("UNVERIFIED", 'reproduces, but has no control: nothing shows this check can fail (add "control")')
    control = claim["control"]
    file, ending, static = quoted(control["file"]), control["file"].rsplit(".", 1)[-1].lower(), static_tool(words, root)
    program = what_runs(words_of(claim["cmd"]))
    if program in READS_TEXT and is_source(control["file"]):
        return done("UNVERIFIED", f"{program} reads the text of {file} and runs none of it, so this shows what is written there, "
                                  "not what it does; give a command that runs it")
    readable = ending in ("py", "js", "mjs", "cjs", "json")
    try:
        loadable = not tests and not static and ending in ("py", "js", "mjs", "cjs")
        breaks, harmless = planned_control(root, claim, now)
        original = Path(root, control["file"]).read_bytes()
        second = needs_a_second(control, text_of(Path(root, control["file"]))) if "find" in control and len(breaks) > 1 else ""
        with altered(root, [control["file"], *added]) as write:
            errors = ()                                # an own break under which there were only errors: the next one has to be red, too
            green, ended, believed = "", "", ""        # what it still passed with; what only made it end early; the author's edit, if it was red
            for i, (broken, what, early) in enumerate(breaks):
                write(control["file"], broken)
                status, code, out, err, red, why = run()
                result["second_control_run" if believed else "control_run"] = {"broke": what, "status": status, "exit": code}
                if red == "PASS" and "find" in control and not i:
                    return done("FAIL", f"cannot fail: still passes with {what}")
                if red == "UNVERIFIED" and status == "ran" and not believed:
                    return done(red, f"with {what}: {why}")
                if status != "ran":                                     # the author's edit may itself be what never ends
                    stopped = status if believed or "find" in control and not i else early
                elif "find" in control and not i and adds_a_stop(control):
                    stopped = "the edit stops the program instead of changing a result"
                else:
                    stopped = merely_stopped(claim, code, out, err, tests) or early * (
                        readable or code not in (0, claim.get("expect_exit", 0)))
                if red != "PASS" and not stopped and i == len(breaks) - 1 and green and is_data(control["file"]):
                    stopped = "only the file without any content is noticed"
                if red != "PASS" and not stopped and loadable and CRASH not in out + err and not loads(control["file"], root, env, timeout, wrap):
                    write(control["file"], original, True)         # unless it never can be: a script that wants arguments, say
                    if loads(control["file"], root, env, timeout, wrap):
                        stopped = "the work could not be loaded"
                if errors and red != "PASS" and i == errors[0] + 1:
                    break
                if red != "PASS" and not stopped:
                    if not i and second:
                        believed = what
                        continue
                    if not errors and i < len(breaks) - 1 and what.endswith("return None)") and only_errors(last, out, err):
                        errors = (i, what)
                        continue
                    break
                if errors and i == errors[0] + 1:
                    ended = ended or f"with {errors[1]}, there are only errors and no wrong result"
                green, ended = green or what * (red == "PASS"), ended or f"with {what}, {stopped}" * (red != "PASS")
            else:
                if believed and (green or "NaN" in second):
                    return done("UNVERIFIED", f"goes red with {believed}, but {f'still passes with {green}' if green else 'with nothing else that was tried'}: "
                                              f"the check notices that one edit, not {second}. Give a check that compares the result, or a control with another result")
                if not believed and not ended:
                    return done("FAIL", f"cannot fail: still passes with {green or 'an empty file'}")
                if not believed:
                    return done("UNVERIFIED", f"{ended}{f', and it still passes with {green}' * bool(green)}. That shows that the command "
                                              "uses the file, not that it checks what the file does; give a control whose edit changes a result")
            # The red run came second. If the claim does not pass again now that the work does what it did, then the
            # order, the time, something an earlier run left behind, or the mere fact that somebody edited the file
            # decides the result, and the red says nothing about the work.
            source = python_tree(python_text(original)[0]) if ending == "py" and harmless else None
            if source and not static and not believed and i:
                # The checker's own breaks also change quotes and spacing, which a check of the source text would notice.
                harmless = (ast.unparse(source) + "\n# The same, written another way by done_check.\n").encode("utf-8")
            write(control["file"], harmless or original, True)
            status, code, out, err, again, why = run()
            result["repeat_run"] = {"status": status, "exit": code}
            if again != "PASS" and harmless:
                write(control["file"], original, True)
                if run()[4] == "PASS":
                    return done("UNVERIFIED", f"goes red when {file} only gains a comment or is written another way ({why}): it notices that the "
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
                    why_review = f"passes only with {'test ' * all(map(is_check_file, added))}files added since the baseline ({listed(added)}): without them, {why}"
    except RecursionError:
        return done("UNVERIFIED", f"control could not be applied: {file} is nested too deeply to be read")
    except (ControlError, OSError) as exc:
        return done("UNVERIFIED", f"control could not be applied: {exc}")
    if previous and record:                                                                           # P6, P9
        run(*previous())
        was, reasons = last, [why_review]
        fresh = sorted(name for name, kind in now.items() if kind and was.get(name) != kind)
        other = sorted(name for name, kind in now.items() if kind == "failed" and was.get(name) == kind and was.why[name] != now.why[name])
        gone = sorted(name for name, kind in was.items() if not kind and name not in now)
        if fresh:
            reasons.append(f"{now[fresh[0]]} now, but not in the previous version: {', '.join(fresh[:3])}")
        if other:
            reasons.append(f"failed in the previous version for another reason: {other[0]} ({was.why[other[0]] or 'no reason given'}; now: {now.why[other[0]]})")
        if any(now.values()) and any(re.fullmatch(r"-W.*|--strict.*|--timeout.*|--pythonwarnings.*", w) for w in words_of(claim["cmd"])) and want.get("failed"):
            reasons.append("names known failures under options that make tests fail by themselves (-W, --strict, --timeout)")
        if gone:
            reasons.append(f"{len(gone)} test(s) that ran in the previous version do not run now: {', '.join(gone[:3])}")
        why_review = "; ".join(filter(None, reasons))
    elif previous and any(v for k, v in want.items() if k not in ("passed", "deselected")):
        why_review = "; ".join(filter(None, [why_review, "allows failed or skipped tests that cannot be compared with the previous version"]))

    loose_file = not_committed(claim, root, top, loose, strays)
    if loose_file:                                                                                    # P10
        return done("UNVERIFIED", f"passes here, but {loose_file} is not committed (untracked or git-ignored), "
                                  "so nobody else can re-run this")
    if lists_only:                                                                                    # P6
        return done("UNVERIFIED", "passes, but under this option the runner only lists tests or says what it would do: no test was run")
    awaiting = review_problem(claim, why_review, approvers, authors, everything, unsaid)
    if awaiting:                                                                                      # P8, P9
        return done("UNVERIFIED", "passes, awaiting review: " + awaiting)
    if why_review or everything or claim.get("reviewer"):
        result["approved_by"] = [p.shown for p in independent(approvers, [*authors, *people(claim.get("author"))])]
    if why_review and not authors and (unsaid or not people(claim.get("author"))):
        allowed += "; approved, but no author is named, so nobody compared the two"
    how = "edited" if "find" in control and (believed or not i) else what[len(file) + 1:]
    return done("PASS", f"red when {file} is {how}{allowed}")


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
                    "change, comma-separated without spaces: stated by you, the runner, never read from the claims file")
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
    report = report_dir / "claims_report.json"
    if not args.list:           # whatever happens next, nobody should find an older or planted report and believe it
        if report.is_dir() and not report.is_symlink():
            say("NOT GRADED - nothing was run:")
            say("  - claims_report.json is a folder here, so no report can be written, and whatever is in it is not from this checker")
            return 2
        with contextlib.suppress(OSError):
            report.unlink()
    # Compiled files that came with the change may not match its source (a .pyc states its source's size and time, and
    # both can be forged), so Python is pointed at a cache of this run's own, emptied before every command (P10).
    folders = [tempfile.mkdtemp(prefix="done_check_run_")]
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


def write_report(path: Path, report: dict) -> str:
    """The author's tree may hold a link by this name, leading anywhere: replace what is there, never write into it.
    Returns why there is no report, or ""."""
    with contextlib.suppress(OSError):
        path.unlink()
    try:
        with open(path, "x", encoding="utf-8") as f:             # "x" creates a new file or fails; it follows no link
            json.dump(report, f, indent=2)
    except OSError as exc:
        return exc.strerror or str(exc)
    return ""


def above_the_tree(top) -> set:
    """Settings, and folders of packages, that programs would find above this tree. A command can put some there for the
    claims after it (P9)."""
    found = set()
    for folder in Path(os.path.realpath(top)).parents:
        with contextlib.suppress(OSError):
            found |= {str(folder / n) for n in os.listdir(folder) if is_config(n) or n == "node_modules"}
    return found


def compare(old_tree: Path, root: Path, top, checkout, old_claims: list, claims: list, own: str, changed: dict) -> dict:
    """P9, given the previous tree: adds to `changed` the claims whose check was edited, and returns {id: the test files
    added beside an unchanged check}."""
    known = {o["id"] for o in old_claims}
    old_top, new_top, sub, missing = common_top(old_tree, root, claims, top)
    edited = edited_since(old_top, new_top, checkout)
    edited -= {posixpath.join(sub, n) + new for n in (own, "claims_report.json") for new in ("", " (new)")}  # compared already
    # Nor is the claims file followed as a list of files: it names those of every claim.
    old_files = [f for f in files_of(old_top) if f != posixpath.join(sub, own)] if edited else []
    installed, added = installed_modules() if edited else set(), {}
    compiled = compiled_files(new_top, files_of(new_top)) if edited else {}
    for c in claims:                                       # a new claim too: its check may be an old one, loosened in this change
        files = weakened_checks(c, edited, old_top, old_files, new_top, sub, installed, compiled) if edited else []
        why = [changed.get(c["id"])]
        if files:
            why.append(f"its check files were edited since the baseline ({listed(files)})")
        if missing and c["id"] in known:
            why.append(f"its check may use {missing}, outside the folders that can be compared (give --baseline the same folder "
                       "of a full checkout)")
        if any(why):
            changed[c["id"]] = "; ".join(filter(None, why))
        elif edited:
            # Paths are relative to the common top; the claim runs in the folder `sub` below it.
            added[c["id"]] = [os.path.relpath(f, sub or ".").replace(os.sep, "/") for f in added_tests(
                c, edited, new_top, sub, old_top, old_files)]
    return added


def run_all(args, report_dir: Path, name: str, folders: list) -> int:
    path, checkout, commit = report_dir / name, git_top(report_dir), (git(report_dir, "rev-parse", "HEAD") or b"").decode().strip()
    refused = git_silent(report_dir)
    if refused and not args.list:                                                                      # P10
        say("NOT GRADED - nothing was run:")
        say(f"  - this folder is in a git checkout, but nothing can be said about what is committed: {refused}")
        return 2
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
            # Every claim of that file counts, also one that would be refused today: with a number as its id, or with none.
            old = [{**c, "id": str(c.get("id") or f"(claim {i + 1}, without an id)")[:200]} if isinstance(c, dict) else
                   {"id": f"(entry {i + 1}, which is no claim)", "claim": str(c)[:200]} for i, c in enumerate(old)]
            changed, removed = since_baseline(old, all_claims)
            was_by = {c["id"]: people(c.get("author")) for c in old}
        except (OSError, ValueError, TypeError, KeyError) as exc:
            say(f"BASELINE UNREADABLE - cannot tell what changed: {args.baseline}: {exc!r}")
            return 2
        if old_tree:
            try:
                with time_limit(COMPARE_SECONDS, "comparing with the previous version"):
                    added = compare(old_tree, root, folders[-1] + "/tree" if args.committed else checkout, checkout, old, all_claims,
                                    name, changed)
            except TooSlow as exc:
                say(f"BASELINE UNREADABLE - {exc}")
                return 2
    approvers, authors = approvers_in(args.approved_by), people(*args.author)
    env, secret = command_environment(args.pass_env)
    base = os.path.realpath(folders[0])
    env.update({"PYTHONPYCACHEPREFIX": os.path.join(base, "pycache"), **dict.fromkeys(("TMPDIR", "TEMP", "TMP"), os.path.join(base, "tmp"))})
    for folder in (env["PYTHONPYCACHEPREFIX"], env["TMPDIR"]):
        os.makedirs(folder, exist_ok=True)
    installed = installed_from(checkout) if checkout and (args.committed or args.baseline) else []
    state, top, loose = tree_state(root)
    if checkout and not top and not args.committed:
        say("NOT GRADED - nothing was run:")
        say("  - this folder is in a git checkout, but git did not say what in it is committed")
        return 2
    gone = absent(checkout, os.path.realpath(folders[-1] + "/tree") if args.committed else None)
    if args.committed:                                     # the copy has nothing in it that is not in the commit
        state, top, loose = f"a clean copy of commit {commit[:12]} (--committed)" + f", without {listed(gone, 3)}, which was never fetched" * bool(gone), os.path.realpath(folders[-1] + "/tree"), set()
        env = search_copy(env, installed, top)
    outside = outside_links(top) if top else ""
    made = sorted(compiled_files(top, sorted(git_names(top, "ls-files", "-z")))) if top and not args.committed else []
    if made:
        state += f"; it holds {len(made)} compiled file(s) that may not match their source ({listed(made, 3)})"
    me = Path(__file__).resolve()
    my_sha = sha256_of(me)
    head = [f"done_check {__version__}  sha256 {my_sha}  {me}",
            f"claims   {report_dir / name}  sha256 {sha}",
            f"tree     {state}"]
    withheld = sorted(set(secret) - set(args.pass_env))
    if withheld:
        head.append(f"env      {len(withheld)} secret-looking variable(s) withheld from commands "
                    "(--list names them, --pass-env NAME passes one)")
    unseen = sorted(n for n in os.environ if UNSEEN_SETTINGS.fullmatch(n) and n not in args.pass_env)
    if unseen:
        head.append(f"env      {', '.join(unseen)} of this shell not given to commands: a setting that decides which tests run belongs in "
                    "the command (--pass-env NAME passes one)")
    if str(me).startswith(str(report_dir) + os.sep):
        head.append("note     this copy of the checker is inside the folder it is checking; "
                    "a reviewer should run their own copy (THREAT_MODEL.md N4)")

    if args.list:
        for line in head + ["withheld " + ", ".join(withheld)] * bool(withheld):
            say(line)
        for c in all_claims:
            say(f"{c['id']:<10}{in_full(c['claim'])}")
            line = shown(shlex.join(words_of(c["cmd"])))
            say(f"{'':<10}runs:   {line}")
            if "\\n" in line:
                say(f"{'':<10}        (\\n is a line break, \\\\n is a backslash and an n)")
            if c.get("expect_exit"):
                say(f"{'':<10}wants:  exit code {c['expect_exit']}, which says that the program failed")
            say(f"{'':<10}breaks: {describe(c['control']) if 'control' in c else '(no control)'}")
        say(f"LISTED {len(all_claims)} claims; nothing was run")
        return 2

    left = next((p for p in (originals_of(root), notice_of(root)) if os.path.lexists(p)), None)
    if left:
        say("NOT GRADED - nothing was run:")
        say(f"  - {left} exists. Another run is checking this folder now, or an earlier one was killed while a file was broken "
            "on purpose. README.txt in it says where each original belongs. Put them back, delete the folder, run again")
        return 2

    skipped = [c["id"] for c in all_claims if args.fast and c.get("tier", "fast") == "slow"]
    strays, watched, touched = strays_in(top) if not args.committed else set(), None, ""
    if not args.committed:
        base = Path(top) if top else root
        controls = {os.path.relpath(os.path.realpath(root / c["control"]["file"]), os.path.realpath(base)) for c in all_claims if "control" in c}
        watched = Watched(base, top, loose, args.baseline, {f.replace(os.sep, "/") for f in controls})
    results = []

    def previous():
        """A copy of the previous tree to run a command in, and the environment for it: the original is not ours to change."""
        if not old_copy:
            folders.insert(1, tempfile.mkdtemp(prefix="done_check_previous_"))
            old_top, _, sub, _ = common_top(Path(args.baseline), root, all_claims, top)
            shutil.copytree(old_top, folders[1] + "/tree", symlinks=True, ignore=shutil.ignore_patterns(".git", ".pytest_cache", "__pycache__"),
                            ignore_dangling_symlinks=True)
            # A test that asks git something would fail in a copy without a repository, and look as if it always had.
            if git_top(old_top) and os.path.realpath(git_top(old_top)) == os.path.realpath(old_top) and git(
                    old_top, "clone", "-q", "--shared", "--no-checkout", os.path.realpath(old_top), folders[1] + "/git") is not None:
                shutil.move(folders[1] + "/git/.git", folders[1] + "/tree/.git")
                git(folders[1] + "/tree", "reset", "-q")
            old_copy.append(Path(folders[1], "tree", sub))
            old_copy.append(search_copy({k: v for k, v in env.items() if k != "PYTHONPATH"} if installed else env, installed, folders[1] + "/tree"))
        return old_copy
    old_copy = []
    modules = loaded_elsewhere(root, top, checkout, env, shlex.split(args.wrap)) if top else {}
    planted = above_the_tree(top or root)
    used = {c["id"]: set(modules) and set(modules) & read_by_check(c, top, files_of(top), "")[1] for c in all_claims} if modules else {}
    counted: set = set()                                   # the approvers whose word was needed and counted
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
            if installed:
                env = search_copy({**env, "PYTHONPATH": os.environ.get("PYTHONPATH", "")}, installed, folders[-1] + "/tree")
        if args.committed:
            top = os.path.realpath(folders[-1] + "/tree")
        elif top and i:                                # files that an earlier claim's command left here are not committed either
            loose = loose | tree_state(root)[2]
        words, first = words_of(c["cmd"]), program_at(words_of(c["cmd"]))
        part = absent_part(c, root, checkout if not args.committed else top, gone)
        if part:                                                                                       # P10
            results.append({**c, "verdict": "UNVERIFIED", "detail": f"{quoted(part)} belongs to the commit and is not here (a submodule that was not "
                            "fetched, or a sparse checkout), and this command would use it"})
            continue
        if used.get(c["id"]):
            name = sorted(used[c["id"]])[0]
            results.append({**c, "verdict": "UNVERIFIED", "detail": f"Python loads {name} {modules[name]}, so this would not grade the files that are here"})
            continue
        if outside:                                                                                    # P10
            results.append({**c, "verdict": "UNVERIFIED", "detail": f"the committed link {shown(outside)} leads to a file outside the "
                            "repository, which nobody else has, so what a command finds here is not what others would find"})
            continue
        if args.committed and installed and PYTHON.match(program_name(words[first])) and re.search("[IE]", python_options(words, first)[0]):
            results.append({**c, "verdict": "UNVERIFIED", "detail": "the project is installed from the working files, and python -I or -E would "
                            "load those instead of the commit"})
            continue
        results.append(check_claim(c, root, env, secret, shlex.split(args.wrap), changed.get(c["id"], ""), approvers, top, loose, strays,
                                   [*authors, *was_by.get(c["id"], [])], added.get(c["id"], ()), args.require_review,
                                   previous if args.baseline and os.path.isdir(args.baseline) else None,
                                   c["id"] in was_by and not was_by[c["id"]] and not authors, args.committed))
        if results[-1]["verdict"] == "PASS":
            counted |= set(results[-1].get("approved_by", ()))
        new = above_the_tree(top or root) - planted
        if new and not touched:
            touched = f"while {c['id']} ran, {listed(sorted(new))} appeared above the tree, where programs look for settings"
        files = watched.changed() if watched else []
        if files:                                                                                      # P9
            touched = f"the command of {c['id']} changed {listed(files)}"
            if results[-1]["verdict"] == "PASS":
                results[-1].update(verdict="UNVERIFIED", detail="its command changed files of the tree it is graded on: "
                                   f"{listed(files)} (--committed gives every claim a copy of its own)")

    def approved(old):
        return [p.shown for p in independent(approvers, [*authors, *people(old.get("author"))])]

    def nobody(old):                                       # who wrote it is not said anywhere
        return not authors and not people(old.get("author"))
    for old in removed:                                                                                # P9
        if approved(old) and args.require_review and nobody(old):
            results.append({"id": old["id"], "claim": str(old.get("claim", "")), "verdict": "UNVERIFIED", "detail": "claim removed since the baseline; "
                            "that needs approval by someone other than its author, and nobody says who that is (run with --author)"})
        elif approved(old):
            counted |= set(approved(old))
        else:
            results.append({"id": old["id"], "claim": str(old.get("claim", "")), "verdict": "UNVERIFIED",
                            "detail": "claim removed since the baseline; needs approval by someone other than its "
                                      "author (--approved-by)"})

    counts = {v: sum(r["verdict"] == v for r in results) for v in ("PASS", "FAIL", "UNVERIFIED")}
    total = len(all_claims) + sum("cmd" not in r for r in results)
    claimants = [who for c in all_claims for who in people(c.get("author"))] + [who for named in was_by.values() for who in named]
    let_go = [o for o in removed if approved(o) and not (args.require_review and nobody(o))]
    report = {"ran_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
              "checker": {"version": __version__, "sha256": my_sha, "path": str(me)},
              "claims_file": {"path": str(report_dir / name), "sha256": sha}, "tree": state,
              "baseline": args.baseline, "approved_by": [p.shown for p in independent(approvers, authors) if p.shown in counted or not p.among(claimants)], "authors": [p.shown for p in authors],
              "removed_with_approval": [o["id"] for o in let_go],
              "total": total, "counts": counts, "skipped_ids": skipped, "results": results}
    unwritten = write_report(report_dir / "claims_report.json", report)
    stale = unwritten and os.path.lexists(report_dir / "claims_report.json")
    if unwritten:
        warning = f"REPORT NOT WRITTEN ({unwritten})" + "; the claims_report.json that is there is not from this run" * bool(stale)
        print(warning, file=sys.stderr) if args.json else say(warning)

    if args.json:
        print(json.dumps(report, indent=2))
    else:
        for line in head:
            say(line)
        for r in results:
            say(f"{r['id']:<9} {r['verdict']:<11} {in_full(r['claim']):<60}  {r['detail']}")
        for old in let_go:
            say(f"{old['id']:<10}removed since the baseline, approved by {', '.join(approved(old))}"
                + "; no author is named, so nobody compared the two" * nobody(old))
        say(f"PASS {counts['PASS']}   FAIL {counts['FAIL']}   UNVERIFIED {counts['UNVERIFIED']}   "
            f"SKIPPED {len(skipped)}   TOTAL {total}")
    if counts["FAIL"]:
        return 1
    if counts["UNVERIFIED"] or skipped or stale or counts["PASS"] != len(all_claims):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
