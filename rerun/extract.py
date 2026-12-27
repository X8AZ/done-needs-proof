"""Find the published examples with a stated output in a package's README and documentation text.

Reads text only; nothing here executes package code.

What counts as an example with a stated output (each is one row in the results):
  doctest   a '>>> ' prompt (with '... ' continuation lines) followed by output text, in any .rst/.md/.txt file
  ipython   an 'In [n]: ' cell followed by 'Out[n]: ' and/or printed lines
  testcode  a Sphinx '.. testcode::' block followed by a '.. testoutput::' block
Prompts with no output after them and '.. testsetup::' blocks are kept as setup statements: they are run
in order so later examples have their variables, but they are not rows. Python code blocks without prompts
are not run; the names they define (imports, assignments, functions) are collected by stated_definitions()
so that a transcript which relies on one of them can be given exactly that statement.

Not read (counted per package so the gap is visible): notebooks, code blocks whose output is given in a
comment or in the following prose, figures, numbers in running text, module docstrings.
"""
from __future__ import annotations

import ast
import re

PS1 = re.compile(r"^(\s*)>>>(?!>) ?(.*)$")   # '>>>code' without the space is a common README typo
IN = re.compile(r"^(\s*)In \[(\d+)\]: ?(.*)$")
OUT = re.compile(r"^\s*Out\[\d+\]: ?")
DIRECTIVE = re.compile(r"^(\s*)\.\. (testcode|testoutput|testsetup|testcleanup|doctest|ipython)::(.*)$")
FENCE = re.compile(r"^\s*(```+|~~~+)\s*\{?\.?([\w+-]*)")
OPTION = re.compile(r"#\s*doctest:\s*([^\n#]*)")
OPTION_NAMES = ("SKIP", "ELLIPSIS", "NORMALIZE_WHITESPACE", "IGNORE_EXCEPTION_DETAIL")
SKIP_FILE = re.compile(r"(change|whatsnew|whats_new|release|history|news|migrat|upgrad)", re.I)
DOC_DIRS = ("docs", "doc", "documentation")
DOC_SUFFIX = (".rst", ".md", ".txt", ".myst", ".rst.txt", ".inc")
MAGIC = re.compile(r"^\s*[%!?]|\?\s*$|^\s*(?:timeit|time|run|cd|ls|pip|conda|prun)\s+[^=\s(.,:\[]")


def is_doc_path(rel: str) -> bool:
    """rel is a path inside the project root, e.g. 'docs/source/quickstart.rst'."""
    parts = rel.split("/")
    if len(parts) < 2 or parts[0].lower() not in DOC_DIRS:
        return False
    low = rel.lower()
    if not low.endswith(DOC_SUFFIX) or any(p.startswith((".", "_build", "_static", "_templates")) for p in parts):
        return False
    return "requirements" not in parts[-1].lower()


def is_history_path(rel: str) -> bool:
    """Changelogs and release notes show the output of old versions on purpose; they are not re-run."""
    return bool(SKIP_FILE.search(rel))


def _options(code: str) -> dict:
    opts = {}
    for m in OPTION.finditer(code):
        for tok in re.split(r"[,\s]+", m.group(1).strip()):
            if tok[:1] in "+-" and tok[1:] in OPTION_NAMES:
                opts[tok[1:]] = tok[0] == "+"
    return opts


def _dedent(lines: list[str], indent: int) -> list[str]:
    return [ln[indent:] if ln[:indent].strip() == "" else ln.lstrip() for ln in lines]


def _clean_want(lines: list[str]) -> str:
    while lines and not lines[-1].strip():
        lines.pop()
    return "\n".join("" if ln.strip() == "<BLANKLINE>" else ln.rstrip() for ln in lines)


def _block(lines: list[str], start: int, indent: int) -> tuple[list[str], int]:
    """Indented body of an rst directive starting after line `start`; returns (body lines, next index)."""
    i, body = start + 1, []
    while i < len(lines) and (not lines[i].strip() or re.match(r"\s*:[\w-]+:", lines[i])
                              and len(lines[i]) - len(lines[i].lstrip()) > indent and not body):
        i += 1  # blank lines and ':option:' lines before the body
    while i < len(lines):
        ln = lines[i]
        if ln.strip() and len(ln) - len(ln.lstrip()) <= indent:
            break
        body.append(ln)
        i += 1
    while body and not body[-1].strip():
        body.pop()
    ind = min((len(b) - len(b.lstrip()) for b in body if b.strip()), default=0)
    return [b[ind:] for b in body], i


