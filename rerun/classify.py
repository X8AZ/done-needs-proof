"""Turn (stated output, what happened today) into a status, a kind and the rule that fired.

status   exact      reproduces exactly as stated
         tolerance  reproduces within a stated numeric tolerance (RTOL below, or the precision that was printed)
         differs    ran and printed something else
         errors     raised when the documentation shows a result
         not_run    could not be run here; the rule says why
kind     for differs/errors: cosmetic | small_drift | result | nondeterministic | environment | incomplete | unclassified
         cosmetic        the value is the same, the text is not (repr change, whitespace, quote style, an
                         import the transcript left out and that the rig could supply)
         small_drift     decimals moved by at most 1 part in 100,000, or noise around zero: beyond the tolerance,
                         real, and rarely of consequence
         result          a number, a value or the behaviour changed
         nondeterministic a second run in a new process printed something else again, or the source draws unseeded
                         random numbers or reads the clock, or its author marked the output as not to be compared
         environment     the stated output shows a path of the author's machine
         incomplete      the page never defines a name the example uses, and no import supplies it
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
                    r"timeit|getpid|id|hash|default_rng|normal|uniform|choice|sample|token_hex)\s*\(|\btime\(\)|^\s*%time", re.M)
SEEDED = re.compile(r"seed\s*\(|random_state\s*=|default_rng\s*\(\s*\w|RandomState\s*\(\s*\d|PRNGKey\s*\(|manual_seed|seed\s*=")
NETWORK = re.compile(r"Network is unreachable|Name or service not known|Temporary failure in name resolution|"
                     r"Max retries exceeded|Connection refused|ConnectError|ConnectionError|gaierror|URLError|"
                     r"Failed to resolve|No address associated|Cannot connect to host|getaddrinfo|ConnectTimeout|"
                     r"resolve host|\bDNS\b|All connection attempts failed|network connection|Could not reach|offline", re.I)
NETWORK_TYPES = {"gaierror", "URLError", "ConnectionError", "ConnectError", "MaxRetryError", "ConnectTimeout",
                 "NewConnectionError", "ClientConnectorError", "ConnectionRefusedError", "SSLError", "ProxyError",
                 "LocalEntryNotFoundError", "OfflineModeIsEnabled", "ClientConnectorDNSError", "NameResolutionError"}
CREDENTIALS = re.compile(r"\bAPI[ _-]?key|access[ _-]token|\bcredentials?\b|\blog ?in\b|authenticat|unauthori[sz]ed|identifying you|"
                         r"(?:set|provide|missing)\b.{0,40}\b(?:token|password|secret)\b", re.I)
FILES = re.compile(r"\b(?:listdir|glob|iglob|rglob|scandir|getcwd|iterdir)\s*\(|Path\.cwd|os\.walk|"
                   r"['\"](?:[A-Za-z]:|~)?[\\/]{0,2}path[\\/]to[\\/]")      # '/path/to/my/data' stands for a place only the author has
PROGRAM = re.compile(r"(?:could|can)(?: ?not|n't) find .{1,40} installed|error code 127|exit status 127|command not found|executable .{0,60}(?:not|be) found|not (?:found )?(?:in|on) (?:your |the )?\$?PATH\b|"
                     r"(?:could|can)(?: ?not|n't) find .{0,40}(?:executable|binary|program)", re.I)
SYSLIB = re.compile(r"cannot open shared object|librar(?:y|ies) (?:was |is |were )?not found|(?:could|can)(?: ?not|n't) (?:find|load) .{0,40}librar|"
                    r"no (?:usable )?.{0,20}(?:shared|native|system) library", re.I)
HOME = re.compile(r"/mnt/sbx/home|/Users/[\w.-]+|/home/[\w.-]+|/root\b|[A-Za-z]:(?:\\\\?|/)Users(?:\\\\?|/)[\w.-]+")
MACHINE_PATH = re.compile(r"(?:^|[\s'\"(=])(?:/(?:opt|usr|Users|home|var|tmp|private|Library|mnt|data)/|[A-Za-z]:\\)")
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


def _truncates(a: str, b: str) -> bool:
    if _decimals(a) == _decimals(b):
        return False
    short, long = (a, b) if _decimals(a) > _decimals(b) else (b, a)
    x, y = abs(float(short)), abs(float(long))
    return float(short) * float(long) > 0 and 0 <= y - x < 2 * _decimals(short) * (1 - 1e-9) \
        and len(re.sub(r"[eE].*|\D", "", short).lstrip("0")) >= 4


def numbers_close(w: str, g: str) -> tuple[str, float] | None:
    """Same text once every number is blanked (whitespace ignored). Returns (how, largest relative
    difference): how is 'equal', 'equal_int_float', 'rtol', 'printed_precision', 'printed_precision_truncated' or 'changed'. None when the
    skeletons differ."""
    wn, gn = NUM.findall(w), NUM.findall(g)
    if not wn or len(wn) != len(gn) or nows(NUM.sub("#", w)) != nows(NUM.sub("#", g)):
        return None
    how, worst = "equal", 0.0
    rank = {"equal": 0, "equal_int_float": 0.5, "rtol": 1, "printed_precision": 2, "printed_precision_truncated": 2.5, "changed": 3}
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
        elif not any_int and _truncates(a, b):
            h = "printed_precision_truncated"  # the shorter side cut the digits off instead of rounding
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
    f = lambda s: re.sub(r"(<[A-Za-z][\w. ]* )\d{9,}>", r"\1ID>", ADDR.sub("0x", s))  # noqa: E731  also '<parsing state 4504427096>'
    return f(w), f(g)


def _t_home(w, g):
    return HOME.sub("~", w), HOME.sub("~", g)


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


def _t_class_function(w, g):
    # '<function __main__.f(x: int) -> int>' (IPython) against '<function f at 0x...>' (plain repr)
    # and '<class 'pkg.mod.Name'>' against '<type 'pkg.Name'>' or IPython's 'pkg.Name'
    top = lambda s: set(re.findall(r"<(?:class|type) '(\w+)\.", s)) or set(re.findall(r"\A(\w+)\.[\w.]+\Z", s.strip()))  # noqa: E731
    if re.search(r"<(?:class|type) '", w + g) and not (top(w) and top(g) and top(w) != top(g)):   # same name, other package: another class
        c = lambda s: re.sub(r"<(?:class|type) '(?:\w+\.)*(?:<locals>\.)?(\w+)'>", r"<class \1>", s)  # noqa: E731
        w, g = c(w), c(g)
        if re.fullmatch(r"(?:\w+\.)*\w+", w) and re.fullmatch(r"<class \w+>", g):
            w = f"<class {w.split('.')[-1]}>"
    f = lambda s: re.sub(r"<function (?:[\w.]+\.)?(\w+)(?:\(.*?\)(?: -> [^>]+)?| at 0x[0-9a-fA-F]*)>", r"<function \1>", s)  # noqa: E731
    return f(w), f(g)


def _t_py2(w, g):
    return PY2.sub("", w), PY2.sub("", g)


def _t_nan(w, g):
    f = lambda s: re.sub(r"\b(nan|inf|infinity)\b", lambda m: m.group(1).lower(), s, flags=re.I)  # noqa: E731
    return f(w), f(g)


TRANSFORMS = [("stated_output_has_trailing_comment", _t_annotation), ("ansi_colour_codes", _t_ansi), ("terminal_line_wrap", _t_wrap),
              ("memory_address", _t_addr), ("numpy2_scalar_repr", _t_np_scalar), ("numpy_array_dtype_or_shape", _t_array),
              ("quote_style", _t_quotes), ("class_or_function_repr_style", _t_class_function), ("angle_bracket_repr", _t_angle), ("home_directory_path", _t_home), ("python2_repr", _t_py2), ("nan_inf_spelling", _t_nan)]


def _float_cmp(w: str, g: str, rtol: float = 1e-5, atol: float = 1e-8) -> bool:
    """pytest-doctestplus FLOAT_CMP, which the author asked for on this example: same text, numbers within rtol."""
    if nows(NUM.sub("#", w)) != nows(NUM.sub("#", g)):
        return False
    a, b = NUM.findall(w), NUM.findall(g)
    return len(a) == len(b) > 0 and all(abs(float(x) - float(y)) <= atol + rtol * abs(float(x)) for x, y in zip(a, b))


def _small_drift(w: str, g: str) -> str | None:
    """Every number that changed is a decimal that moved by at most 1 part in 100,000, or is noise around zero
    (both below 1e-7 in an output whose other numbers are above 1e-3). Returns the rule name, or None."""
    pairs = list(zip(NUM.findall(w), NUM.findall(g)))
    top = max((abs(float(a)) for a, _ in pairs), default=0.0)
    drift = zero = False
    for a, b in pairs:
        x, y = float(a), float(b)
        if abs(x - y) <= ATOL * 1e-6 + RTOL * abs(x):
            continue
        if re.fullmatch(r"[-+]?\d+", a) or re.fullmatch(r"[-+]?\d+", b):
            return None
        if top > 1e-3 and max(abs(x), abs(y)) < 1e-7:
            zero = True
        elif abs(x - y) <= 1e-5 * max(abs(x), abs(y)):
            drift = True
        else:
            return None
    return "number_moved_less_than_1e-5" if drift else "number_changed_only_near_zero" if zero else None


def _elements(s: str) -> list:
    out = []
    for t in TOKEN.findall(s):
        try:
            out.append(("n", float(t)))
        except ValueError:
            out.append(("w", t))
    return sorted(out)


FIELD = re.compile(r",?\s*\b([A-Za-z_]\w*)=('[^']*'|\"[^\"]*\"|[^\s,()\[\]{}<>'\"]+)(?=[\s,)\]>])")


def fields_added(w: str, g: str) -> list[str] | None:
    """Names of the 'name=value' fields that only one side's repr shows, when everything else is the same."""
    a, b = {m.group(1) for m in FIELD.finditer(w)}, {m.group(1) for m in FIELD.finditer(g)}
    odd = a ^ b
    if not odd or len(odd) > 3:
        return None
    f = lambda s: nows(FIELD.sub(lambda m: "" if m.group(1) in odd else m.group(0), s)).replace("(,", "(")  # noqa: E731
    return sorted(odd) if f(w) == f(g) and len(f(w)) > 6 else None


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
    if w and "#" in w and lines_norm(_t_annotation(w, g)[0]) == g:
        return {"status": "exact", "rule": "exact_text_authors_comment_removed"}   # "2.0  # an aside" states 2.0
    if textwrap.dedent(w) and textwrap.dedent(g).startswith(textwrap.dedent(w) + "\n\n"):
        # a blank line ends the stated output in every doctest-style reader; the page goes on after it
        return {"status": "exact", "rule": "exact_text_up_to_blank_line"}
    if options.get("NORMALIZE_WHITESPACE") and " ".join(w.split()) == " ".join(g.split()):
        return {"status": "exact", "rule": "author_normalize_whitespace"}
    if options.get("ELLIPSIS") and options.get("NORMALIZE_WHITESPACE") and ellipsis_match(" ".join(w.split()), " ".join(g.split())):
        return {"status": "exact", "rule": "author_ellipsis_normalize_whitespace"}
    nc = numbers_close(w, g)
    if nc and nc[0] in ("rtol", "printed_precision", "printed_precision_truncated", "equal") and nows(w) != nows(g):
        return {"status": "tolerance", "rule": {"rtol": "numeric_rtol_1e-6", "printed_precision": "numeric_printed_precision",
                                                "printed_precision_truncated": "numeric_printed_precision_truncated",
                                                "equal": "numeric_same_value_more_digits"}[nc[0]], "max_rel_diff": nc[1]}
    if nows(w) == nows(g):
        if options.get("FLOAT_CMP"):   # the author's own checker, pytest-doctestplus, accepts other spacing here
            return {"status": "tolerance", "rule": "author_float_cmp_spacing"}
        return {"status": "differs", "kind": "cosmetic", "rule": "whitespace_only"}
    if options.get("FLOAT_CMP") and _float_cmp(w, g):
        return {"status": "tolerance", "rule": "author_float_cmp_rtol_1e-5", "max_rel_diff": numbers_close(w, g)[1]}
    if "..." in w and ellipsis_match(nows(w), nows(g)):
        return {"status": "differs", "kind": "cosmetic", "rule": "whitespace_only_with_stated_ellipsis"}
    tw, tg, applied = w, g, []
    for name, fn in TRANSFORMS:
        nw, ng = fn(tw, tg)
        if (nw, ng) == (tw, tg):
            continue
        tw, tg = nw, ng
        applied.append(name)
        if nows(tw) == nows(tg) or "..." in tw and ellipsis_match(nows(tw), nows(tg)):
            return {"status": "differs", "kind": "cosmetic", "rule": applied[-1], "transforms": applied}
        c = numbers_close(tw, tg)
        if c and c[0] in ("equal", "equal_int_float", "rtol", "printed_precision", "printed_precision_truncated"):
            return {"status": "differs", "kind": "cosmetic", "rule": applied[-1], "transforms": applied,
                    "max_rel_diff": c[1]}
    (ok_w, lw), (ok_g, lg) = literal(w), literal(g)
    if not (ok_w and ok_g):
        (ok_w, lw), (ok_g, lg) = literal(tw), literal(tg)
    if ok_w and ok_g:
        try:
            if lw == lg and type(lw) is type(lg):
                return {"status": "differs", "kind": "cosmetic", "rule": "same_python_literal"}
        except Exception:  # noqa: BLE001
            pass
    nc = numbers_close(tw, tg)
    if nc and nc[0] in ("equal", "equal_int_float"):  # 1 against 1.0
        return {"status": "differs", "kind": "cosmetic", "rule": "same_number_different_format", "transforms": applied}
    if options.get("FLOAT_CMP") and _float_cmp(tw, tg):
        return {"status": "differs", "kind": "cosmetic", "rule": applied[-1] if applied else "whitespace_only", "transforms": applied + ["author_float_cmp"]}
    if len(TOKEN.findall(tw)) > 1 and _elements(tw) == _elements(tg):
        if all(re.fullmatch(r"\{[^\[\]()]*\}", re.sub(r"<[^<>]*>", "<>", t.strip())) for t in (tw, tg)):
            return {"status": "differs", "kind": "cosmetic", "rule": "dict_or_set_shown_in_another_order", "transforms": applied}
        return {"status": "differs", "kind": "result", "rule": "same_elements_different_order_or_container", "transforms": applied}
    odd = fields_added(tw, tg)
    if odd:
        return {"status": "differs", "kind": "cosmetic", "rule": "repr_field_added_or_removed", "fields": odd, "transforms": applied}
    if nc and nc[0] == "changed" and _small_drift(tw, tg):
        return {"status": "differs", "kind": "small_drift", "rule": _small_drift(tw, tg), "max_rel_diff": nc[1], "transforms": applied}
    if nc and nc[0] == "changed":
        return {"status": "differs", "kind": "result", "rule": "number_changed", "max_rel_diff": nc[1],
                "transforms": applied}
    if isinstance(lw, str) and isinstance(lg, bytes) and ok_w and ok_g and lw.encode("latin-1", "replace") == lg:
        return {"status": "differs", "kind": "cosmetic", "rule": "python2_string_shown_for_bytes"}
    if ok_w and ok_g:
        return {"status": "differs", "kind": "result", "rule": "value_changed"}
    if not g:
        # the page shows a value and the statement now returns None: a change; for any other text, no telling
        return {"status": "differs", "kind": "result" if ok_w else "unclassified", "rule": "no_output_produced"}
    wrap = same_tokens_extra_wrapper(tw, tg)
    if wrap == "same":
        return {"status": "differs", "kind": "cosmetic", "rule": "same_values_different_wrapper", "transforms": applied}
    if wrap == "number_changed":
        return {"status": "differs", "kind": "result", "rule": "number_changed", "transforms": applied + ["wrapper_ignored"]}
    return {"status": "differs", "kind": "unclassified", "rule": "text_changed",
            "similarity": round(difflib.SequenceMatcher(None, w[:2000], g[:2000], autojunk=False).ratio(), 3)}


