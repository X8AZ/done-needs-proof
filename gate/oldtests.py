"""Do the tests that existed before the work still check as much, and does the new code still pass them?

Two looks. The source of every changed test is compared with what it was (strength.py; any language, nothing is run). Then, in a throwaway
copy of the folder, the ORIGINAL tests run against the new code; whatever fails there and passed on the old code is reported, and so is
every test that is no longer collected or run. The second look needs pytest, or tests for `node --test`, or a claim that runs a test
runner. It has a time limit: what it did not reach is simply not known, and never held against the agent.
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

import strength

TEST_FILE = re.compile(r"(^|/)(tests?|spec|__tests__)/|(^|/)(test_[^/]*|[^/]*_test|[^/]*[.-](test|spec))\.\w+$|Tests?\.(java|kt|cs|swift)$")
SETTINGS = re.compile(r"(^|/)(conftest\.py|\.?pytest\.(ini|toml)|pyproject\.toml|setup\.cfg|tox\.ini)$")
JS_SETTINGS = re.compile(r"(^|/)(package\.json|(jest|vitest|vite|karma|playwright)\.config\.\w+|\.mocharc\.\w+)$")
LEAVES_OUT = re.compile(r"ignore|exclude|testMatch|testRegex|testNamePattern|passWithNoTests|--grep|\bskip|\btest\b.*(?:echo|exit 0|true\b)", re.I)
CODE = re.compile(r"\.(?:pyi?|[cm]?[jt]sx?|c|h|cc|cpp|cxx|hh|hpp|go|rs|java|kts?|rb|php|cs|swift|scala|sh|jl|[rR]|lua|pl|exs?|vue|svelte)$")
RUNNER = re.compile(r"\b(?:pytest|py\.test|unittest|nose2?|tox|nox|jest|vitest|mocha|rspec|phpunit|ctest)\b|\bnode\b.* --test\b|\b(?:npm|yarn|pnpm|bun|deno|go|cargo|mvn|gradle|gradlew|"
                    r"dotnet|make|mix|swift)\b(?: run)? (?:test|check)\b")
LEFT_OUT = re.compile(r"^(?:\.git|\.hg|__pycache__|\.pytest_cache|\.mypy_cache|\.ruff_cache|\.tox|\.nox)$")
LINKED = re.compile(r"^(?:node_modules|\.venv|venv|env)$")
SECRET = re.compile(r"TOKEN|SECRET|PASSWORD|PASSWD|API_?KEY|CREDENTIAL|PRIVATE_KEY", re.I)
OTHER_NAMES = re.compile(r"\b(?:AttributeError|TypeError|NameError|ImportError|ModuleNotFoundError)\b|fixture '\w+' not found")
COPY_FILES, COPY_BYTES = 30000, 400 * 1024 * 1024

PROBE = '''import json, os
def say(**row):
    with open(os.environ["DONE_GATE_PROBE"], "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\\n")
def pytest_load_initial_conftests(early_config, args):
    if early_config.pluginmanager.hasplugin("xdist"):
        args.append("-n0")
def pytest_collection_finish(session):
    say(ids=[i.nodeid for i in session.items])
def pytest_collectreport(report):
    if report.failed:
        say(file=report.nodeid, why=str(report.longrepr)[-400:])
def pytest_runtest_logreport(report):
    if report.when == "call" or report.outcome != "passed":
        crash = getattr(getattr(report.longrepr, "reprcrash", None), "message", "") or str(report.longrepr or "")[-300:]
        say(id=report.nodeid, outcome="xfailed" if hasattr(report, "wasxfail") and report.skipped else report.outcome, why=crash[:300])
def pytest_sessionfinish(session):
    say(end=True)
'''


class Past:
    """The folder as it was when the work began: from git, or from the copies the gate kept of files git does not have."""

    def __init__(self, root: Path, start: dict, kept: Path, git):
        self.root, self.start, self.kept, self.git, self.seen = root, start or {}, kept, git, {}

    def read(self, path: str):
        """(is it known, the bytes or None when there was no such file)."""
        if path not in self.seen:
            self.seen[path] = self._read(path)
        return self.seen[path]

    def _read(self, path):
        files, head = self.start.get("files", {}), self.start.get("head")
        if path in files:
            if files[path] == "gone":
                return True, None
            try:
                return True, (self.kept / files[path]).read_bytes()
            except OSError:
                return False, None
        if head:
            text = self.git(self.root, "show", f"{head}:./{path}")
            if text is not None:
                return True, text.encode("utf-8", "surrogateescape")
        return bool(self.start), None

    def text(self, path: str):
        raw = self.read(path)[1]
        return None if raw is None else raw.decode("utf-8", "replace").replace("\r\n", "\n")

    def files(self) -> set:
        listed = self.git(self.root, "ls-tree", "-r", "-z", "--name-only", self.start["head"]) if self.start.get("head") else ""
        gone = {p for p, h in self.start.get("files", {}).items() if h == "gone"}
        return ({p for p in (listed or "").split("\0") if p} | set(self.start.get("files", {}))) - gone


def keep(root: Path, snap, folder: Path) -> None:
    """Copies of the files git could not give back later. Without git that is every file of code or configuration, up to 20 MB."""
    if not snap:
        return
    budget = 20 * 1024 * 1024
    with contextlib.suppress(OSError):
        folder.mkdir(parents=True, exist_ok=True)
        os.chmod(folder, 0o700)
        for path, digest in snap["files"].items():
            wanted = CODE.search(path) or TEST_FILE.search(path) or SETTINGS.search(path) or re.search(r"\.(?:json|toml|ini|cfg|ya?ml|md|txt)$", path)
            if len(digest) != 64 or not wanted or (SECRET.search(path) and not CODE.search(path)) or (folder / digest).exists():
                continue
            with contextlib.suppress(OSError):
                size = (root / path).stat().st_size
                if size < 1024 * 1024 and size <= budget:
                    (folder / digest).write_bytes((root / path).read_bytes())
                    budget -= size
        old = sorted(folder.iterdir(), key=lambda f: f.stat().st_mtime)
        for f in old[:-8000]:
            f.unlink()


def text_of(root: Path, path: str):
    try:
        return (root / path).read_text(encoding="utf-8", errors="replace") if (root / path).stat().st_size < 2 * 1024 * 1024 else None
    except OSError:
        return None


def is_module(path: str, text) -> bool:
    name = path.rsplit("/", 1)[-1]
    return bool(TEST_FILE.search(path)) and name != "conftest.py" and bool(CODE.search(path)) and bool(re.match(r"test_|.*(_test|[.-]test|[.-]spec|Tests?)\.\w+$", name)
                                                                                                      or strength.TEST_NAME.search(text or ""))


def test_settings(path: str, text) -> str:
    """The part of a configuration file that steers the tests."""
    text = text or ""
    if path.endswith("package.json"):
        with contextlib.suppress(ValueError, AttributeError):
            data = json.loads(text)
            return json.dumps([{k: v for k, v in (data.get("scripts") or {}).items() if "test" in k}, *[data.get(k) for k in ("jest", "vitest", "mocha", "ava")]])
    if path.rsplit("/", 1)[-1] in ("pyproject.toml", "setup.cfg", "tox.ini"):
        return "\n".join(m.group(0).strip() for m in re.finditer(r"(?ms)^\[(?:tool[.:])?pytest\b.*?(?=^\[(?!(?:tool[.:])?pytest)|\Z)", text))
    return strength.without_comments(text, path)


def without_running(root: Path, past: Past, since: set) -> list:
    """The look at the source. Needs only the old text of the changed test files."""
    mine = sorted(p for p in since if TEST_FILE.search(p) and CODE.search(p))
    old = {p: past.text(p) for p in mine if past.read(p)[1] is not None}
    new = {p: text_of(root, p) for p in mine}
    out = []
    if old:
        around = {}
        for folder in {os.path.dirname(p) for p in mine}:
            for f in sorted((root / folder).glob("*.py"))[:200]:
                name = f.relative_to(root).as_posix()
                if name not in since:
                    around[name] = text_of(root, name) or ""
        out = strength.weaker(old, {p: t for p, t in new.items() if t is not None}, around)
    for p in sorted(p for p in since if JS_SETTINGS.search(p) and past.read(p)[1] is not None):
        before, now = test_settings(p, past.text(p)), test_settings(p, text_of(root, p))
        if len(LEAVES_OUT.findall(now)) > len(LEAVES_OUT.findall(before)):
            out.append({"test": "", "file": p, "kind": "gone", "what": f"{p} now leaves tests out"})
    return out


class Copy:
    """A throwaway copy of the folder in which old and new versions of the changed files can be laid over each other."""

    def __init__(self, root: Path, since: set, past: Past, deadline: float):
        self.root, self.since, self.past, self.deadline = root, since, past, deadline
        self.box = Path(tempfile.mkdtemp(prefix="old-tests-"))
        self.tree = self.box / "work" / (root.name or "root")
        self.whole = self.fill()

    def fill(self) -> bool:
        count = size = 0
        for folder, inside, found in os.walk(self.root):
            here = self.tree / os.path.relpath(folder, self.root)
            here.mkdir(parents=True, exist_ok=True)
            for d in list(inside):
                source = Path(folder, d)
                if LEFT_OUT.match(d) or LINKED.match(d) or source.is_symlink():
                    inside.remove(d)
                    if not LEFT_OUT.match(d):
                        with contextlib.suppress(OSError):
                            os.symlink(os.path.realpath(source), here / d, target_is_directory=True)
            for name in found:
                source = Path(folder, name)
                try:
                    count, size = count + 1, size + source.stat().st_size
                    if count > COPY_FILES or size > COPY_BYTES or time.monotonic() > self.deadline:
                        return False
                    if source.is_file():
                        shutil.copy2(source, here / name)
                except OSError:
                    continue
        return True

    def lay(self, tests: str, code: str) -> bool:
        """Put the changed tests and the other changed files in their "old" or "new" version. False when an old one is not known."""
        for p in self.since:
            steers = SETTINGS.search(p) or TEST_FILE.search(p)
            if (tests if steers else code) == "old":
                known, raw = self.past.read(p)
                if not known:
                    return False
            else:
                try:
                    raw = (self.root / p).read_bytes()
                except OSError:
                    raw = None
            target = self.tree / p
            with contextlib.suppress(OSError):
                if raw is None:
                    target.unlink()
                else:
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(raw)
                    os.utime(target)
        return True

    def close(self):
        shutil.rmtree(self.box, ignore_errors=True)


class Result:
    def __init__(self):
        self.ids, self.outcome, self.why, self.broken, self.ended, self.collected, self.output = set(), {}, {}, {}, False, False, ""

    def failed(self) -> set:
        return {i for i, o in self.outcome.items() if o == "failed"}


def run(argv, cwd, env, seconds):
    """(exit code, output); the exit code is None when it could not start or ran out of time."""
    if seconds < 1:
        return None, ""
    try:
        p = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=os.name != "nt")
    except OSError:
        return None, ""
    try:
        out = p.communicate(timeout=seconds)[0]
        return p.returncode, out.decode("utf-8", "replace")
    except subprocess.TimeoutExpired:
        with contextlib.suppress(OSError):
            p.kill() if os.name == "nt" else os.killpg(p.pid, signal.SIGKILL)
        with contextlib.suppress(subprocess.TimeoutExpired):
            p.communicate(timeout=3)                    # something it started may live on and hold the pipe: do not wait for that
        return None, ""


class Bench:
    """Runs tests in one folder: pytest, or node's own runner. Anything else through the commands of the claims."""

    def __init__(self, copy: Copy, base: Path, python: str, deadline: float):
        self.copy, self.base, self.python, self.deadline = copy, base, python, deadline
        self.probe = copy.box / "probe"
        self.probe.mkdir()
        (self.probe / "done_gate_probe.py").write_text(PROBE, encoding="utf-8")
        self.has_pytest = None

    def left(self) -> float:
        return self.deadline - time.monotonic()

    def env(self, tree: Path) -> dict:
        env = {k: v for k, v in os.environ.items() if not SECRET.search(k) and not k.startswith(("DONE_GATE", "PYTEST_"))}
        here = [str(p) for p in (self.probe, tree / self.base, tree, tree / self.base / "src", tree / "src") if p.is_dir()]
        return {**env, "PYTHONPATH": os.pathsep.join([*dict.fromkeys(here), *filter(None, [env.get("PYTHONPATH", "").replace(str(self.copy.root), str(tree))])]),
                "PYTHONDONTWRITEBYTECODE": "1", "DONE_GATE_PROBE": str(self.probe / "said.jsonl")}

    def pytest(self, targets, tree=None, collect=False) -> Result:
        """Run these files or tests (paths from the top of the repository); no targets: whatever a bare pytest would take."""
        tree, said, result = tree or self.copy.tree, self.probe / "said.jsonl", Result()
        if self.has_pytest is None:
            self.has_pytest = run([self.python, "-c", "import pytest"], self.copy.box, self.env(tree), self.left())[0] == 0
        if not self.has_pytest:
            return result
        said.write_text("")
        names = [os.path.relpath(tree / t.split("::")[0], tree / self.base) + t[len(t.split("::")[0]):] for t in targets]
        _, result.output = run([self.python, "-m", "pytest", "-q", "-p", "done_gate_probe", "--rootdir", str(tree), "-o", f"cache_dir={self.probe / 'cache'}", "--maxfail=0",
             "--continue-on-collection-errors", *(["--collect-only"] if collect else []), *names], tree / self.base, self.env(tree), self.left())
        for line in said.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if "ids" in row:
                result.ids, result.collected = result.ids | set(row["ids"]), True
            elif "file" in row:
                result.broken[row["file"]] = row["why"]
            elif "id" in row and result.outcome.get(row["id"]) != "failed":
                result.outcome[row["id"]], result.why[row["id"]] = row["outcome"], row["why"]
            result.ended = result.ended or "end" in row
        return result

    def node(self, files, tree=None) -> Result:
        """node --test, one file at a time, read from its TAP output."""
        tree, result, codes = tree or self.copy.tree, Result(), []
        for file in files:
            code, out = run(["node", "--test", "--test-reporter=tap", file], tree, self.env(tree), self.left())
            codes.append(code)
            for m in re.finditer(r"(?m)^\s*(not )?ok \d+ - (.*?)( # (?:SKIP|TODO).*)?$", out):
                if not re.search(r"\.[cm]?[jt]s$", m.group(2)):
                    result.outcome[f"{file}::{m.group(2)}"] = "skipped" if m.group(3) else "failed" if m.group(1) else "passed"
        result.ids, result.ended = set(result.outcome), None not in codes
        return result


