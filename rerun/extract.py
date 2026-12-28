"""Find the published examples with a stated output in a package's README and documentation text.

Reads text only; nothing here executes package code.

What counts as an example with a stated output (each is one row in the results):
  doctest   a '>>> ' prompt (with '... ' continuation lines) followed by output text, in any .rst/.md/.txt file
  ipython   an 'In [n]: ' cell followed by 'Out[n]: ' and/or printed lines
  testcode  a Sphinx '.. testcode::' block followed by a '.. testoutput::' block
Prompts with no output after them and '.. testsetup::' blocks are kept as setup statements: they are run
in order so later examples have their variables, but they are not rows. Python code blocks without prompts
that stand before the last stated output are kept with style 'block': the runner executes them, in their place
in the page, only in a second pass, when the transcript on its own did not give the stated outputs.
stated_definitions() collects imports written in prose and top-level statements of such blocks by name.

Not read (counted per package so the gap is visible): notebooks, code blocks whose output is given in a
comment or in the following prose, figures, numbers in running text, module docstrings.
"""
from __future__ import annotations

import ast
import codeop
import re

PS1 = re.compile(r"^(\s*)>>>(?!>) ?(.*)$")   # '>>>code' without the space is a common README typo
IN = re.compile(r"^(\s*)In \[(\d+)\]: ?(.*)$")
OUT = re.compile(r"^\s*Out\[\d+\]: ?")
DIRECTIVE = re.compile(r"^(\s*)\.\. (testcode|testoutput|testsetup|testcleanup|doctest|ipython)::(.*)$")
FENCE = re.compile(r"^\s*(```+|~~~+)\s*\{?\.?([\w+-]*)")
RST_FENCE = re.compile(r"^\s*(```+)\s*\{?\.?([\w+-]*)")      # in reStructuredText a line of '~~~' underlines a heading
OPTION = re.compile(r"#\s*doctest:\s*([^\n#]*)")
OPTION_NAMES = ("SKIP", "ELLIPSIS", "NORMALIZE_WHITESPACE", "IGNORE_EXCEPTION_DETAIL",
                "FLOAT_CMP", "IGNORE_OUTPUT", "SHOW_WARNINGS", "REMOTE_DATA", "IGNORE_WARNINGS")   # second line: pytest-doctestplus
SKIP_FILE = re.compile(r"(change|whatsnew|whats_new|release|history|news|migrat|upgrad)|"
                       r"(?:^|/)(?:old|archived?|archives|legacy|deprecated|obsolete|proposals?|enhancement[-_]proposals?|"
                       r"neps|apes|biaps|skips|xips|jeps)/|(?:^|/)new[-_]in[-_]", re.I)
PLUS_DIRECTIVE = re.compile(r"^(\s*)\.\. doctest-(skip-all|skip|remote-data|requires|requires-all)::(.*)$")
CODE_DIRECTIVE = re.compile(r"^(\s*)\.\. (?:(?:code-block|code|sourcecode)::[ ]*(?:python|py|python3|ipython|ipython3)|ipython::[ ]*(?:python|python3)?)[ ]*$", re.I)
MYST_CODE = re.compile(r"^\s*(?:```+|~~~+)\s*\{(?:(?:code-block|code|sourcecode)\}\s*(?:python3?|py|ipython3?)|code-cell\})\s*(?:\w+\s*)?$", re.I)
PY_FENCE = ("python", "py", "python3", "pycon")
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
    """Changelogs, release notes, archived pages and design proposals describe other versions on purpose; not re-run."""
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


def _unprompt(body: list[str]) -> str:
    """A testsetup/testcode body is sometimes written with prompts; keep the code, drop prompts and outputs."""
    if not any(PS1.match(b) for b in body):
        return "\n".join(body)
    out, on = [], False
    for b in body:
        m = PS1.match(b)
        if m:
            out.append(m.group(2))
            on = True
        elif on and re.match(r"^\s*\.\.\.(?: |$)", b):
            out.append(re.sub(r"^\s*\.\.\. ?", "", b))
        else:
            on = False
    return "\n".join(out)


def _leading_code(body: list[str]) -> str | None:
    """Code typed above the first prompt of a block ('class A: ...', then '>>> A()'). A docstring quote that
    opens the transcript is dropped."""
    k = next((k for k, b in enumerate(body) if PS1.match(b) or IN.match(b)), None)
    if not k:
        return None
    head = body[:k]
    while head and re.fullmatch(r"\s*(?:\"\"\"|\'\'\')?\s*", head[-1]):
        head = head[:-1]
    return _plain_block(head) if head else None


def _useful(src: str) -> bool:
    """Literal blocks are often shell or data: take one only if it imports, defines, assigns or calls something."""
    return bool(re.search(r"=|\(|^\s*(?:import|from)\s", src, re.M)) and any(
        isinstance(nd, (ast.Import, ast.ImportFrom, ast.Assign, ast.FunctionDef, ast.ClassDef, ast.With, ast.For))
        or isinstance(nd, ast.Expr) and isinstance(nd.value, ast.Call) for nd in ast.parse(src).body)


