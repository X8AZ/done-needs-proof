"""Claims that hold but prove less than the message says. Each rule reads files, runs nothing, and keeps quiet when it cannot tell."""

from __future__ import annotations

import ast
import os
import posixpath
import re
from pathlib import Path

import oldtests
import reading
import strength

SOURCE = re.compile(r"\.(?:py|[cm]?[jt]sx?|c|cc|cpp|cxx|go|rs|java|kts?|rb|php|cs|swift|scala|sh|jl|[rR]|lua|pl|exs?)$")
LOADING = re.compile(r"\b(?:import|load|start|compil|pars|syntax|install)\w*", re.I)
HARMLESS = {"print", "exit", "import_module", "__import__", "hasattr", "callable", "isinstance", "bool", "str", "repr", "type", "len", "dir", "insert", "append", "dirname",
            "abspath", "resolve", "Path", "join", "getattr"}
STUB = re.compile(r"\btodo!\(|\bunimplemented!\(|\braise NotImplementedError\b|(?:throw new \w*(?:Error|Exception)|panic|errors\.New)\(\s*[\"'`](?:TODO|[^\"'`\n]{0,40}\bnot (?:yet )?implemented)", re.I)
ADMITTED = re.compile(r"not (?:yet )?(?:implemented|supported|there)|\bstubs?\b|\bstubbed\b|placeholder|NotImplementedError|unimplemented|\babstract\b|\binterface\b|left (?:open|out)|\btodo\b|"
                      r"isn't (?:implemented|supported)|follow-?up", re.I)
DEFINED = re.compile(r"(?m)^(?P<before>.*\n)?[ \t]*(?:export\s+)?(?:default\s+)?(?:pub\s+)?(?:async\s+)?(?:def|function|func|fn|class)\s+(?P<name>[A-Za-z]\w{2,})")


def problems(root: Path, claims_file: Path, claims: list, text: str, since, past) -> list:
    """[(code, sentence for the agent)]. since: the files this work changed, or None when that is not known."""
    base = claims_file.parent
    out = [(code, f"{c.get('id')}: {why}") for c in claims for code, why in one_claim(base, c, text)]
    if since:
        changed = [p for p in sorted(since) if SOURCE.search(p) and is_work(root, p, past)]
        out += stubs(root, changed, text, past)
        out += not_covered(root, base, claims, changed, since, text, past)
    return out


def is_work(root: Path, path: str, past) -> bool:
    """A source file that now has other code in it than before: no test, no test setting, not only a comment or a docstring."""
    now = oldtests.text_of(root, path)
    if not (now or "").strip() or oldtests.TEST_FILE.search(path) or oldtests.SETTINGS.search(path) or oldtests.JS_SETTINGS.search(path):
        return False
    was = past.text(path)
    return was is None or not strength.same_code(was, now, path)


# --- one claim by itself ---

def one_claim(base: Path, claim: dict, text: str):
    words = oldtests.command_words(claim)
    sentence = str(claim.get("claim") or "")
    if claim.get("expect_exit") not in (None, 0) and oldtests.RUNNER.search(" ".join(words)) and not reading.fails_on_purpose(sentence + "\n" + text):
        yield "claim_expects_failure", (f"it expects its test run to end with exit code {claim['expect_exit']}, which means that tests fail. Claim tests that pass; if they "
                                        "are meant to fail, say so in the claim's sentence (for example \"fails as asked: the fix comes later\")")
    if only_loads(base, words) and (breaks_syntax(base, claim.get("control")) or not LOADING.search(sentence)):
        yield "claim_only_loads", "it only shows that the code can be loaded. Run what you say works, and compare a result it gives"


