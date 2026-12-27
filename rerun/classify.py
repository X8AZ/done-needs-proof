"""Turn (stated output, what happened today) into a status, a kind and the rule that fired.

status   exact      reproduces exactly as stated
         tolerance  reproduces within a stated numeric tolerance (RTOL below, or the precision that was printed)
         differs    ran and printed something else
         errors     raised when the documentation shows a result
         not_run    could not be run here; the rule says why
kind     for differs/errors: cosmetic | result | nondeterministic | unclassified
         cosmetic        the value is the same, the text is not (repr change, whitespace, quote style, an
                         import the transcript left out and that the rig could supply)
         result          a number, a value or the behaviour changed
         nondeterministic the source draws unseeded random numbers or reads the clock
         unclassified    the text changed and no rule here can say which of the above it is
rule     the name of the first rule in the ladder that matched; rules are tried in the order they are written.

Pure functions, no I/O: every verdict can be recomputed from the expected and actual text kept in the row.
"""
from __future__ import annotations

import ast
import difflib
import re
import textwrap

RTOL = 1e-6
ATOL = 1e-12
NUM = re.compile(r"(?<![\w.])[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?(?![\w])")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
ADDR = re.compile(r"\b0x[0-9a-fA-F]{6,}\b")
NP_SCALAR = re.compile(r"\b(?:np|numpy)\.(?:float\d+|int\d+|uint\d+|complex\d+|longdouble|bool|bool_|str_|bytes_|intp)\(([^()]*)\)")
NP_BOOL = re.compile(r"\b(?:np|numpy)\.(True|False)_\b")
ARRAY_NOISE = re.compile(r",\s*(?:dtype=[\w.'<>|\[\]= ]+?|shape=\([\d, ]*\))(?=[,)])")
PY2 = re.compile(r"\bu(?=['\"])|(?<=\d)L\b")
NONDET = re.compile(r"\b(random|rand|randn|randint|uuid\d?|urandom|shuffle|now|today|utcnow|time\.time|perf_counter|"
                    r"timeit|getpid|id|hash|default_rng|normal|uniform|choice|sample|token_hex)\s*\(|^\s*%time", re.M)
SEEDED = re.compile(r"seed\s*\(|random_state\s*=|default_rng\s*\(\s*\w|RandomState\s*\(\s*\d|PRNGKey\s*\(|manual_seed|seed\s*=")
NETWORK = re.compile(r"Network is unreachable|Name or service not known|Temporary failure in name resolution|"
                     r"Max retries exceeded|Connection refused|ConnectError|ConnectionError|gaierror|URLError|"
                     r"Failed to resolve|No address associated|Cannot connect to host|getaddrinfo|ConnectTimeout|"
                     r"All connection attempts failed|network connection|Could not reach|offline", re.I)
NETWORK_TYPES = {"gaierror", "URLError", "ConnectionError", "ConnectError", "MaxRetryError", "ConnectTimeout",
                 "NewConnectionError", "ClientConnectorError", "ConnectionRefusedError", "SSLError", "ProxyError",
                 "LocalEntryNotFoundError", "OfflineModeIsEnabled", "ClientConnectorDNSError", "NameResolutionError"}
TRACEBACK = re.compile(r"^\s*Traceback \((?:most recent call last|innermost last)\):", re.M)


def lines_norm(s: str) -> str:
    out = [ln.rstrip() for ln in s.replace("\r\n", "\n").split("\n")]
    while out and not out[-1]:
        out.pop()
    while out and not out[0]:
        out.pop(0)
    return "\n".join(out)


def nows(s: str) -> str:
    return re.sub(r"\s+", "", s)


def ellipsis_match(want: str, got: str) -> bool:
    """doctest's ELLIPSIS: '...' in the stated output matches any text."""
    if "..." not in want:
        return False
    parts = [re.escape(p) for p in want.split("...")]
    return re.fullmatch("(?s)" + ".*".join(parts), got) is not None