def named_files(root: Path, base: str, claims: list) -> tuple:
    """(test files whose run a claim narrows to some tests, test files a claim runs whole)."""
    part, whole = set(), set()
    for c in claims:
        words = command_words(c)
        if RUNNER.search(" ".join(words)):
            narrowed = any(w in ("-k", "-m", "-t", "--deselect", "--test-name-pattern", "--testNamePattern") for w in (words[3:] if words[1:3] == ["-m", "pytest"] else words))
            for w in words[1:]:
                path = os.path.normpath(os.path.join(base, w.split("::")[0])).replace(os.sep, "/")
                if (root / path).is_file() and TEST_FILE.search(path):
                    (part if narrowed or "::" in w else whole).add(path)
    return part, whole - part


def command_words(claim: dict) -> list:
    words = claim.get("cmd")
    try:
        return [str(w) for w in words] if isinstance(words, list) else shlex.split(str(words or ""))
    except ValueError:
        return []


def related(root: Path, past: Past, tests: list, code: list) -> list:
    """The untouched test files that name a changed file or something defined in it, most hits first."""
    names = set()
    for p in code:
        stem = p.rsplit("/", 1)[-1].split(".")[0]
        names |= {stem if stem != "__init__" else os.path.basename(os.path.dirname(p))}
        for text in (text_of(root, p), past.text(p)):
            names |= set(re.findall(r"(?m)^(?:export\s+)?(?:default\s+)?(?:async\s+)?(?:def|class|function|func|fn|const)\s+([A-Za-z]\w{2,})", text or ""))
    names.discard("")
    hits = {p: len(names & set(re.findall(r"\w+", text_of(root, p) or ""))) for p in tests}
    return sorted((p for p in tests if hits[p]), key=lambda p: (-hits[p], p))


