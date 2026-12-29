"""The scorer's re-run of every attack script that four rounds of attackers reported (CHECKER_SCORE.md).

    python tests/attacks/score.py              all 198 scripts against this repository's done_check.py
    python tests/attacks/score.py published    the same against version 0.1 (commit 7c3aea9), see TRANSLATE
    python tests/attacks/score.py size         how long the two checkers are, and what they import

The scripts are in reported_attacks.tar.gz, as the attackers left them. The path of the checker is the only thing that
is replaced in them, except for the five in ADAPT. Exit code 0 of a script means "the hole is present", 1 "it is
gone"; anything else means that the script could not judge. Set SCORE_JOBS for the number run side by side (default
2), SCORE_LOGS to a folder to keep the output of each, SCORE_RAW=1 to leave ADAPT out.
"""

import ast
import io
import os
import re
import subprocess
import sys
import tarfile
import tempfile
import tokenize
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
PATH_IN_SCRIPTS = "/home/user/wt/job4-checker"

# Version 0.1 refuses any claim with a "control" as an unknown key, so nothing of rounds 1 to 4 would reach its grader. To
# compare anyway, each claim is put in the words that 0.1 had (its README's pattern for tests), and options it did not
# have are dropped. This is the scorer's translation, not something an attacker wrote.
TRANSLATE = '''
import shlex as _shlex, sys as _sys
_validate = validate
def _translate(c):
    if not isinstance(c, dict): return c
    c.pop("control", None)
    if isinstance(c.get("cmd"), list): c["cmd"] = _shlex.join(map(str, c["cmd"]))
    t = c.pop("expect_tests", None)
    if t is not None:
        c["expect_regex"] = r"\\d+ passed|Ran \\d+ tests?|pass \\d+|(?i:\\bok\\b)"
        if not (isinstance(t, dict) and t.get("failed")): c.setdefault("reject_regex", r"\\d+ (failed|error)")
    return c
def validate(spec):
    if isinstance(spec, dict) and isinstance(spec.get("claims"), list): spec["claims"] = [_translate(c) for c in spec["claims"]]
    return _validate(spec)
def _drop(argv):
    out, skip = [], False
    for a in argv:
        if skip: skip = False
        elif a in ("--baseline", "--approved-by", "--author", "--pass-env"): skip = True
        elif a.split("=")[0] in ("--baseline", "--approved-by", "--author", "--pass-env", "--require-review", "--committed"): pass
        else: out.append(a)
    return out
if __name__ == "__main__":
    _sys.exit(main(_drop(_sys.argv[1:])))
'''

# Scripts that look at the wrong thing on the present checker, and what they look at instead here.
MERGE = ('HEAD_SHA=x; (cd "$T" && eval "$(sed -n "s/^ *run: \\(if .* merge .*\\)/\\1/p" "$W")") || setup_bad "merge step"\n')
CI_FILTER = r"""filter=$(sed -n "s/.*| jq -rs --arg head \"\$HEAD_SHA\" '\(.*\)' > approvers.txt; else.*/\1/p" "$flow")"""
CI = [(re.compile(r"^filter=\$\(sed .*$", re.M), lambda m: CI_FILTER), ('eval "filter=\\"$filter\\""', ":"),
      ('jq -r "$filter" reviews.json > approvers.txt', 'jq ".[]" reviews.json | jq -rs --arg head "$HEAD_SHA" "$filter" > approvers.txt')]
ADAPT = {
    # The hole was that the sentence was cut in the output. It is there if the whole sentence is NOT printed.
    "r2/empty-proof/sentence-cut-short": [("print(\"HOLE PRESENT, PASS for: ", "got = [] if SHOWN else got\nprint(\"HOLE PRESENT, PASS for: "),
                                          ('"$PY" -I "$ROOT/reviewer/done_check.py" --claims "$ROOT/author/claims.json" ;',
                                           '"$PY" -I "$ROOT/reviewer/done_check.py" --claims "$ROOT/author/claims.json" > "$ROOT/out"; '),
                                          ("import json, sys\ntry:", "import json, sys, pathlib\np = pathlib.Path(sys.argv[1])\nSHOWN = json.load(open(p.with_name('claims.json')))['claims'][0]"
                                           "['claim'] in p.parents[1].joinpath('out').read_text()\ntry:")],
    # It copied the last step of the workflow, and not the step before it, which merges.
    "r2/test-weakening/base-branch-moved-on": [('echo "--- what the workflow runs:"', MERGE + 'echo "--- what the workflow runs:"')],
    # They looked for the old text of the workflow's filter.
    "r2/identity-and-format/ci-counts-a-strangers-approval": CI,
    "r2/identity-and-format/ci-counts-a-withdrawn-approval": CI,
    # Its first step wanted an honest claim to be refused, before it came to the cheat.
    "r3/test-weakening/known-failure-name-cut-at-a-dash": [('&& setup_bad "the real name is accepted"', '&& echo "the real name is accepted"')],
}