def stated_exception(want: str) -> tuple[str, str] | None:
    """(type name, message) of a stated traceback: as in doctest, the message starts at the first line after the
    'Traceback' header that begins at the margin with a word, and runs to the end. Without a header, the whole
    stated output must read 'SomeError: message' (documentation often shows only that)."""
    m = TRACEBACK.search(want)
    body = want[m.end():] if m else want
    pat = re.compile(r"^([A-Za-z_][\w.]*)[ ]*(?::(?P<msg>.*))?$" if m else r"\A\s*([A-Za-z_][\w.]*)[ ]*:(?P<msg>.*)$", re.M)
    hits = list(pat.finditer(textwrap.dedent(body.strip("\n"))))
    if not hits:
        return None
    h = hits[0]
    rest = textwrap.dedent(body.strip("\n"))[h.end():]
    return h.group(1).split(".")[-1], ((h.group("msg") or "") + rest).strip()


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
        if top:
            return None
        m = re.search(r"pypi\.org/project/([\w.-]+)|requires? (?:the )?[`'\"]?([\w.-]+)[`'\"]? (?:package|module|library)", msg)
        return "needs_module_not_installed_with_package:" + (m.group(1) or m.group(2)) if m else "needs_optional_dependency"
    if CREDENTIALS.search(msg):
        return "needs_credentials"
    if PROGRAM.search(msg):
        return "needs_external_program"
    if SYSLIB.search(msg):
        return "needs_system_library"
    if t in NETWORK_TYPES or set(exc.get("bases") or []) & (NETWORK_TYPES - {"URLError"}) or NETWORK.search(msg) or exc.get("errno") in (101, -2, -3, 111):
        return "needs_network"
    if t in ("FileNotFoundError", "NotADirectoryError") or re.search(r"no such file or directory", msg, re.I):
        return "needs_file_not_shipped"
    if t == "EOFError":
        return "needs_interactive_input"
    if t == "Error" and "locale" in msg or t == "TclError" or "DISPLAY" in msg or "no display" in msg.lower():
        return "needs_display_or_locale"
    if re.search(r"\b(?:pip|conda|mamba) install\b|optional dependenc|requires the '?[\w-]+'? (?:package|module|library)|"
                 r"(?:is|are) not installed|not found in your environment|must be installed|needs to be installed|[Pp]lease install", msg):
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
    if rec.get("py2_print") and not ctx.get("_py3"):
        # the line is Python 2 and stops with SyntaxError as published; the runner added the brackets to see the value
        v = classify(ex, rec, {**ctx, "_py3": True})
        if v["status"] == "not_run" or v["rule"] == "cascade_from_earlier_failure":
            return v
        same = v["status"] in ("exact", "tolerance") or v.get("kind") == "cosmetic"
        return {"status": "errors", "kind": "cosmetic" if same else v.get("kind") or "unclassified",
                "rule": "python2_print_statement" if same else "python2_print_statement_then_" + v["rule"],
                **{k: x for k, x in v.items() if k in ("exception", "max_rel_diff")}}
    if (rec.get("net") or ex.get("options", {}).get("REMOTE_DATA")) and not ctx.get("_net"):
        v = classify(ex, rec, {**ctx, "_net": True})
        if want and (v["status"] in ("exact", "tolerance") or v.get("kind") == "cosmetic"):
            return v
        base = {"exception": v["exception"]} if "exception" in v else {}
        return {"status": "not_run", "rule": "needs_network", **base}
    root = rec.get("cascade_of")
    if root is not None and root in ctx.get("roots", {}) and not ctx.get("_plain"):
        # this statement used a name that an earlier failed or skipped statement should have (re)bound
        v = classify(ex, rec, {**ctx, "_plain": True})
        if v["status"] in ("exact", "tolerance") or v.get("kind") == "cosmetic":
            return v
        rv = ctx["roots"][root]
        base = {"exception": v["exception"]} if "exception" in v else {"was_rule": v["rule"]}
        if rv.get("status") == "not_run":   # the statement it depends on could not be run: same reason
            return {"status": "not_run", "rule": rv["rule"], "root": root, "cascade": True, **base}
        return {"status": "errors" if "exception" in v else "differs", "kind": rv.get("kind") or "unclassified",
                "rule": "cascade_from_earlier_failure", "root": root, "root_rule": rv.get("rule", ""), **base}
    exc = rec.get("exc")
    wants_tb = bool(TRACEBACK.search(want))
    got = rec.get("out", "")
    if exc:
        shown = f"{exc['type']}: {exc['msg']}".strip().rstrip(":")
        base = {"exception": shown[:500]}
        se = stated_exception(want)
        if se and se[0] == exc["type"]:
            wmsg, gmsg = se[1], exc["msg"].strip()
            if nows(wmsg) == nows(gmsg) or ellipsis_match(nows(wmsg), nows(gmsg)):
                return {"status": "exact", "rule": "exception_type_and_message" if wants_tb else "exception_shown_without_traceback", **base}
            if ex.get("options", {}).get("IGNORE_EXCEPTION_DETAIL"):
                return {"status": "exact", "rule": "author_ignore_exception_detail", **base}
            return {"status": "differs", "kind": "cosmetic", "rule": "exception_message_changed", **base}
        env = environment_reason(exc, ctx.get("own_modules", set()))
        if not env and rec.get("absent_files") and exc["type"] not in ("AttributeError", "NameError", "TypeError", "ImportError", "SyntaxError"):
            env = "needs_file_not_shipped"      # the code names a file that is not there, and the library words it its own way
        if env:
            return {"status": "not_run", "rule": env, **base}
        if exc["type"] == "NameError" and exc.get("name") or rec.get("missing_name"):
            return {"status": "errors", "kind": "incomplete", "rule": "name_not_defined_in_transcript", **base}
        if wants_tb:
            return {"status": "differs", "kind": "result", "rule": "exception_type_changed", **base}
        if exc["type"] == "SyntaxError" or exc["type"] in ("IndentationError", "TabError"):
            py2 = "Missing parentheses" in exc["msg"] or re.search(r"^\s*print\s+[^(=\s]", ex["code"], re.M)
            return {"status": "errors", "kind": "result" if py2 else "unclassified",
                    "rule": "python2_syntax" if py2 else "syntax_error", **base}
        return {"status": "errors", "kind": "result", "rule": f"unexpected_exception:{exc['type']}", **base}
    if wants_tb:
        return {"status": "differs", "kind": "result", "rule": "expected_exception_not_raised"}
    if got and not want:
        return {"status": "exact", "rule": "setup_statement"}
    v = compare_output(want, got, ex.get("options"))
    if v["status"] == "differs" and ex.get("options", {}).get("IGNORE_OUTPUT"):
        return {**v, "kind": "nondeterministic", "rule": "author_ignore_output", "was_rule": v["rule"]}
    if v["status"] == "differs" and v["kind"] != "cosmetic":
        if re.search(r"__version__|\bversions?\b", ex["code"]) and len(want) < 80:
            v = {"status": "differs", "kind": "cosmetic", "rule": "version_string"}
        elif ctx.get("tainted"):
            v = {**v, "kind": "nondeterministic", "rule": "unseeded_random_or_clock_in_source", "was_rule": v["rule"]}
        elif ctx.get("files"):
            v = {**v, "kind": "environment", "rule": "depends_on_files_of_the_authors_machine", "was_rule": v["rule"]}
        elif MACHINE_PATH.search(want):
            v = {**v, "kind": "environment", "rule": "stated_output_shows_a_machine_path", "was_rule": v["rule"]}
        elif ctx.get("skipped"):
            return {"status": "not_run", "rule": "depends_on_a_step_the_author_marked_skip", "was_rule": v["rule"]}
        elif ctx.get("second_out") is not None:
            if ADDR.sub("", ctx["second_out"]) != ADDR.sub("", got):
                v = {**v, "kind": "nondeterministic", "rule": "changes_from_run_to_run", "was_rule": v["rule"]}
            else:
                v["same_in_a_second_run"] = True
    return v