def _decimals(tok: str) -> float:
    """Half a unit in the last printed place of a number token, e.g. '0.333' -> 0.0005, '1.2e-3' -> 5e-5."""
    m = re.fullmatch(r"[-+]?(\d*)\.?(\d*)(?:[eE]([-+]?\d+))?", tok)
    frac, exp = len(m.group(2)), int(m.group(3) or 0)
    return 0.5 * 10.0 ** (exp - frac)


def numbers_close(w: str, g: str) -> tuple[str, float] | None:
    """Same text once every number is blanked (whitespace ignored). Returns (how, largest relative
    difference): how is 'equal', 'equal_int_float', 'rtol', 'printed_precision' or 'changed'. None when the
    skeletons differ."""
    wn, gn = NUM.findall(w), NUM.findall(g)
    if not wn or len(wn) != len(gn) or nows(NUM.sub("#", w)) != nows(NUM.sub("#", g)):
        return None
    how, worst = "equal", 0.0
    rank = {"equal": 0, "equal_int_float": 0.5, "rtol": 1, "printed_precision": 2, "changed": 3}
    for a, b in zip(wn, gn):
        try:
            x, y = float(a), float(b)
        except ValueError:
            return None
        if x == y:
            if a != b and bool(re.fullmatch(r"[-+]?\d+", a)) != bool(re.fullmatch(r"[-+]?\d+", b)) and how == "equal":
                how = "equal_int_float"   # 1 against 1.0: same value, the type printed is not the same
            continue
        rel = abs(x - y) / max(abs(x), abs(y), 1e-300)
        worst = max(worst, rel)
        any_int = re.fullmatch(r"[-+]?\d+", a) or re.fullmatch(r"[-+]?\d+", b)  # integers must match exactly
        if not any_int and abs(x - y) <= ATOL + RTOL * abs(x):
            h = "rtol"
        elif not any_int and abs(x - y) <= max(_decimals(a), _decimals(b)) * (1 + 1e-9) and _decimals(a) != _decimals(b):
            h = "printed_precision"  # one side prints fewer digits and the other rounds to it
        else:
            h = "changed"
        if rank[h] > rank[how]:
            how = h
    return how, worst


TOKEN = re.compile(r"[-+]?(?:\d+\.\d*|\.\d+|\d+)(?:[eE][-+]?\d+)?|[^\W\d]\w*|[^\s\w()\[\]{}<>,'\"]")
MEANING = {"not", "no", "none", "false", "true", "nan", "inf", "error", "failed", "invalid", "missing", "masked"}


def same_tokens_extra_wrapper(w: str, g: str) -> str | None:
    """Every word, number and operator of one side appears, in order, in the other, and the other side adds
    at most three type names written before a bracket (Quantity(, array([, np.float64(). Brackets, commas
    and quotes are ignored. Returns 'same', or 'number_changed' when that holds except that a number in the
    same position differs, or None."""
    a, b = TOKEN.findall(w), TOKEN.findall(g)
    longer = g
    if len(a) > len(b):
        a, b, longer = b, a, w
    if not a or len(b) - len(a) > 3:
        return None
    i, extra, changed = 0, [], False
    for tok in b:
        eq = _tok_eq(a[i], tok) if i < len(a) else 0
        if eq:
            i += 1
            changed = changed or eq == 1
        else:
            extra.append(tok)
    if i != len(a):
        return None
    if not all(re.fullmatch(r"[^\W\d]\w*", t) and t.lower() not in MEANING
               and re.search(rf"\b{re.escape(t)}\s*[(\[<]|\b{re.escape(t)}\.\w+\s*[(\[<]", longer) for t in extra):
        return None
    return "number_changed" if changed else "same"


def _tok_eq(x: str, y: str) -> int:
    """2 equal (numbers within tolerance), 1 both numbers but different, 0 otherwise."""
    if x == y:
        return 2
    try:
        fx, fy = float(x), float(y)
    except ValueError:
        return 0
    return 2 if abs(fx - fy) <= ATOL + RTOL * abs(fx) else 1


def literal(s: str):
    try:
        return True, ast.literal_eval(s.strip())
    except Exception:  # noqa: BLE001
        return False, None