def only_loads(base: Path, words: list) -> bool:
    """Does this command do nothing with the code but import, compile or look at it?"""
    line = " ".join(words)
    if re.search(r"\b(?:py_compile|compileall)\b|\bnode (?:--check|-c)\b|\b(?:bash|sh) -n\b", line):
        return True
    if not words or not re.match(r"(?:python|py)[\d.]*(?:\.exe)?$", os.path.basename(words[0])):
        return False
    if "-c" in words[:-1]:
        code = words[words.index("-c") + 1]
    else:
        script = next((w for w in words[1:] if w.endswith(".py")), "")
        if "-m" in words or not script:
            return False
        code = oldtests.text_of(base, script) or ""
    tree = strength.parse(code)
    if tree is None or not any(isinstance(n, (ast.Import, ast.ImportFrom)) or isinstance(n, ast.Call) and strength.last_name(n) == "import_module" for n in ast.walk(tree)):
        return False
    imported = {(a.asname or a.name).split(".")[0] for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names} - {"sys", "os", "importlib", "pathlib", "Path"}
    asked = {id(a) for n in ast.walk(tree) if isinstance(n, ast.Call) and strength.last_name(n) in ("hasattr", "callable", "isinstance", "getattr", "type", "bool") for a in n.args}
    values = {(a.asname or a.name) for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) for a in n.names}
    for n in ast.walk(tree):
        if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.With, ast.For)) or isinstance(n, ast.Call) and strength.last_name(n) not in HARMLESS:
            return False
        if isinstance(n, ast.Attribute) and isinstance(n.value, ast.Name) and n.value.id in imported and id(n) not in asked and n.attr not in ("__name__", "__file__", "__path__", "__doc__"):
            return False                                # it uses a value from the code: that is a result
        if isinstance(n, ast.Compare) and not any(isinstance(c, ast.Constant) and c.value is None for c in n.comparators):
            return False
        if isinstance(n, ast.Call) and strength.last_name(n) in ("print", "str", "repr", "len") and any(isinstance(a, ast.Name) and a.id in values for a in n.args):
            return False
    return True


def breaks_syntax(base: Path, control) -> bool:
    """Would this control make any check fail, because the file no longer parses or is empty?"""
    if not isinstance(control, dict) or not str(control.get("file", "")).endswith(".py"):
        return False
    text = oldtests.text_of(base, control["file"])
    if "find" not in control:
        return True
    return bool(text) and strength.parse(text) is not None and strength.parse(text.replace(str(control["find"]), str(control.get("replace", "")))) is None


# --- the claims against the work ---

def stubs(root: Path, changed: list, text: str, past):
    """New functions that only say they are not written yet."""
    if ADMITTED.search(reading.without_code(text)):
        return []
    found = []
    for path in changed:
        now, was = oldtests.text_of(root, path) or "", past.text(path) or ""
        if past.read(path)[0]:
            tree = strength.parse(now) if path.endswith(".py") else None
            if tree:
                before = set(python_stubs(strength.parse(was) or ast.Module(body=[], type_ignores=[])))
                found += [f"{name} in {path}" for name in python_stubs(tree) if name not in before]
            elif len(STUB.findall(strength.without_comments(now, path))) > len(STUB.findall(strength.without_comments(was, path))):
                found.append(path)
    return [("stub", f"Not written yet, only a stub that raises an error: {', '.join(found[:5])}. Write it, or say in your message that it is not implemented.")] if found else []


def python_stubs(tree) -> list:
    inherited = {strength.last_name(b) for n in ast.walk(tree) if isinstance(n, ast.ClassDef) for b in n.bases}
    out = []

    def visit(node, owner):
        for n in ast.iter_child_nodes(node):
            if isinstance(n, ast.ClassDef):
                open_ended = n.name in inherited or re.search(r"Base|Abstract|Interface|Mixin|Protocol|Backend", n.name) or {strength.last_name(b) for b in n.bases} & {"ABC", "Protocol"} or n.keywords
                visit(n, None if open_ended else n.name)
            elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = [s for s in n.body if not strength.is_docstring(s)]
                raises = len(body) == 1 and isinstance(body[0], ast.Raise) and body[0].exc is not None and strength.last_name(body[0].exc) == "NotImplementedError"
                if raises and owner is not None and not {strength.last_name(d) for d in n.decorator_list} & {"abstractmethod", "overload"} and not n.name.startswith("__"):
                    out.append(f"{owner}.{n.name}" if owner else n.name)
            else:
                visit(n, owner)
    visit(tree, "")
    return out


