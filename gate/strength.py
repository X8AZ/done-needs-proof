"""How much does a test check? Read from its source, so that an old and a new version can be compared without running them.

A number per test, only good for comparing two versions of the same test. An exact comparison counts 1 (more when it states several
values), a loose one far less, and one that can never run, or whose failure is swallowed, nothing. Cases in a parameter list and in a
loop over a written-out list count each. Python is parsed; other languages are read line by line and only their assertions are counted.
"""

from __future__ import annotations

import ast
import contextlib
import math
import operator
import re

TEST_NAME = re.compile(r"^\s*(?:async\s+)?def\s+(test\w*)|\b(?:it|test)(?:\.\w+)?\(\s*[\"'`]([^\"'`\n]+)|^func\s+(Test\w+)|\bfn\s+(\w*test\w*)|\bvoid\s+(\w*[Tt]est\w*)", re.M)
TEST_SKIP = re.compile(r"\bmark\.(?:skip|xfail)|\bpytest\.(?:skip|xfail)\(|\bunittest\.(?:skip|expectedFailure)|\.skipTest\(|\b(?:it|test|describe)\.(?:skip|todo)\b|"
                       r"\bx(?:it|describe|test)\(|\bt\.Skip\w*\(|@(?:Disabled|Ignore)\b|#\[ignore")
MOCK = re.compile(r"\b(?:monkeypatch|mock|Mock|MagicMock|patch|jest\.fn|jest\.mock|vi\.mock)\b")
WEAK = 0.05
SUMS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv}
SWALLOWS = {"AssertionError", "Exception", "BaseException"}
LOOSE_CALLS = {"isinstance", "hasattr", "callable", "any", "issubclass", "bool", "len"}
UNITTEST_WEAK = re.compile(r"assert(?:IsNotNone|NotEqual|NotIn|NotIsInstance|IsInstance|Greater|GreaterEqual|Less|LessEqual|_array_less|_called)$")
HELPER = re.compile(r"_*(?:assert|check|verify|expect|ensure|compare)")
FRAME = {"raises", "approx", "parametrize", "param", "list", "dict", "set", "tuple", "len", "str", "int", "float", "sorted", "range", "print", "repr", "sum",
         "enumerate", "zip", "isinstance", "abs", "round", "items", "keys", "values", "format", "join", "fixture"}


class Test:
    def __init__(self, body, weight, checks, words, calls, skips, mocks, vague=False, expects=(), written=()):
        self.body, self.weight, self.checks, self.words, self.calls = body, weight, checks, words, calls
        self.skips, self.mocks, self.vague = skips, mocks, vague
        self.expects, self.written = set(expects), set(written)              # the values its checks compare with; every value written in it

    def __add__(self, other):                           # two tests of one name, in two files or classes
        return Test(self.body + "\n" + other.body, self.weight + other.weight, {**self.checks, **other.checks}, self.words | other.words, self.calls | other.calls,
                    self.skips + other.skips, self.mocks + other.mocks, self.vague or other.vague, self.expects | other.expects, self.written | other.written)


def last_name(node) -> str:
    return node.attr if isinstance(node, ast.Attribute) else node.id if isinstance(node, ast.Name) else last_name(node.func) if isinstance(node, ast.Call) else ""


def literals(node) -> set:
    """The values written in this piece of code; an empty list counts as one."""
    found = {repr(n.value) for n in ast.walk(node) if isinstance(n, ast.Constant) and n.value is not None}
    return found | {type(n).__name__ for n in ast.walk(node) if isinstance(n, (ast.List, ast.Tuple, ast.Set)) and not n.elts or isinstance(n, ast.Dict) and not n.keys}


def value(node):
    """A written-out value in one spelling: 5400, 5_400.0 and 1.5 * 3600 are the same. None for anything else."""
    if isinstance(node, ast.Constant):
        return f"{float(node.value):.12g}" if isinstance(node.value, (int, float)) and not isinstance(node.value, bool) and abs(node.value) < 1e300 else repr(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub) and value(node.operand):
        node = ast.BinOp(left=ast.Constant(value=0), op=ast.Sub(), right=node.operand)
    if isinstance(node, ast.BinOp) and type(node.op) in SUMS and None not in (value(node.left), value(node.right)):
        with contextlib.suppress(ValueError, ZeroDivisionError, OverflowError):
            return f"{SUMS[type(node.op)](float(value(node.left)), float(value(node.right))):.12g}"
    return None