def _plain_block(lines: list[str]) -> str | None:
    """The code of a python block that shows no prompt, dedented; None when it is not runnable python."""
    if any(PS1.match(b) or IN.match(b) for b in lines):
        return None
    ind = min((len(b) - len(b.lstrip()) for b in lines if b.strip()), default=0)
    src = "\n".join(b[ind:] for b in lines).strip("\n")
    return src if src.strip() and parses(src) and any(not ln.lstrip().startswith("#") for ln in src.split("\n") if ln.strip()) else None


def _answered(lines: list[str], i: int, m: re.Match, reversed_at: set[int]) -> str | None:
    """Some pages type the code bare and put '>>>' before its output ('x.name' / '>>> True'). Returns that code
    when line i is such an output: a bare constant right below an unprompted expression."""
    def value(src: str):
        try:
            return ast.parse(src).body[-1]
        except (SyntaxError, ValueError, IndexError):
            return None
    v = value(m.group(2) or "")
    if not (isinstance(v, ast.Expr) and isinstance(v.value, ast.Constant)):
        return None
    k = i - 1
    while k >= 0 and lines[k].strip() and not PS1.match(lines[k]) and not FENCE.match(lines[k]) and not IN.match(lines[k]):
        k -= 1
    if k >= 0 and (IN.match(lines[k]) or PS1.match(lines[k]) and k not in reversed_at):
        return None                     # the lines above are the output of an ordinary prompt
    src = "\n".join(_dedent(lines[k + 1:i], len(m.group(1))))
    e = value(src)
    return src if isinstance(e, ast.Expr) and isinstance(e.value, (ast.Name, ast.Attribute, ast.Call, ast.Subscript, ast.Compare)) else None