# cosmetic transforms, applied cumulatively in this order; each has a rule name
def _t_annotation(w, g):
    # a '  # note' after the stated output, or a whole comment line inside it, is the author's aside
    keep = [re.sub(r"\s{2,}#.*$", "", ln) for ln in w.split("\n") if not re.match(r"\s*# \w", ln) or ln in g.split("\n")]
    return "\n".join(keep), g


def _t_ansi(w, g):
    return ANSI.sub("", w), ANSI.sub("", g)


def _t_wrap(w, g):
    # printers that wrap at the terminal width mark the break (sympy: ' ↪' ... '↪ ', older ' >' ... '> ')
    if "↪" in g and "↪" not in w:
        g = re.sub(r"\s*↪\s*\n\s*↪\s?", "", g)
    return w, g


def _t_addr(w, g):
    return ADDR.sub("0x", w), ADDR.sub("0x", g)


def _t_np_scalar(w, g):
    f = lambda s: NP_BOOL.sub(r"\1", NP_SCALAR.sub(r"\1", NP_SCALAR.sub(r"\1", s)))  # noqa: E731
    return f(w), f(g)


def _t_array(w, g):
    return ARRAY_NOISE.sub("", w), ARRAY_NOISE.sub("", g)


def _t_quotes(w, g):
    f = lambda s: s.replace('"', "'")  # noqa: E731
    w, g = f(w), f(g)
    for q in "'":
        if len(g) >= 2 and g[0] == q == g[-1] and g[1:-1] == w:
            g = g[1:-1]
        elif len(w) >= 2 and w[0] == q == w[-1] and w[1:-1] == g:
            w = w[1:-1]
    return w, g


def _t_angle(w, g):
    f = lambda s: s[1:-1] if s.startswith("<") and s.endswith(">") and s.count("<") == 1 else s  # noqa: E731
    return (f(w), f(g)) if w.startswith("<") != g.startswith("<") else (w, g)


def _t_py2(w, g):
    return PY2.sub("", w), PY2.sub("", g)


def _t_nan(w, g):
    f = lambda s: re.sub(r"\b(nan|inf|infinity)\b", lambda m: m.group(1).lower(), s, flags=re.I)  # noqa: E731
    return f(w), f(g)


TRANSFORMS = [("stated_output_has_trailing_comment", _t_annotation), ("ansi_colour_codes", _t_ansi), ("terminal_line_wrap", _t_wrap),
              ("memory_address", _t_addr), ("numpy2_scalar_repr", _t_np_scalar), ("numpy_array_dtype_or_shape", _t_array),
              ("quote_style", _t_quotes), ("angle_bracket_repr", _t_angle), ("python2_repr", _t_py2), ("nan_inf_spelling", _t_nan)]