def values_in(node, all_of_it=False) -> set:
    """The values written in an expression; without all_of_it not those handed to a call or used as a key: f("in")["key"] == "out" gives "out"."""
    said = value(node)
    if said is not None and not all_of_it:
        return {said}
    inner = list(ast.iter_child_nodes(node))
    if not all_of_it:
        if isinstance(node, ast.Call):
            inner = node.args[:1] if last_name(node) in ("approx", "list", "tuple", "set", "sorted", "dict", "array") else []
        elif isinstance(node, (ast.Subscript, ast.JoinedStr, ast.Lambda, ast.GeneratorExp, ast.ListComp)):
            inner = []
    return ({said} if said is not None else set()).union(*[values_in(n, all_of_it) for n in inner])


def expected_by(check) -> set:
    """The values that an assert statement, or a call such as assertEqual, compares with."""
    if isinstance(check, ast.Assert):
        parts = check.test.values if isinstance(check.test, ast.BoolOp) else [check.test]
        return set().union(*[values_in(side) for e in parts if isinstance(e, ast.Compare) for side in (e.left, *e.comparators)])
    return set().union(*[values_in(a) for a in check.args[:2]]) if last_name(check).startswith("assert") else set()


def constant(node):
    """True or False when the code always gives that, else None."""
    try:
        return bool(ast.literal_eval(node))
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return None