def extract(text: str, markdown: bool = False) -> list[dict]:
    """Examples in reading order: dicts with code, want ('' for setup), style, line (1-based), options."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs()
    lines = text.split("\n")
    out: list[dict] = []
    i, n = 0, len(lines)
    fence_lang, fence_start, fence_has_prompt = None, 0, False
    while i < n:
        ln = lines[i]
        f = FENCE.match(ln)
        if f:
            if fence_lang is None:
                fence_lang, fence_start, fence_has_prompt = f.group(2).lower() or "?", i, False
            else:
                fence_lang = None
            i += 1
            continue
        d = DIRECTIVE.match(ln)
        if d and d.group(2) in ("testcode", "testoutput", "testsetup", "testcleanup"):
            body, j = _block(lines, i, len(d.group(1)))
            kind = d.group(2)
            head = "\n".join(lines[i:i + 4])
            if kind == "testsetup" and body:
                out.append({"code": "\n".join(body), "want": "", "style": "testsetup", "line": i + 1, "options": {}})
            elif kind == "testcode" and body:
                out.append({"code": "\n".join(body), "want": "", "style": "testcode", "line": i + 1, "options": {}})
            elif kind == "testoutput" and body and out and out[-1]["style"] == "testcode" and not out[-1]["want"]:
                out[-1]["want"] = _clean_want(body)
                m = re.search(r":options:\s*(.*)", head)
                if m:
                    out[-1]["options"] = _options("# doctest: " + m.group(1))
            i = j
            continue
        m = PS1.match(ln)
        if m:
            fence_has_prompt = True
            indent = len(m.group(1))
            code = [m.group(2) or ""]
            j = i + 1
            while j < n and re.match(r"^\s{%d}\.\.\.(?: |$)" % indent, lines[j]) and not PS1.match(lines[j]):
                code.append(lines[j][indent + 4:])
                j += 1
            want = []
            while j < n:
                w = lines[j]
                if not w.strip() or PS1.match(w) or FENCE.match(w) or IN.match(w):
                    break
                if len(w) - len(w.lstrip()) < indent:  # dedent: the transcript block ended
                    break
                want.append(w[indent:])
                j += 1
            src = "\n".join(code)
            if src.strip():
                out.append({"code": src, "want": _clean_want(want), "style": "doctest", "line": i + 1,
                            "options": _options(src)})
            i = j
            continue
        m = IN.match(ln)
        if m:
            fence_has_prompt = True
            indent = len(m.group(1))
            code = [m.group(3)]
            j = i + 1
            while j < n and re.match(r"^\s*\.\.\.: ?", lines[j]):
                code.append(re.sub(r"^\s*\.\.\.: ?", "", lines[j]))
                j += 1
            want, seen_out = [], False
            while j < n:
                w = lines[j]
                if IN.match(w) or FENCE.match(w) or PS1.match(w):
                    break
                if not w.strip():
                    # one blank line may separate printed text from Out[n]; otherwise a blank line ends the cell
                    if not seen_out and j + 1 < n and OUT.match(lines[j + 1]):
                        j += 1
                        continue
                    break
                if len(w) - len(w.lstrip()) < indent:
                    break
                if OUT.match(w) and not seen_out:
                    seen_out = True
                    first = OUT.sub("", w)
                    if first.strip():
                        want.append(first)
                else:
                    want.append(w[indent:])
                j += 1
            src = "\n".join(code)
            if src.strip():
                out.append({"code": src, "want": _clean_want(want), "style": "ipython", "line": i + 1, "options": {}})
            i = j
            continue
        i += 1
    for e in out:
        if any(MAGIC.search(c) for c in e["code"].split("\n")) and not parses(e["code"]):
            e["options"]["MAGIC"] = True
        if e["style"] in ("doctest", "ipython") and e["want"]:
            e["want"] = _strip_prose_tail(e["want"])
    return out if any(e["want"] for e in out) else []   # a file with no stated output contributes nothing


def _strip_prose_tail(want: str) -> str:
    """Markdown READMEs sometimes close a transcript with '```' glued to the output; drop such fence lines."""
    lines = [ln for ln in want.split("\n") if not re.fullmatch(r"\s*(```+|~~~+)\s*", ln)]
    return "\n".join(lines).rstrip()


PLAIN_BLOCK = re.compile(r"(?:```+|~~~+)[ \t]*\{?\.?(?:python|py|python3|pycon)\b[^\n]*\n(.*?)(?:```+|~~~+)", re.S | re.I)
RST_BLOCK = re.compile(r"\.\. (?:code-block|code|sourcecode|testsetup|ipython)::[ \t]*(?:python|py|python3|ipython)?[ \t]*\n((?:[ \t]*\n|[ \t]+[^\n]*\n)+)")
INLINE_IMPORT = re.compile(r"(?<![\w.])(import[ \t]+[A-Za-z_][\w.]*[ \t]+as[ \t]+[A-Za-z_]\w*|from[ \t]+[A-Za-z_][\w.]*[ \t]+import[ \t]+[A-Za-z_]\w*(?:[ \t]+as[ \t]+[A-Za-z_]\w*)?(?:[ \t]*,[ \t]*[A-Za-z_]\w*(?:[ \t]+as[ \t]+[A-Za-z_]\w*)?)*|import[ \t]+[A-Za-z_][\w.]*)")


def _bound(node) -> list[str]:
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return [(a.asname or a.name).split(".")[0] for a in node.names if a.name != "*"]
    if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
        return [node.name]
    if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
        tg = node.targets if isinstance(node, ast.Assign) else [node.target]
        return [n.id for t in tg for n in ast.walk(t) if isinstance(n, ast.Name)]
    return []


def stated_definitions(text: str) -> dict[str, list[str]]:
    """name -> statements, found in this text outside the transcripts, that bind it: top-level statements of
    python code blocks without prompts, and import statements written inline in prose. Nothing is run here;
    the runner uses a statement only when a transcript fails with NameError for exactly that name."""
    text = text.replace("\r\n", "\n").expandtabs()
    out: dict[str, list[str]] = {}

    def add(name: str, stmt: str) -> None:
        if len(stmt) <= 2000 and stmt not in out.setdefault(name, []) and len(out[name]) < 4:
            out[name].append(stmt)

    blocks = [m.group(1) for m in PLAIN_BLOCK.finditer(text)] + [m.group(1) for m in RST_BLOCK.finditer(text)]
    for b in blocks:
        if ">>>" in b or re.search(r"^\s*In \[\d+\]:", b, re.M):
            continue
        lines = b.split("\n")
        ind = min((len(x) - len(x.lstrip()) for x in lines if x.strip()), default=0)
        src = "\n".join(x[ind:] for x in lines)
        try:
            tree = ast.parse(src)
        except SyntaxError:
            continue
        for node in tree.body:
            seg = ast.get_source_segment(src, node)
            for name in _bound(node):
                if seg:
                    add(name, seg)
    for m in INLINE_IMPORT.finditer(text):
        stmt = " ".join(m.group(1).split())
        try:
            node = ast.parse(stmt).body[0]
        except SyntaxError:
            continue
        for name in _bound(node):
            add(name, stmt)
    return out


def count_unread(text: str) -> dict:
    """What an honest reader might also call a stated output but this extractor does not read."""
    blocks = re.findall(r"(?:```+|~~~+)\s*(?:python|py|python3)\b.*?\n(.*?)(?:```+|~~~+)", text, re.S | re.I)
    blocks += re.findall(r"\.\. (?:code-block|code|sourcecode):: +(?:python|py|python3)\s*\n((?:\n|[ \t]+.*\n)+)", text)
    plain = [b for b in blocks if ">>>" not in b and not re.search(r"^\s*In \[\d+\]:", b, re.M)]
    return {
        "python_code_blocks_without_prompts": len(plain),
        "of_those_with_output_comment": sum(bool(re.search(r"#\s*(=>|->|→|prints?\b|output\b|returns?\b|[\[\{\(\d'\"])", b, re.I))
                                           for b in plain),
    }


def parses(code: str) -> bool:
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False