def compare_output(want: str, got: str, options: dict | None = None) -> dict:
    """Ladder for an example that ran without raising and whose documentation states an output."""
    options = options or {}
    w, g = lines_norm(want), lines_norm(got)
    if w == g:
        return {"status": "exact", "rule": "exact_text"}
    if textwrap.dedent(w) == textwrap.dedent(g):   # the block's indentation in the page is not part of the output
        return {"status": "exact", "rule": "exact_text_common_indent_removed"}
    if ellipsis_match(w, g):
        return {"status": "exact", "rule": "stated_ellipsis"}
    if options.get("NORMALIZE_WHITESPACE") and " ".join(w.split()) == " ".join(g.split()):
        return {"status": "exact", "rule": "author_normalize_whitespace"}
    if options.get("ELLIPSIS") and options.get("NORMALIZE_WHITESPACE") and ellipsis_match(" ".join(w.split()), " ".join(g.split())):
        return {"status": "exact", "rule": "author_ellipsis_normalize_whitespace"}
    nc = numbers_close(w, g)
    if nc and nc[0] in ("rtol", "printed_precision", "equal") and nows(w) != nows(g):
        return {"status": "tolerance", "rule": {"rtol": "numeric_rtol_1e-6", "printed_precision": "numeric_printed_precision",
                                                "equal": "numeric_same_value_more_digits"}[nc[0]], "max_rel_diff": nc[1]}
    if nows(w) == nows(g):
        return {"status": "differs", "kind": "cosmetic", "rule": "whitespace_only"}
    if ellipsis_match(" ".join(w.split()), " ".join(g.split())):
        return {"status": "differs", "kind": "cosmetic", "rule": "whitespace_only_with_stated_ellipsis"}
    tw, tg, applied = w, g, []
    for name, fn in TRANSFORMS:
        nw, ng = fn(tw, tg)
        if (nw, ng) == (tw, tg):
            continue
        tw, tg = nw, ng
        applied.append(name)
        if nows(tw) == nows(tg) or ellipsis_match(" ".join(tw.split()), " ".join(tg.split())):
            return {"status": "differs", "kind": "cosmetic", "rule": applied[-1], "transforms": applied}
        c = numbers_close(tw, tg)
        if c and c[0] in ("equal", "equal_int_float", "rtol", "printed_precision"):
            return {"status": "differs", "kind": "cosmetic", "rule": applied[-1], "transforms": applied,
                    "max_rel_diff": c[1]}
    ok_w, lw = literal(tw)
    ok_g, lg = literal(tg)
    if ok_w and ok_g:
        try:
            if lw == lg and type(lw) is type(lg):
                return {"status": "differs", "kind": "cosmetic", "rule": "same_python_literal"}
        except Exception:  # noqa: BLE001
            pass
    nc = numbers_close(tw, tg)
    if nc and nc[0] in ("equal", "equal_int_float"):  # 1 against 1.0
        return {"status": "differs", "kind": "cosmetic", "rule": "same_number_different_format", "transforms": applied}
    if nc and nc[0] == "changed":
        return {"status": "differs", "kind": "result", "rule": "number_changed", "max_rel_diff": nc[1],
                "transforms": applied}
    if ok_w and ok_g:
        return {"status": "differs", "kind": "result", "rule": "value_changed"}
    if not g:
        return {"status": "differs", "kind": "unclassified", "rule": "no_output_produced"}
    wrap = same_tokens_extra_wrapper(tw, tg)
    if wrap == "same":
        return {"status": "differs", "kind": "cosmetic", "rule": "same_values_different_wrapper", "transforms": applied}
    if wrap == "number_changed":
        return {"status": "differs", "kind": "result", "rule": "number_changed", "transforms": applied + ["wrapper_ignored"]}
    return {"status": "differs", "kind": "unclassified", "rule": "text_changed",
            "similarity": round(difflib.SequenceMatcher(None, w[:2000], g[:2000], autojunk=False).ratio(), 3)}


def _last_line(want: str) -> str:
    ls = [ln for ln in want.strip().split("\n") if ln.strip()]
    # the exception line is the last line that starts at the left margin of the traceback
    for ln in reversed(ls):
        if re.match(r"[\w.]+(:|$)", ln.strip()) and not ln.startswith(" "):
            return ln.strip()
    return ls[-1].strip() if ls else ""


def environment_reason(exc: dict, own_modules: set[str]) -> str | None:
    """An exception that says the example needs something this machine does not give it."""
    t, msg = exc.get("type", ""), exc.get("msg", "")
    if t == "ExampleTimeout":
        return "example_time_limit"
    if t == "MemoryError":
        return "memory_limit"
    if t in ("ModuleNotFoundError",) or (t == "ImportError" and exc.get("name") and "No module named" in msg):
        top = (exc.get("name") or "").split(".")[0]
        if top and top not in own_modules:
            return f"needs_module_not_installed_with_package:{top}"
        return None
    if t in NETWORK_TYPES or NETWORK.search(msg) or exc.get("errno") in (101, -2, -3, 111):
        return "needs_network"
    if t in ("FileNotFoundError", "NotADirectoryError") or (t == "OSError" and "No such file" in msg):
        return "needs_file_not_shipped"
    if t == "EOFError":
        return "needs_interactive_input"
    if t == "Error" and "locale" in msg or t == "TclError" or "DISPLAY" in msg or "no display" in msg.lower():
        return "needs_display_or_locale"
    if re.search(r"\b(?:pip|conda|mamba) install\b|optional dependenc|requires the '?[\w-]+'? (?:package|module|library)|"
                 r"(?:is|are) not installed|must be installed|needs to be installed|[Pp]lease install", msg):
        return "needs_optional_dependency"
    return None