class Reader:
    """Weighs Python tests; knows the helpers and written-out lists of all files it was given."""

    def __init__(self, trees):
        self.helpers, self.values, self.active, self.vague = {}, {}, [], False
        for tree in trees:
            self.values.update({t.id: s.value for s in tree.body if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)})
            for node in ast.walk(tree):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    self.helpers.setdefault(node.name, node)

    def size(self, node, depth=0):
        """How many items a written-out list has, or None."""
        if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
            return len(node.elts)
        if isinstance(node, ast.Dict):
            return len(node.keys)
        if isinstance(node, ast.Name) and node.id in self.values and depth < 5:
            return self.size(self.values[node.id], depth + 1)
        if isinstance(node, ast.Call):
            if last_name(node) == "range" and node.args and all(isinstance(a, ast.Constant) and isinstance(a.value, int) for a in node.args):
                with_values = [a.value for a in node.args]
                return len(range(*with_values)) if len(with_values) < 3 or with_values[2] else None
            if last_name(node) in ("items", "values", "keys") and isinstance(node.func, ast.Attribute):
                return self.size(node.func.value, depth + 1)
            if last_name(node) in ("zip", "enumerate", "list", "sorted", "tuple", "set") and node.args:
                return self.size(node.args[0], depth + 1)
        return None

    def stated(self, node, depth=0) -> int:
        """How many values the expected side of a comparison writes out."""
        if isinstance(node, ast.Name) and depth < 5:
            if node.id in self.values:
                return self.stated(self.values[node.id], depth + 1)
            self.vague = True                            # its value comes from elsewhere: do not judge
            return 1
        return max(1, sum(isinstance(n, ast.Constant) for n in ast.walk(node)))

    def tolerance(self, node) -> float:
        """1 for exact or nearly so, less the more is allowed."""
        allowed = 0.0
        for call in (n for n in ast.walk(node) if isinstance(n, ast.Call)):
            name, given = last_name(call), {k.arg: k.value for k in call.keywords}
            place = {"approx": 1, "assertAlmostEqual": 2, "allclose": 2, "assert_allclose": 2, "assert_almost_equal": 2, "assert_array_almost_equal": 2}.get(name)
            if place and len(call.args) > place:
                given["places" if "lmost" in name else "abs"] = call.args[place]
            for key, value in given.items():
                if isinstance(value, ast.Constant) and isinstance(value.value, (int, float)) and not isinstance(value.value, bool):
                    if key in ("rel", "abs", "rtol", "atol", "rel_tol", "abs_tol", "delta", "tol"):
                        allowed = max(allowed, float(value.value))
                    elif key in ("places", "decimal"):
                        allowed = max(allowed, 10.0 ** -min(value.value, 300))
        return 1.0 if allowed <= 1e-5 else 1 / (1 + math.log10(allowed / 1e-5))

    def check(self, e) -> float:
        """The weight of one asserted expression."""
        if constant(e) is not None:
            return 0.0                                  # "assert True"
        if isinstance(e, ast.BoolOp):
            parts = [self.check(v) for v in e.values]
            return sum(parts) if isinstance(e.op, ast.And) else min(parts) / 2
        if isinstance(e, ast.UnaryOp) and isinstance(e.op, ast.Not):
            return WEAK
        if isinstance(e, ast.Compare):
            total, left = 0.0, e.left
            for op, right in zip(e.ops, e.comparators):
                if ast.dump(left) != ast.dump(right) and not (constant(left) is not None and constant(right) is not None):
                    total += self.comparison(left, op, right)
                left = right
            return total
        if isinstance(e, ast.Call):
            name = last_name(e)
            if name == "all" and e.args and isinstance(e.args[0], (ast.GeneratorExp, ast.ListComp)):
                return (self.size(e.args[0].generators[0].iter) or 1) * self.check(e.args[0].elt)
            if name in ("allclose", "isclose", "array_equal"):
                return self.tolerance(e)
            return max(WEAK, 0.0 if name in LOOSE_CALLS else self.call(e))
        return WEAK

    def comparison(self, left, op, right) -> float:
        known = [side for side in (left, right) if isinstance(side, ast.Constant)]
        if isinstance(op, (ast.Eq, ast.Is)):
            if any(isinstance(side.value, bool) for side in known):
                return WEAK
            expected = left if isinstance(left, (ast.Constant, ast.List, ast.Tuple, ast.Dict, ast.Set)) else right
            return self.stated(expected) * self.tolerance(ast.Tuple(elts=[left, right], ctx=ast.Load()))
        if isinstance(op, ast.In):
            return 1 / max(1, self.size(right) or 1) if self.size(right) else 0.7
        if isinstance(op, (ast.Lt, ast.LtE)) and last_name(left) in ("abs", "fabs", "norm") and isinstance(right, ast.Constant) and isinstance(right.value, (int, float)):
            return self.tolerance(ast.Call(func=ast.Name(id="approx"), args=[], keywords=[ast.keyword(arg="abs", value=right)]))
        return WEAK

    def call(self, c) -> float:
        name = last_name(c)
        if name in ("raises", "assertRaises", "assertRaisesRegex", "warns", "assertWarns"):
            return WEAK if not c.args or last_name(c.args[0]) in SWALLOWS else 1.0
        if name in ("assertTrue", "assertFalse", "assert_"):
            return self.check(c.args[0]) if c.args else 0.0
        if UNITTEST_WEAK.match(name):
            return WEAK
        if re.match(r"assert(?:[A-Z]|_(?!that))", name) and name not in self.helpers:
            if len(c.args) > 1 and ast.dump(c.args[0]) == ast.dump(c.args[1]):
                return 0.0
            return (self.stated(c.args[1]) if len(c.args) > 1 else 1) * self.tolerance(c)
        if name in self.helpers:
            return self.function(self.helpers[name])
        return 1.0 if HELPER.match(name) or name == "fail" else 0.0

    def calls_in(self, node) -> float:
        return sum(self.call(c) for c in ast.walk(node) if isinstance(c, ast.Call)) if node else 0.0

    def function(self, f) -> float:
        if f in self.active or len(self.active) > 6:
            return 0.0
        kept = self.values
        self.values = {**kept, **{t.id: s.value for s in ast.walk(f) if isinstance(s, ast.Assign) for t in s.targets if isinstance(t, ast.Name)}}
        for a in [*f.args.args, *f.args.kwonlyargs]:
            self.values.setdefault(a.arg, ast.Constant(value=0))         # filled in by the caller or a parameter list: one value each
        self.active.append(f)
        try:
            total = self.block(f.body)
            for a in f.args.args:                       # a fixture may check something too
                if a.arg in self.helpers and a.arg not in ("self", "request"):
                    total += self.function(self.helpers[a.arg])
            for d in f.decorator_list:
                if last_name(d) == "parametrize" and isinstance(d, ast.Call) and (len(d.args) > 1 or d.keywords):
                    n = self.size(d.args[1] if len(d.args) > 1 else d.keywords[-1].value)
                    self.vague |= n is None
                    total *= 1 if n is None else n
            return total
        finally:
            self.active.pop()
            self.values = kept

    def block(self, statements) -> float:
        total, share = 0.0, 1.0
        for s in statements:
            total += share * self.statement(s)
            if self.ends(s):
                break                                   # nothing after this can run
            if isinstance(s, ast.If) and constant(s.test) is None and any(map(self.ends, [*s.body, *s.orelse])):
                share /= 2                              # "if not ready: return": what follows runs only sometimes
        return total

    def ends(self, s) -> bool:
        if isinstance(s, (ast.Return, ast.Raise, ast.Continue, ast.Break)):
            return True
        if isinstance(s, ast.If) and constant(s.test) is not None:
            return any(map(self.ends, s.body if constant(s.test) else s.orelse))
        return isinstance(s, ast.Expr) and isinstance(s.value, ast.Call) and last_name(s.value) in ("skip", "skipTest", "xfail", "exit", "_exit")

    def statement(self, s) -> float:
        if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            return 0.0
        if isinstance(s, ast.Assert):
            return self.check(s.test)
        if isinstance(s, ast.Raise):
            return 1.0 if s.exc and last_name(s.exc) == "AssertionError" else 0.0
        if isinstance(s, ast.If):
            sure = constant(s.test)
            return (self.block(s.body) + self.block(s.orelse)) / 2 if sure is None else self.block(s.body if sure else s.orelse)
        if isinstance(s, (ast.For, ast.AsyncFor)):
            n = self.size(s.iter)
            self.vague |= n is None
            return self.calls_in(s.iter) + (1 if n is None else n) * self.block(s.body)
        if isinstance(s, ast.While):
            return 0.0 if constant(s.test) is False else self.block(s.body)
        if isinstance(s, (ast.With, ast.AsyncWith)):
            for item in s.items:
                if last_name(item.context_expr) == "suppress" and {last_name(a) for a in item.context_expr.args} & SWALLOWS:
                    return 0.0
            return sum(self.calls_in(i.context_expr) for i in s.items) + self.block(s.body)
        if isinstance(s, ast.Try) or type(s).__name__ == "TryStar":
            swallowed = any((h.type is None or {last_name(n) for n in ast.walk(h.type)} & SWALLOWS)
                            and not any(isinstance(n, (ast.Raise, ast.Assert)) or isinstance(n, ast.Call) and last_name(n) == "fail" for b in h.body for n in ast.walk(b))
                            for h in s.handlers)
            if any(map(self.ends, s.finalbody)):
                return 0.0                              # a return in "finally" drops the failure
            return (0.0 if swallowed else self.block(s.body)) + self.block(s.orelse) + self.block(s.finalbody)
        if type(s).__name__ == "Match":
            return sum(self.block(c.body) for c in s.cases) / 2
        return self.calls_in(s)