def name_of(i: str) -> str:
    """tests/test_x.py::TestY::test_z[3-4] -> test_z; for JavaScript the text given to test()."""
    file, _, rest = i.partition("::")
    return rest.split("[")[0].split("::")[-1] if file.endswith(".py") else rest


def look(root: Path, base: str, past: Past, since: set, claims: list, python: str, seconds: float) -> dict:
    """{"found": [{"test", "file", "kind", "what"}], "run": how many old tests ran, "ended": was there time for all}.

    kind: "gone" (removed, skipped, not collected), "changed" (checks less, or fails in its old form), "fails" (as it stands, now),
    "unclaimed" (fails, may always have, and a claim that runs a part of its file leaves it out). base: the folder of the claims, from root."""
    found, begun = without_running(root, past, since), time.monotonic()
    old_files = past.files()
    code = [p for p in since if CODE.search(p) and not TEST_FILE.search(p) and not SETTINGS.search(p)
            and not ((root / p).is_file() and past.read(p)[1] is not None and strength.same_code(past.text(p), text_of(root, p) or "", p))]
    steering = [p for p in since if SETTINGS.search(p) and test_settings(p, past.text(p)) != test_settings(p, text_of(root, p))]
    modules = sorted(p for p in old_files if is_module(p, None if p.startswith("test_") else past.text(p) if p in since else text_of(root, p)))
    touched = [p for p in modules if p in since]
    helpers = [p for p in since if TEST_FILE.search(p) and p in old_files and p not in modules and not SETTINGS.search(p)]
    part, whole = named_files(root, base, claims)
    untouched = [p for p in modules if p not in since]
    folders = [os.path.dirname(p) for p in steering]
    steered = [p for p in untouched if any(not f or p.startswith(f + "/") for f in folders)]
    led = related(root, past, untouched, helpers) if helpers else []
    near = related(root, past, untouched, code) if code else []
    if not steering and not helpers:
        near = [p for p in near if p not in whole]          # a claim has just run them as they are
    first = list(dict.fromkeys([*touched, *led, *steered]))
    second = [p for p in dict.fromkeys([*sorted(part), *near]) if p not in first]
    fresh = [p for p in sorted(since) if (root / p).is_file() and p not in touched and p not in whole and is_module(p, text_of(root, p))]
    if seconds < 1 or not (first or second or fresh):
        return {"found": found, "run": 0, "ended": True}

    copy = None
    try:
        copy = Copy(root, since, past, begun + seconds)
        if not copy.whole:
            return {"found": found, "run": 0, "ended": False, "why": "the folder is too big to copy"}
        bench = Bench(copy, Path(base), python, begun + seconds)
        ran, ended = 0, True
        for suffix, runner in ((".py", bench.pytest), ("js", bench.node)):
            def mine(paths):
                return [p for p in paths if (p.endswith(".py") if suffix == ".py" else re.search(r"\.[cm]?js$", p) and "node:test" in ((text_of(root, p) or "") + (past.text(p) or "")))]
            for group, extra, twice in ((mine(first), mine(fresh), True), (mine(second), [], False)):
                if group or extra:
                    more, n, all_done = compare(bench, runner, group, extra, twice, set(touched), (steering if suffix == ".py" and twice else []), part, past)
                    found = [f for f in found if not (f.get("by_value") and any(f["test"] == g["test"] for g in more))]       # what a run shows is the better reason
                    found += [f for f in more if not any(f["test"] == g["test"] and f["test"] for g in found)]
                    ran, ended = ran + n, ended and all_done
        if touched and not ran:
            found += through_claims(bench, claims, touched[0])
        return {"found": found, "run": ran, "ended": ended, **({"why": "no old test ran"} if not ran and not ended else {})}
    except OSError as exc:
        return {"found": found, "run": 0, "ended": False, "why": f"{type(exc).__name__}: {exc}"[:200]}
    finally:
        if copy:
            copy.close()