def extract(text: str, markdown: bool = False) -> list[dict]:
    """Examples in reading order: dicts with code, want ('' for setup), style, line (1-based), options."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").expandtabs()
    lines = text.split("\n")
    out: list[dict] = []
    fence = FENCE if markdown else RST_FENCE
    i, n = 0, len(lines)
    fence_lang, fence_start, fence_has_prompt = None, 0, False
    reversed_at: set[int] = set()     # lines where '>>>' marks an output
    skip_all, plus = False, None      # plus: (indent, option) while inside a doctest-skip / doctest-remote-data body
    while i < n:
        ln = lines[i]
        if plus and ln.strip() and len(ln) - len(ln.lstrip()) <= plus[0]:
            plus = None
        pd = PLUS_DIRECTIVE.match(ln)
        if pd:
            if pd.group(2) == "skip-all":
                skip_all = True
            elif pd.group(2) in ("skip", "remote-data"):
                plus = (len(pd.group(1)), "SKIP" if pd.group(2) == "skip" else "REMOTE_DATA")
            i += 1
            continue
        cd = CODE_DIRECTIVE.match(ln) if fence_lang is None else None
        if cd:
            body, j = _block(lines, i, len(cd.group(1)))
            src = _plain_block(body)
            if src:
                out.append({"code": src, "want": "", "style": "block", "line": i + 1, "options": {}})
                i = j
            else:
                src = _leading_code(body)
                if src:
                    out.append({"code": src, "want": "", "style": "block", "line": i + 1, "options": {}})
                i += 1
            continue
        if fence_lang is None and not markdown and re.search(r"\S.*::\s*$", ln) and not re.match(r"\s*(?:\.\.\s|:+\s*$)", ln) and not PS1.match(ln):
            body, j = _block(lines, i, len(ln) - len(ln.lstrip()))     # 'as follows::' and an indented literal block
            src = _plain_block(body)
            if src and _useful(src):
                out.append({"code": src, "want": "", "style": "block", "line": i + 1, "options": {}})
                i = j
                continue
            src = _leading_code(body)
            if src and _useful(src):
                out.append({"code": src, "want": "", "style": "block", "line": i + 1, "options": {}})
                i += 1
                continue
        f = fence.match(ln)
        myst = MYST_CODE.match(ln)
        if f and fence_lang is None and (f.group(2).lower() in PY_FENCE or myst):
            j = i + 1
            while j < n and not (fence.match(lines[j]) and not fence.match(lines[j]).group(2)):
                j += 1
            if myst:
                while i + 1 < j and re.match(r"\s*:[\w-]+:|\s*$", lines[i + 1]):
                    i += 1       # the directive's options
            src = _plain_block(lines[i + 1:j])
            if src and j < n:
                out.append({"code": src, "want": "", "style": "block", "line": i + 1, "options": {}})
                i = j + 1
                continue
            head = next((k for k in range(i + 1, j) if PS1.match(lines[k]) or IN.match(lines[k])), None)
            src = _plain_block(lines[i + 1:head]) if head else None
            if src:      # code first, then prompts, in one fence
                out.append({"code": src, "want": "", "style": "block", "line": i + 1, "options": {}})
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
            code_body = _unprompt(body)
            if kind == "testsetup" and body:
                out.append({"code": code_body, "want": "", "style": "testsetup", "line": i + 1, "options": {}})
            elif kind == "testcode" and body:
                out.append({"code": code_body, "want": "", "style": "testcode", "line": i + 1, "options": {}})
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
            answered = _answered(lines, i, m, reversed_at)
            if answered:
                reversed_at.add(i)
                if out and out[-1]["style"] == "block" and out[-1]["line"] == fence_start + 1 and answered in out[-1]["code"]:
                    out[-1]["code"] = out[-1]["code"].replace(answered, "").strip() or "pass"
                out.append({"code": answered, "want": m.group(2), "style": "doctest", "line": i + 1, "options": {"PROMPT_MARKS_OUTPUT": True}})
                i += 1
                continue
            indent = len(m.group(1))
            code = [m.group(2) or ""]
            j = i + 1
            while j < n and re.match(r"^\s{%d}\.\.\.(?: |$)" % indent, lines[j]) and not PS1.match(lines[j]):
                code.append(lines[j][indent + 4:])
                j += 1
            # continuation lines written with '>>>' instead of '...': an unfinished block whose next prompt is indented
            while j < n and PS1.match(lines[j]) and re.match(r"\s+\S", PS1.match(lines[j]).group(2)) \
                    and (_incomplete("\n".join(code)) or code[-1][:1].isspace()):
                code.append(PS1.match(lines[j]).group(2))
                j += 1
            want = []
            while j < n:
                w = lines[j]
                if not w.strip() or PS1.match(w) or fence.match(w) or IN.match(w) or re.match(r"^\s*>> ?\w", w) \
                        or re.fullmatch(r"\s*(?:\"\"\"|\'\'\')\s*", w) and parses("\n".join(code)):   # a mistyped prompt, or the end of a docstring shown as source
                    break
                if len(w) - len(w.lstrip()) < indent:  # dedent: the transcript block ended
                    break
                want.append(w[indent:])
                j += 1
            src = "\n".join(code)
            joined = 0
            while want and _incomplete(src) and joined < 40:
                # the statement is not finished and the page continues it without '...': read on as code
                src += "\n" + want.pop(0)
                joined += 1
            while joined and want and want[0][:1].isspace() and re.match(r"(?:async |def |class |for |while |with |if |try|@)", src):
                src += "\n" + want.pop(0)   # the rest of an indented block body
                joined += 1
            if joined and (_incomplete(src) or not parses(src)):
                want = src.split("\n")[len(code):] + want      # joining did not help: leave it as published
                src, joined = "\n".join(code), 0
            if want and all(re.match(r"\s*#", w) for w in want) and "print" not in src:
                want = []          # only comment lines follow: the author's remark, not an output
            prev = out[-1] if out else None
            if want and src.strip() and all(re.match(r"\s*(#|$)", c) for c in code) and prev and prev["style"] == "doctest" \
                    and not prev["want"] and prev["line"] + prev["code"].count("\n") + 1 == i + 1:
                prev["code"] += "\n" + src     # a comment typed at its own prompt; the output belongs to the statement above
                prev["want"] = _clean_want(want)
                prev["options"].update(_options(src))
                i = j
                continue
            if src.strip():
                out.append({"code": src, "want": _clean_want(want), "style": "doctest", "line": i + 1,
                            "options": {**_options(src), **({plus[1]: True} if plus else {}),
                                        **({"JOINED_CONTINUATION": joined} if joined else {})}})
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
                if IN.match(w) or fence.match(w) or PS1.match(w):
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
    last = max((k for k, e in enumerate(out) if e["want"]), default=-1)
    out = [e for k, e in enumerate(out) if k <= last or e["style"] != "block"]   # blocks after the last output are no help
    for e in out:
        if skip_all:
            e["options"]["SKIP"] = True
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
INLINE_IMPORT = re.compile(r"(?<![\w.])(import[ \t]+[A-Za-z_][\w.]*[ \t]+as[ \t]+[A-Za-z_]\w*|from[ \t]+[A-Za-z_][\w.]*[ \t]+import[ \t]+\*|from[ \t]+[A-Za-z_][\w.]*[ \t]+import[ \t]+[A-Za-z_]\w*(?:[ \t]+as[ \t]+[A-Za-z_]\w*)?(?:[ \t]*,[ \t]*[A-Za-z_]\w*(?:[ \t]+as[ \t]+[A-Za-z_]\w*)?)*|import[ \t]+[A-Za-z_][\w.]*)")


def _bound(node) -> list[str]:
    if isinstance(node, (ast.Import, ast.ImportFrom)):   # 'from x import *' is kept under the name '*'
        return [(a.asname or a.name).split(".")[0] for a in node.names]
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


def _incomplete(code: str) -> bool:
    """True when the code is the start of a statement that needs more lines (open bracket, block header)."""
    try:
        return codeop.compile_command(code + "\n", "<example>", "exec") is None and codeop.compile_command(code + "\n\n", "<example>", "exec") is None \
            or (code.rstrip().endswith(":") and "\n" not in code.strip())
    except (SyntaxError, ValueError, OverflowError):
        return code.rstrip().endswith(":") and "\n" not in code.strip() and not parses(code)


def parses(code: str) -> bool:
    try:
        ast.parse(code)
        return True
    except SyntaxError:
        return False