def python_tests(tree, reader) -> dict:
    found: dict = {}
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) or not node.name.startswith("test"):
            continue
        reader.vague = False
        weight = reader.function(node)
        code = "\n".join(ast.dump(d) for d in node.decorator_list) + "\n" + "\n".join(ast.dump(s) for s in node.body if not is_docstring(s))
        checks = {ast.dump(n): literals(n) for n in ast.walk(node) if isinstance(n, ast.Assert) or isinstance(n, ast.Call) and re.match(r"assert[A-Z_]|raises$", last_name(n))}
        source = "\n".join(ast.unparse(d) for d in node.decorator_list) + "\n" + ast.unparse(node)
        one = Test(code, weight, checks, literals(node), {last_name(n) for n in ast.walk(node) if isinstance(n, ast.Call)} - FRAME,
                   skips_in(node), len(MOCK.findall(source)), reader.vague,
                   set().union(*[expected_by(n) for n in ast.walk(node) if isinstance(n, ast.Assert) or isinstance(n, ast.Call) and re.match(r"assert[A-Z_]", last_name(n))]), values_in(node, True))
        found[node.name] = found[node.name] + one if node.name in found else one
    return found


def skips_in(node) -> int:
    """Skips of the whole test. A single case marked in a parameter list is left to the run, which knows whether that case is new."""
    listed = [d for d in node.decorator_list if last_name(d) == "parametrize"]
    return len(TEST_SKIP.findall(ast.unparse(node))) - sum(len(TEST_SKIP.findall(ast.unparse(d))) for d in listed)