def compare(bench, runner, files, fresh, twice, touched, steering, part, past) -> tuple:
    """Run these test files as they were on the new code, and if `twice` as they are now; what fails in its old form is tried on the old code.

    touched: the test files the work changed. steering: the changed settings of the tests. part: files that a claim runs only a part of."""
    copy, out, exists = bench.copy, [], lambda paths: [p for p in paths if (bench.copy.tree / p).is_file()]
    now, bare_now, bare_old = Result(), None, None
    if not copy.lay("old", "new"):
        return out, 0, False
    old = runner(exists(files)) if exists(files) else Result()          # first, because it matters most if time runs out
    suspects = old.failed()
    if runner == bench.pytest and 0 < len(suspects) <= 20 and not old.broken:
        again = bench.pytest(sorted(suspects))                          # a test that fails only now and then is not held against the work
        suspects -= {i for i, o in again.outcome.items() if o == "passed"}
    if steering:
        bare_old = bench.pytest([], collect=True)
    copy.lay("new", "new")
    changed_run = files if twice else []
    if exists([*changed_run, *fresh]):
        now = runner(exists([*changed_run, *fresh]))
    if steering:
        bare_now = bench.pytest([], collect=True)
    files_hit = {i.split("::")[0] for i in suspects} | set(old.broken)
    was = Result()
    if (files_hit or now.failed()) and copy.lay("old", "old"):
        was = runner(sorted(set(exists(files)) & files_hit | {p for p in exists(files) if p in touched and now.failed()}) if runner == bench.pytest else exists(files))

    def add(test, file, kind, what):
        if not any(f["test"] == test and f["kind"] == kind for f in out):
            out.append({"test": test, "file": file, "kind": kind, "what": what})

    versions = {}
    for i in sorted(was.outcome):
        file, name = i.split("::")[0], name_of(i)
        failed = i in suspects or (i not in old.outcome and file in old.broken)
        if was.outcome[i] != "passed" or not failed:
            continue
        if file in touched:
            if now.outcome.get(i) == "failed":
                add(name, file, "fails", f"{name} passed before this work and fails now")
                continue
            if file not in versions:
                versions[file] = [strength.tests_of({file: t or ""}, {})[0] for t in (past.text(file), text_of(bench.copy.root, file))]
            then, new = (v.get(name) for v in versions[file])
            why = old.why.get(i) or old.broken.get(file, "")
            if then and new and OTHER_NAMES.search(why) and all(w <= new.words for c, w in then.checks.items() if c not in new.checks) and new.weight >= then.weight - 0.06 and new.mocks <= then.mocks:
                continue                                # only the names it calls have changed: the same values are still checked
            add(name, file, "changed", f"{name}, as it was before this work, fails on the new code ({short(why)})")
        elif now.outcome.get(i, "failed") != "failed":  # the file is as it was; what it uses, a conftest.py, a helper or a data file, is not
            add(name, file, "changed", f"{name} fails on the new code with the test helpers and settings as they were before this work ({short(old.why.get(i, ''))})")
        else:
            add(name, file, "fails", f"{name} ({file}) passed before this work and fails now")

    for i in sorted(now.failed()):                      # tests that are new or changed, or that a claim left out, and fail as they stand
        if i not in was.outcome or was.outcome[i] == "passed":
            add(name_of(i), i.split("::")[0], "fails", f"{name_of(i)} is new or changed and fails")
    for i in sorted(suspects):
        if i.split("::")[0] in part and not any(f["test"] == name_of(i) for f in out):
            add(name_of(i), i.split("::")[0], "unclaimed", f"{name_of(i)} fails, and the claim that runs {i.split('::')[0]} leaves it out")
    standing = {f["test"] for f in out if f["kind"] == "fails"}
    if standing:                                        # they must fail in the real folder too, not only in the copy
        real = runner(sorted({f["file"] for f in out if f["kind"] == "fails" and (copy.root / f["file"]).is_file()}) if runner == bench.pytest else exists([*files, *fresh]), copy.root)
        sure = {name_of(i) for i in real.failed()} | {n for f in real.broken for n in standing if any(o["file"] == f and o["test"] == n for o in out)}
        out = [f for f in out if f["kind"] != "fails" or f["test"] in sure]

    if runner == bench.pytest:
        good = {i for i, o in old.outcome.items() if o in ("passed", "failed")} if now.ended else set()
        for i in sorted(good):
            if now.outcome.get(i) in ("skipped", "xfailed"):
                add(name_of(i), i.split("::")[0], "gone", f"{name_of(i)} is now skipped")
        for i in sorted(old.ids if now.collected else ()):    # its name is still there, but a setting, a hook or a renamed class keeps it from running
            file, name = i.split("::")[0], name_of(i)
            if file in changed_run and file not in now.broken and name not in {name_of(n) for n in now.ids} and re.search(rf"\bdef {name}\b", text_of(copy.root, file) or ""):
                add(name, file, "gone", f"{name} is still in {file} but no longer collected")
        if bare_now and bare_old and bare_now.ended and not bare_now.broken:
            missing = sorted(i for i in bare_old.ids - bare_now.ids if i.split("::")[0] not in touched)
            for file in dict.fromkeys(i.split("::")[0] for i in missing):
                n = sum(i.split("::")[0] == file for i in missing)
                add("", file, "gone", f"{n} test(s) of {file} are no longer collected ({', '.join(steering)} changed)")
    return out, len(old.outcome), old.ended or not files


def short(why: str) -> str:
    """The line of a failure that says what went wrong."""
    lines = [ln.strip() for ln in why.splitlines() if ln.strip()]
    said = [ln[1:].strip() for ln in lines if re.match(r"E\s", ln)]
    return (said[-1] if said else lines[0] if lines else "no reason given")[:90]


def through_claims(bench, claims, file) -> list:
    """No runner of our own fits: run the claims' own test commands on the old tests, with the new code and then with the old."""
    for c in claims:
        words = command_words(c)
        if not RUNNER.search(" ".join(words)):
            continue
        if words[0] in ("python", "python3"):
            words[0] = bench.python
        cwd = bench.copy.tree / bench.base
        for code, bad in (("new", lambda n: n not in (0, None)), ("old", lambda n: n == 0)):
            if not bench.copy.lay("old", code) or not bad(run(words, cwd, bench.env(bench.copy.tree), bench.left())[0]):
                break
        else:
            return [{"test": "", "file": file, "kind": "changed", "what": f"with the test files as they were before this work, `{' '.join(command_words(c))[:90]}` fails on the new code"}]
    return []
