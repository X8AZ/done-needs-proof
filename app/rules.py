"""What the app looks at beside the checker's own verdicts: changes that would weaken the NEXT pull request's check,
and files of expected answers, and claims that only repeat their answer. The checker already flags removed or changed claims and edited tests.

`refused` problems fail the check. `needs_approval` problems fail it until someone with write access who is not the
author approves the exact commit.
"""

from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys

CONFIG, CLAIMS, CHECKER = ".done-check.json", "claims.json", "done_check.py"
GUARD = {CHECKER: "the checker itself", CONFIG: "this check's configuration",
         ".github/workflows/done-check.yml": "the workflow that runs the checker"}
SHADOWS = set(sys.stdlib_module_names) | {"pytest", "_pytest", "pluggy", "sitecustomize", "usercustomize"}
CODE = (".py", ".sh", ".js", ".ts", ".r", ".jl", ".c", ".cc", ".cpp", ".h", ".rs", ".go", ".java", ".m", ".f90", ".pl")
# A data file with one of these words in its path holds the right answers of some check, wherever it lies.
ANSWERS = re.compile(r"(^|[/_.-])(expected|golden|reference|snapshots?|baselines?|ground_?truth|tolerances?)([/_.-]|$)", re.I)
DATA = (".json", ".csv", ".tsv", ".txt", ".dat", ".yaml", ".yml", ".toml", ".npy", ".npz", ".h5", ".hdf5", ".nc", ".parquet",
        ".pkl", ".snap", ".xml", ".fits")
# An answers file is known by its name, not its ending (.out, .log, none at all); only code and prose are left out.
NOT_ANSWERS = CODE + (".md", ".rst", ".adoc", ".html")
REGULAR = ("100644", "100755")


class BadConfig(Exception):
    pass


def read_config(raw: bytes | None) -> dict:
    """`.done-check.json` of the BASE branch. Every key is optional; a mistake stops the run rather than being guessed."""
    config = {"setup": [], "require_review": False, "minutes": None, "ai_review": "off", "stamp_history": None}
    if raw is None:
        return config
    try:
        given = json.loads(raw)
    except (ValueError, RecursionError) as exc:
        raise BadConfig(f"{CONFIG} on the base branch is not valid JSON: {exc}") from None
    good = {
        "setup": lambda v: isinstance(v, list) and all(
            (isinstance(c, str) and c.strip()) or (isinstance(c, list) and c and all(isinstance(w, str) for w in c))
            for c in v),
        "require_review": lambda v: isinstance(v, bool),
        "minutes": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool) and 0 < v < 10_000,
        "ai_review": lambda v: v in ("off", "advisory", "blocking"),
        "stamp_history": lambda v: isinstance(v, bool),
    }
    if not isinstance(given, dict):
        raise BadConfig(f"{CONFIG} on the base branch must be an object")
    bad = [k for k, v in given.items() if k not in good or not good[k](v)]
    if bad:
        raise BadConfig(f"{CONFIG} on the base branch: unknown key or wrong value: {', '.join(sorted(bad))}")
    return {**config, **given}


def claims_in(raw: bytes | None) -> dict:
    """{id: claim} for comparing only. The checker validates the file properly; here a bad one is simply empty."""
    try:
        claims = json.loads(raw or b"")["claims"]
        return {c["id"]: c for c in claims if isinstance(c, dict) and isinstance(c.get("id"), str)}
    except (ValueError, KeyError, TypeError, RecursionError):
        return {}


def refused(new_files: dict) -> list[str]:
    if CLAIMS not in new_files:
        return [f"{CLAIMS} is removed: nothing is claimed any more, so nothing is proven"]
    problems = []
    if new_files[CLAIMS][0] not in REGULAR:
        problems.append(f"{CLAIMS} is a link, not a file, so what is graded would not be what a reviewer reads")
    # The checker puts such a file back over the original before it starts: committed, it would swap the graded work.
    problems += [f"{p} is committed: the checker would grade it in place of the real file"
                 for p in new_files if p.endswith(".done_check_backup")]
    return problems