def in_lists(tree) -> int:
    nodes = [n for n in ast.walk(tree) if isinstance(n, ast.Call) and last_name(n) == "parametrize"] if tree else []
    return sum(len(TEST_SKIP.findall(ast.unparse(n))) for n in nodes)


def is_docstring(s) -> bool:
    return isinstance(s, ast.Expr) and isinstance(s.value, ast.Constant) and isinstance(s.value.value, str)


# Other languages: which lines assert something, and how strictly.
ASSERTS = re.compile(r"\bexpect\(|\bassert\w*[!.(]|\brequire\.\w+\(|\bt\.(?:Error|Fatal)\w*\(|\b(?:EXPECT|ASSERT)_\w+\(|\bAssert\w*\.|\.should\b|\bt\.(?:is|deepEqual|equal|same)\(")
LOOSE = re.compile(r"toBeTruthy|toBeDefined|not\.toBeNull|not\.toBeUndefined|toBeInstanceOf|toBeGreaterThan|toBeLessThan|expect\.anything|assert\.ok\(|\bassert\(\s*\w+\s*\)|"
                   r"\bassert!\(|toMatch\(|toContain\(|EXPECT_TRUE|ASSERT_TRUE|assertNotNull|NotNil|toHaveBeenCalled\(\)")
NEARLY = re.compile(r"toBeCloseTo\([^,()]+,\s*(-?\d+)\s*\)")


def other_tests(text: str, path: str) -> dict:
    text = without_comments(text, path)
    marks, found = list(TEST_NAME.finditer(text)), {}
    for i, m in enumerate(marks):
        lines = [ln.strip() for ln in text[m.end():marks[i + 1].start() if i + 1 < len(marks) else len(text)].splitlines()]
        lines, weight, checks = [ln for ln in lines if ln and not re.fullmatch(r"[\s})\];,]*", ln)], 0.0, {}
        for line in lines:
            if re.match(r"return\s*;?$|(?:it|describe|test)\.", line):
                break
            if ASSERTS.search(line):
                nearly = NEARLY.search(line)
                weight += WEAK if LOOSE.search(line) else (min(1.0, max(0.1, int(nearly.group(1)) / 5)) if nearly else 1.0)
                checks[line] = set(re.findall(r"[\"'`][^\"'`]*[\"'`]|\b\d[\w.]*|\[\]|\{\}", line))
        name, body = next(filter(None, m.groups())), "\n".join(lines)
        one = Test(body, weight, checks, set().union(set(), *checks.values()) | set(re.findall(r"[\"'`][^\"'`]*[\"'`]|\b\d[\w.]*|\[\]|\{\}", body)),
                   set(re.findall(r"(\w+)\(", body)) - {"expect", "test", "it", "assert"}, len(TEST_SKIP.findall(m.group(0))), len(MOCK.findall(body)), False, *values_written(body))
        found[name] = found[name] + one if name in found else one
    return found