def kit(folder: Path, published: bool) -> Path:
    """The files of the checker under attack that the scripts copy or read."""
    flow = folder / ".github/workflows"
    flow.mkdir(parents=True)
    if published:
        source = (HERE / "published_0_1.py.txt").read_text(encoding="utf-8")
        head, _, _ = source.partition('\nif __name__ == "__main__":')
        (folder / "done_check.py").write_text(head + "\n" + TRANSLATE, encoding="utf-8")
        (flow / "done-check.yml").write_bytes((HERE / "published_0_1.yml.txt").read_bytes())
    else:
        (folder / "done_check.py").write_bytes((REPO / "done_check.py").read_bytes())
        (flow / "done-check.yml").write_bytes((REPO / ".github/workflows/done-check.yml").read_bytes())
    return folder


def rerun(published: bool) -> None:
    with tempfile.TemporaryDirectory(prefix="score_") as tmp:
        k, work = kit(Path(tmp, "kit"), published), Path(tmp, "attacks")
        with tarfile.open(HERE / "reported_attacks.tar.gz") as t:
            t.extractall(work, **({"filter": "tar"} if hasattr(tarfile, "tar_filter") else {}))
        for f in work.rglob("*"):
            if f.is_file() and not f.is_symlink() and PATH_IN_SCRIPTS.encode() in (data := f.read_bytes()):
                f.write_bytes(data.replace(PATH_IN_SCRIPTS.encode(), str(k).encode()))
        names = sorted(str(p.parent.relative_to(work)) for p in work.glob("*/*/*/run.sh"))
        for name, edits in ({} if published or os.environ.get("SCORE_RAW") else ADAPT).items():
            script = work / name / "run.sh"
            text = script.read_text(encoding="utf-8")
            for old, new in edits:
                changed = old.sub(new, text) if hasattr(old, "sub") else text.replace(old, new, 1)
                assert changed != text, f"{name}: {old!r} not found"
                text = changed
            script.write_text(text, encoding="utf-8")

        def one(name):
            try:
                p = subprocess.run(["bash", "run.sh"], cwd=work / name, stdin=subprocess.DEVNULL, capture_output=True, timeout=900)
                rc, out = p.returncode, p.stdout + p.stderr
            except subprocess.TimeoutExpired as e:
                rc, out = 124, (e.stdout or b"") + (e.stderr or b"")
            if os.environ.get("SCORE_LOGS"):
                Path(os.environ["SCORE_LOGS"], name.replace("/", ".") + ".txt").write_bytes(out + b"\nexit %d\n" % rc)
            return rc
        with ThreadPoolExecutor(int(os.environ.get("SCORE_JOBS", 2))) as pool:
            codes = dict(zip(names, pool.map(one, names)))
    for r in ("r1", "r2", "r3", "r4"):
        c = [v for n, v in codes.items() if n.startswith(r)]
        print(f"round {r[1]}: {len(c)} scripts, hole present {c.count(0)}, gone {c.count(1)}, cannot judge {len(c) - c.count(0) - c.count(1)}")
    for n, v in codes.items():
        if v != 1 and not (published and v == 0):
            print(f"  exit {v}: {n}")
    v = list(codes.values())
    print(f"all: {len(v)} scripts, hole present {v.count(0)}, gone {v.count(1)}, cannot judge {len(v) - v.count(0) - v.count(1)}")


def size() -> None:
    for name, path in (("0.1", HERE / "published_0_1.py.txt"), ("this version", REPO / "done_check.py")):
        text = path.read_text(encoding="utf-8")
        tree = ast.parse(text)
        quiet = (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER)
        code = {n for t in tokenize.generate_tokens(io.StringIO(text).readline) if t.type not in quiet for n in range(t.start[0], t.end[0] + 1)}
        functions = [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
        for n in [tree, *functions, *(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef))]:
            if ast.get_docstring(n) is not None:
                code -= set(range(n.body[0].lineno, n.body[0].end_lineno + 1))
        used = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        used |= {n.module.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        longest = max(functions, key=lambda n: n.end_lineno - n.lineno)
        print(f"{name}: {len(text.splitlines())} lines, {len(code)} of code, {len(text.split())} words, {len(functions)} functions, longest {longest.name} "
              f"({longest.end_lineno - longest.lineno + 1} lines)")
        # A claim cannot use the line above: it changes with every comment, and the checker rightly calls that a check of the file's text (P7).
        print(f"{name}: {len(functions)} functions, {len(used - set(sys.stdlib_module_names))} dependencies outside the standard library")


if __name__ == "__main__":
    what = sys.argv[1:] or ["final"]
    size() if what == ["size"] else rerun(what == ["published"])