def needs_approval(old_files: dict, new_files: dict, old_claims: dict, new_claims: dict, read) -> list[str]:
    """`read(path)` gives the content of a file of the merged result, or None."""
    changed = {p for p in {*old_files, *new_files} if old_files.get(p) != new_files.get(p)}
    problems = [f"{p} ({what}) is changed or removed; the next pull request would be checked with the new one"
                for p, what in GUARD.items() if p in changed and p in old_files]
    problems += [f"{p} is changed or removed; by its name it holds expected answers" for p in sorted(changed & set(old_files))
                 if ANSWERS.search(p) and not p.lower().endswith(NOT_ANSWERS)]
    for path in sorted(changed - set(old_files)):
        top, _, rest = path.partition("/")
        module = top[:-3] if not rest and top.endswith(".py") else top if rest == "__init__.py" else None
        if module in SHADOWS:
            problems.append(f"new file {path} would be loaded in place of the real module {module!r} by a claim's command")
    for name, claim in new_claims.items():
        # The echo is asked about once, when the claim is new or edited. The data a claim rests on is asked about
        # whenever this change brings it, or leaving the claim's words alone would let its numbers be retyped unseen.
        source = echo_source(claim, changed, read) if claim != old_claims.get(name) else ""
        if source:
            problems.append(f"claim {name} only repeats its answer: the expected text is already written in {source}")
        elif data := broken_data(claim, changed):
            problems.append(f"claim {name} is shown to depend on {data} and on nothing else; that is a data file this change "
                            "brings, so nothing shows that its numbers were computed rather than typed in")
    return problems


def broken_data(claim: dict, changed: set) -> str:
    """The control is what a claim is seen to depend on. '' unless that is a data file this pull request adds or edits."""
    control = claim.get("control")
    path = control.get("file") if isinstance(control, dict) else None
    return path if isinstance(path, str) and path in changed and path.lower().endswith(DATA) else ""


def echo_source(claim: dict, changed: set, read) -> str:
    """Where a new or edited claim's evidence already stands word for word, so that nothing computes it: in the
    command itself, or in a data file this pull request adds or edits and the command reads. '' if neither.
    A narrow rule on purpose; it does not catch an invented script that prints an invented result."""
    evidence = [claim.get("expect")] + (claim["expect_all"] if isinstance(claim.get("expect_all"), list) else [])
    evidence = [e.strip() for e in evidence if isinstance(e, str) and e.strip()]
    pattern = claim.get("expect_regex") if isinstance(claim.get("expect_regex"), str) else None
    try:
        words = claim["cmd"] if isinstance(claim["cmd"], list) else shlex.split(claim["cmd"])
        control = claim.get("control", {}).get("file", "")
        words = [w for w in words if isinstance(w, str)]
    except (KeyError, ValueError, AttributeError, TypeError):
        return ""
    if not evidence and not pattern:
        return ""
    inline = next((words[i + 1] for i, w in enumerate(words[:-1]) if w in ("-c", "-e")), "")
    literals = re.findall(r"""(?<!\w)(?:'([^'\\]*)'|"([^"\\]*)")""", inline)
    printed = {(a or b).strip() for a, b in literals}
    if not pattern and all(e in printed for e in evidence):
        return "the command itself"
    mentioned = " ".join([*words, control if isinstance(control, str) else ""])
    for path in sorted(changed):
        if path in mentioned and not path.lower().endswith(CODE):
            raw = read(path)
            if raw is None:
                continue
            text = raw.decode("utf-8", "replace")
            lines = {ln.strip() for ln in text.splitlines()}
            tokens = set(re.split(r"[\s,;:=\[\]{}\"']+", text)) if inline else set()
            if all(e in lines or e in tokens for e in evidence) and (not pattern or any_line(pattern, text)):
                return path
    return ""


def any_line(pattern: str, text: str) -> bool:
    """Does a whole line match? The pattern is the author's, so it gets a process and five seconds, not our own time."""
    code = ("import re,sys,json; p,t=json.load(sys.stdin); "
            "sys.exit(0 if any(re.fullmatch(p, l.strip()) for l in t.splitlines()) else 3)")
    try:
        p = subprocess.run([sys.executable, "-I", "-c", code], input=json.dumps([pattern, text]).encode(),
                           capture_output=True, timeout=5, env={})
    except subprocess.TimeoutExpired:
        return True
    return p.returncode == 0