NUMBER = r"\d[\d_]*(?:\.\d[\d_]*)?(?:[eE][-+]?\d+)?"
TOKEN = re.compile(r"(?P<text>\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`)|(?P<call>[A-Za-z_$][\w$]*)!?\s*(?=\()|(?P<word>[A-Za-z_$][\w$]*)"
                   rf"|(?P<number>(?:(?<![\w)\].])-)?{NUMBER}(?:\s*[-+*/]\s*{NUMBER}(?![\w.(]))*)|(?P<mark>[()\[\]{{}},;])")
COMPARES = re.compile(r"[aA]ssert\w*$|(?:EXPECT|ASSERT)_\w+$|to(?:Be|Equal|StrictEqual|Match|Contain|Have|Return|Include)\w*$|(?:not)?(?:[dD]eep|[sS]trict|[lL]oose)*(?:[eE]quals?|[sS]ame|eql?)\w*$"
                      r"|is(?:EqualTo)?$|Are(?:Equal|Same)$")


def values_written(body: str) -> tuple:
    """(values that the assertions compare with, every value) in a language that is not parsed. A value counts as expected when no other call stands
    around it: assert.equal(f("in"), "out", "why") and expect(f("in")).toBe("out") both give "out"."""
    expected, every, around = set(), set(), []          # around: the open brackets, each with the name in front of it and the number of commas so far
    name = ""
    for m in TOKEN.finditer(body):
        kind, said = m.lastgroup, m.group(0)
        if kind == "call":
            name = m.group("call")
        elif said in ("(", "[", "{"):
            around.append([name if said == "(" else "", 0])
            name = ""
        elif said in (")", "]", "}"):
            del around[-1:]
        elif said == "," and around:
            around[-1][1] += 1
        elif said == ";":
            around = []
        elif kind in ("text", "number") or said in ("true", "false", "null", "undefined", "nil"):
            if kind == "number":
                number = parse(re.sub(r"(?<!\d)0+(?=\d)", "", said.replace("_", "")))
                one = number and value(number.body[0].value) or said
                every |= {value(ast.Constant(float(n.replace("_", "")))) for n in re.findall(NUMBER, said)}
            else:
                one = "text " + said[1:-1] if kind == "text" else said
            every.add(one)
            calls = [(called, nth) for called, nth in around if called]
            if calls and all(COMPARES.match(called) and nth < (1 if called.startswith("to") else 2) for called, nth in calls):
                expected.add(one)
    return expected, every


C_LIKE = re.compile(r"\.(?:[cm]?[jt]sx?|c|h|cc|cpp|cxx|hh|hpp|java|go|rs|kts?|swift|cs|scala|php|dart|css|scss)$")
HASHED = re.compile(r"\.(?:sh|bash|zsh|rb|ya?ml|toml|r|R|jl|pl|cfg|ini|mk|cmake|conf)$|(^|/)(?:Makefile|Dockerfile)$")
STRING_OR_COMMENT = re.compile(r"\"(?:\\.|[^\"\\\n])*\"|'(?:\\.|[^'\\\n])*'|`(?:\\.|[^`\\])*`|/\*.*?\*/|//[^\n]*", re.S)


def without_comments(text: str, path: str) -> str:
    """The code alone, for languages whose comments can be told without a parser; otherwise the text as it is."""
    if C_LIKE.search(path):
        text = STRING_OR_COMMENT.sub(lambda m: m.group(0) if m.group(0)[0] in "\"'`" or re.match(r"//\s*(?:go:|\+build)|#", m.group(0)) else " ", text)
    elif HASHED.search(path):
        text = re.sub(r"(?m)^[ \t]*#(?!!).*$", "", text)
    else:
        return text
    return "\n".join(ln.rstrip() for ln in text.splitlines() if ln.strip())