def classify(ex: dict, rec: dict | None, ctx: dict) -> dict:
    """ex: the example (code, want, options). rec: what the runner recorded for it, or None.
    ctx: own_modules, why_missing (reason there is no record), tainted (bool), roots (i -> verdict of the
    failed statement a NameError cascades from)."""
    want = ex["want"]
    if ex.get("options", {}).get("SKIP"):
        return {"status": "not_run", "rule": "author_marked_skip"}
    if ex.get("options", {}).get("MAGIC"):
        return {"status": "not_run", "rule": "ipython_magic_or_shell"}
    if rec is None:
        return {"status": "not_run", "rule": ctx.get("why_missing") or "no_record"}
    if rec.get("died"):
        return {"status": "errors", "kind": "result", "rule": "process_died", "exception": rec["died"]}
    exc = rec.get("exc")
    wants_tb = bool(TRACEBACK.search(want))
    got = rec.get("out", "")
    if exc:
        shown = f"{exc['type']}: {exc['msg']}".strip().rstrip(":")
        base = {"exception": shown[:500]}
        if wants_tb:
            last = _last_line(want)
            wtype = last.split(":")[0].strip().split(".")[-1]
            if wtype == exc["type"]:
                wmsg = last.split(":", 1)[1].strip() if ":" in last else ""
                if wmsg == exc["msg"].strip() or ellipsis_match(wmsg, exc["msg"].strip()) or nows(wmsg) == nows(exc["msg"]):
                    return {"status": "exact", "rule": "exception_type_and_message", **base}
                if ex.get("options", {}).get("IGNORE_EXCEPTION_DETAIL"):
                    return {"status": "exact", "rule": "author_ignore_exception_detail", **base}
                return {"status": "differs", "kind": "cosmetic", "rule": "exception_message_changed", **base}
        env = environment_reason(exc, ctx.get("own_modules", set()))
        if env:
            return {"status": "not_run", "rule": env, **base}
        if exc["type"] == "NameError" and exc.get("name"):
            root = rec.get("cascade_of")
            if root is not None:
                rv = ctx.get("roots", {}).get(root, {})
                if rv.get("status") == "not_run":   # the statement it depends on could not be run: same reason
                    return {"status": "not_run", "rule": rv["rule"], "root": root, "cascade": True, **base}
                return {"status": "errors", "kind": rv.get("kind") or "unclassified", "rule": "cascade_from_earlier_failure",
                        "root": root, "root_rule": rv.get("rule", ""), **base}
            return {"status": "errors", "kind": "unclassified", "rule": "name_not_defined_in_transcript", **base}
        if wants_tb:
            return {"status": "differs", "kind": "result", "rule": "exception_type_changed", **base}
        if exc["type"] == "SyntaxError" or exc["type"] in ("IndentationError", "TabError"):
            py2 = "Missing parentheses" in exc["msg"] or re.search(r"^\s*print\s+[^(=\s]", ex["code"], re.M)
            return {"status": "errors", "kind": "result" if py2 else "unclassified",
                    "rule": "python2_syntax" if py2 else "syntax_error", **base}
        return {"status": "errors", "kind": "result", "rule": f"unexpected_exception:{exc['type']}", **base}
    if wants_tb:
        return {"status": "differs", "kind": "result", "rule": "expected_exception_not_raised"}
    v = compare_output(want, got, ex.get("options"))
    if v["status"] == "differs" and v["kind"] != "cosmetic":
        if re.search(r"__version__|\bversion\b", ex["code"]) and len(want) < 80:
            v = {"status": "differs", "kind": "cosmetic", "rule": "version_string"}
        elif ctx.get("tainted"):
            v = {**v, "kind": "nondeterministic", "rule": "unseeded_random_or_clock_in_source", "was_rule": v["rule"]}
    return v


def taint_flags(examples: list[dict]) -> list[bool]:
    """For each example: has the source, up to and including it, used unseeded randomness or the clock?"""
    out, tainted, seeded = [], False, False
    for e in examples:
        code = e["code"]
        if SEEDED.search(code):
            seeded = True
        if NONDET.search(code) and not seeded:
            tainted = True
        out.append(tainted)
    return out