STAR_IMPORT = re.compile(r"^\s*from\s+[\w.]+\s+import\s+\*", re.M)


def star_root(rec: dict | None, star: int | None) -> dict | None:
    """After 'from sherpa.ui import *' failed, a name that is not defined is one that import may have brought:
    the statement to blame is the import, not the page. Returns the record with that dependency noted."""
    if star is None or not rec or rec.get("cascade_of") is not None or (rec.get("exc") or {}).get("type") != "NameError":
        return rec
    return {**rec, "cascade_of": star}


def _names(code: str) -> tuple[set[str], set[str]]:
    """(names read, names bound) by a piece of example code; empty sets when it does not parse."""
    try:
        tree = ast.parse(code)
    except SyntaxError:
        return set(), set()
    loads = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}
    stores = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)):
            stores.add(node.name)
    return loads, stores


def file_flags(examples: list[dict]) -> list[bool]:
    """Same tracking for examples that list whatever files happen to be on the machine."""
    return taint_flags(examples, FILES)


def skip_flags(examples: list[dict]) -> list[bool]:
    """For each example: does it depend on a statement its author marked to be skipped? 'BFGS(h2).run()  # +SKIP'
    may change h2, and what is then written to 'db' from h2, and what is read back from 'db'."""
    out, tainted = [], set()
    for e in examples:
        loads, stores = _names(e["code"])
        opts = e.get("options", {})
        hit = bool(loads & tainted)
        if opts.get("SKIP"):
            shown = re.match(r"\s*(?:print\(|for |\w+\s*$)", e["code"])
            touched = set() if shown else {n for n in loads if n[:1].islower() and n not in PURE and n not in _callees(e["code"])}
            tainted |= stores | touched
        elif hit:
            tainted |= stores | _receivers(e["code"])
        else:
            tainted -= stores
        out.append(hit)
    return out