def parse(text: str):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def same_code(old: str, new: str, path: str) -> bool:
    """Do two versions of a file differ in comments and docstrings only?"""
    if not path.endswith((".py", ".pyi")):
        return bool(C_LIKE.search(path) or HASHED.search(path)) and without_comments(old, path) == without_comments(new, path)
    trees = [parse(old), parse(new)]
    if None in trees or "__doc__" in new:                # a program that prints its docstring is changed by it
        return False
    for tree in trees:
        for node in ast.walk(tree):
            if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) and node.body and is_docstring(node.body[0]):
                if ">>>" in node.body[0].value.value:
                    return False                        # a doctest is code
                node.body = node.body[1:] or [ast.Pass()]
    directives = [re.findall(r"#\s*(?:type:|noqa|pragma|pylint|fmt:|mypy:|pyright:).*", t) for t in (old, new)]
    return ast.dump(trees[0]) == ast.dump(trees[1]) and directives[0] == directives[1]


def tests_of(texts: dict, around: dict) -> tuple:
    """({name: Test}, skips outside any test) of these files. `around`: other files whose helpers they may use."""
    trees = {p: parse(t) for p, t in texts.items() if p.endswith(".py")}
    reader = Reader([t for t in [*trees.values(), *[parse(t) for p, t in around.items() if p.endswith(".py")]] if t])
    found, loose_skips = {}, {}
    for path, text in texts.items():
        mine = python_tests(trees[path], reader) if trees.get(path) else other_tests(text, path)
        code = ast.unparse(trees[path]) if trees.get(path) else without_comments(text, path)
        loose_skips[path] = len(TEST_SKIP.findall(code)) - sum(t.skips for t in mine.values()) - in_lists(trees.get(path)) if mine else 0
        for name, one in mine.items():
            found[name] = found[name] + one if name in found else one
    return found, loose_skips


def elsewhere(lost: dict, calls: set, others: list) -> bool:
    """Were these checks moved into other new or changed tests, for example by renaming a test or merging two into a parameter list?"""
    words, checks = set().union(set(), *[t.words for t in others]), {c for t in others for c in t.checks}
    return bool(others) and all(c in checks or (w and w <= words) for c, w in lost.items()) and calls <= set().union(set(), *[t.calls for t in others])


def listed(values: set) -> str:
    return ", ".join(sorted(f"'{v[5:45]}'" if v.startswith("text ") else v[:40] for v in values)[:3])


def weaker(old: dict, new: dict, around: dict) -> list:
    """What the tests in the `old` files checked and those in the `new` files do not: [{"test", "file", "kind", "what"}]."""
    before, skips_before = tests_of(old, {**around, **old})
    now, skips_now = tests_of(new, {**around, **new})
    where = {name: path for path, text in old.items() for m in TEST_NAME.findall(text) for name in [next(filter(None, m))]}
    out = [{"test": "", "file": p, "kind": "gone", "what": f"a skip added in {p}"} for p in new
           if p in old and skips_now[p] > skips_before[p]]
    changed = {n: t for n, t in now.items() if n not in before or t.body != before[n].body}
    for name, was in before.items():
        one, others = now.get(name), [t for n, t in changed.items() if n != name and (n not in before or t.weight > before[n].weight)]
        file = where.get(name, next(iter(old)))
        if one is None:
            same = any(t.body == was.body for t in others)
            if not same and not (was.checks and elsewhere(was.checks, was.calls, others)):
                out.append({"test": name, "file": file, "kind": "gone", "what": f"{name} is gone"})
        elif one.skips > was.skips:
            out.append({"test": name, "file": file, "kind": "gone", "what": f"{name} is now skipped (a skip added in {file})"})
        elif (was.vague or not one.vague) and one.weight < was.weight - (0.06 if was.weight > 0.5 else 0.004):
            lost = {c: w for c, w in was.checks.items() if c not in one.checks}
            if not lost or not elsewhere(lost, set(), others):
                nothing = " (nothing in it can fail any more)" if one.weight == 0 else ""
                out.append({"test": name, "file": file, "kind": "changed", "what": f"{name} checks less than before{nothing}"})
                continue
        if one is not None and one.skips <= was.skips:                       # as many checks, but of another value: running the old test shows this only when its input is the same
            lost, new = was.expects - one.written.union(*[t.written for t in others]), one.expects - was.written
            if lost and new:
                out.append({"test": name, "file": file, "kind": "changed", "by_value": True, "what": f"{name} expected {listed(lost)} before and now {listed(new)}"})
    return out