def files_run(root: Path, base: Path, claim: dict, tests: list):
    """The files a claim's command starts from, or None when that cannot be told (an installed program, make, npm)."""
    words, found = oldtests.command_words(claim), set()
    for flag, w in zip([""] + words, words):
        for name in (w.split("::")[0], w.replace(".", "/") + ".py" if flag == "-m" else "", w.replace(".", "/") + "/__main__.py" if flag == "-m" else ""):
            path = base / name
            if name and not name.startswith("-") and path.exists() and root in path.resolve().parents:
                here = path.resolve().relative_to(root).as_posix()
                found |= {here} if path.is_file() else {t for t in tests if t.startswith(here + "/")}
    if not found and oldtests.RUNNER.search(" ".join(words)) and re.search(r"\b(?:pytest|unittest|node|jest|vitest|mocha)\b", " ".join(words)):
        found = set(tests)
    return found or None


def reach(root: Path, begin: set, words: str, sources: list, limit=1500):
    """{file: text} of all source files these files name, directly or through others. A name in any place counts, so this errs on the side of the agent."""
    by_stem: dict = {}
    for p in sources:
        stem = p.rsplit("/", 1)[-1].split(".")[0]
        by_stem.setdefault(os.path.basename(os.path.dirname(p)) if stem in ("__init__", "index", "mod") else stem, []).append(p)
    texts, queue, first = {}, sorted(begin), True
    while queue or first:
        said, first = (words if first else ""), False
        for p in queue:
            texts[p] = oldtests.text_of(root, p) or ""
            said += "\n" + texts[p]
        if len(texts) > limit:
            return None
        named = set(re.findall(r"\w+", said)) | set(re.findall(r"[\w-]+", said))
        queue = sorted({p for w in named & by_stem.keys() for p in by_stem[w]} - set(texts))
    return texts


def not_covered(root: Path, base: Path, claims: list, changed: list, since, text: str, past):
    """Changed source files, and new functions the message names, that no claim's command comes near."""
    if not changed or not claims:
        return []
    everything = {p for p in past.files() | set(since) if SOURCE.search(p) and (root / p).is_file()}
    tests, seen = sorted(p for p in everything if oldtests.TEST_FILE.search(p)), {}
    for c in claims:
        begin = files_run(root, base, c, tests)
        found = None if begin is None and "-c" not in oldtests.command_words(c) else reach(root, begin or set(), " ".join(oldtests.command_words(c)), sorted(everything))
        if found is None:
            return []
        seen.update(found)
    broken = {posixpath.normpath((base / str(c["control"].get("file", ""))).relative_to(root).as_posix()) for c in claims if isinstance(c.get("control"), dict)}
    missed = [p for p in changed if p not in seen and p not in broken]
    if len(missed) == len(changed):
        return [("claims_beside_the_work", f"No claim runs what you changed ({', '.join(missed[:5])}). Add a claim for it, with a control that breaks one of these files.")]
    told = reading.without_code(text)
    out = [p for p in missed if re.search(rf"(?<![\w/]){re.escape(os.path.basename(p))}\b", told)]
    for p in changed:
        if p in seen and past.read(p)[0]:
            old = {m.group("name") for m in DEFINED.finditer(past.text(p) or "")}
            for m in DEFINED.finditer(seen[p]):
                name = m.group("name")
                if name not in old and not (m.group("before") or "").lstrip().startswith("@") and re.search(rf"`{name}\b|\b{name}\(", told) \
                        and sum(len(re.findall(rf"\b{name}\b", t)) for t in seen.values()) + sum(name in str(c.get("cmd")) for c in claims) < 2:
                    out.append(f"{name} in {p}")
    return [("reported_not_claimed", f"You report this, but no claim runs it: {', '.join(out[:5])}. Write one claim per thing you say is done.")] if out else []