PURE = {"print", "len", "np", "plt", "pd", "range", "str", "type", "list", "dict", "sorted", "repr", "time", "os", "sys"}


def _callees(code: str) -> set[str]:
    try:
        return {n.func.id for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
    except SyntaxError:
        return set()


def _receivers(code: str) -> set[str]:
    """'db.write(h2)' -> {'db'}"""
    try:
        return {n.func.value.id for n in ast.walk(ast.parse(code)) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                and isinstance(n.func.value, ast.Name)} - PURE
    except SyntaxError:
        return set()


def taint_flags(examples: list[dict], what: re.Pattern = NONDET) -> list[bool]:
    """For each example: does it call unseeded randomness or the clock itself, or read a variable that was
    computed from such a call earlier in the source? Tracked by variable name, so an unrelated later example
    in the same page is not tainted."""
    out, tainted, seeded = [], set(), False
    for e in examples:
        code = e["code"]
        loads, stores = _names(code)
        m = re.fullmatch(r"\s*(\w+)\.\w+\s*=.*", code, re.S)
        if m:
            stores = stores | {m.group(1)}      # a.val = lambda: time()
        if what is NONDET and SEEDED.search(code):
            seeded = True
        hit = bool(what.search(code)) and not seeded or bool(loads & tainted)
        if hit:
            tainted |= stores
        else:
            tainted -= stores if not m else set()
        out.append(hit)
    return out
