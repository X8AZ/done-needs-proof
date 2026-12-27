"""Tests for the extractor and the grading rules. Run: python -m pytest -q rerun/tests"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import classify as c  # noqa: E402
import extract as x  # noqa: E402
import rig  # noqa: E402


def v(want, got, **opt):
    r = c.compare_output(want, got, opt)
    return r["status"], r.get("kind"), r["rule"]


def test_exact_and_author_elision():
    assert v("4", "4\n") == ("exact", None, "exact_text")
    assert v("<Foo at 0x...>", "<Foo at 0x7f00dead>") == ("exact", None, "stated_ellipsis")
    assert v("a  b", "a b", NORMALIZE_WHITESPACE=True)[2] == "author_normalize_whitespace"


def test_tolerance_is_stated_and_integers_are_exact():
    assert v("-0.95892427466313845+/-0.2836621854632263", "-0.9589242746631385+/-0.28366218546322625")[0] == "tolerance"
    assert v("0.333", "0.3333333333333333") == ("tolerance", None, "numeric_printed_precision")
    assert v("3", "4") == ("differs", "result", "number_changed")
    assert v("3", "3.2") == ("differs", "result", "number_changed")
    assert v("mass=139.57061 ± 0.00024 MeV", "mass=139.57039 ± 0.00018 MeV") == ("differs", "result", "number_changed")


def test_cosmetic_rules():
    assert v("array([ 1.,  2.])", "array([1., 2.])") == ("differs", "cosmetic", "whitespace_only")
    assert v('Quantity(7.07, "meter")', 'Quantity(np.float64(7.07), "meter")') == ("differs", "cosmetic", "numpy2_scalar_repr")
    assert v("array([ True, False, False], dtype=bool)", "array([ True, False, False])") == ("differs", "cosmetic", "numpy_array_dtype_or_shape")
    assert v("{1, 2, 3}", "{3, 1, 2}") == ("differs", "cosmetic", "same_python_literal")
    assert v("u'abc'", "'abc'") == ("differs", "cosmetic", "python2_repr")
    assert v("1", "1.0") == ("differs", "cosmetic", "same_number_different_format")
    assert v("0.89629629629629637", "0.8962962962962964") == ("tolerance", None, "numeric_same_value_more_digits")
    assert v("1537.85 degree_Celsius", "<Quantity(1538.0, 'degree_Celsius')>") == ("differs", "result", "number_changed")
    assert v("<Quantity(9.8, 'meter / second ** 2')>", 'Quantity(9.8, "meter / second ** 2")')[:2] == ("differs", "cosmetic")
    assert v("1055.056 joule", 'Quantity(1055.056, "joule")') == ("differs", "cosmetic", "same_values_different_wrapper")


def test_result_and_unclassified():
    assert v("'JLLFSH'", "'JLYFSH'") == ("differs", "result", "value_changed")
    assert v("True", "False") == ("differs", "result", "value_changed")
    assert v("5 apples", "5 rotten apples") == ("differs", "unclassified", "text_changed")
    assert v("x is valid", "x is not valid") == ("differs", "unclassified", "text_changed")
    assert v("<Quantity(1.98287528e+14, 'fathom / fortnight')>", 'Quantity(198287924976377.94, "fathom / fortnight")') == ("differs", "result", "number_changed")
    assert v("42", "") == ("differs", "unclassified", "no_output_produced")


def cl(code, want, rec, **ctx):
    r = c.classify({"code": code, "want": want, "options": {}}, rec, {"own_modules": {"pkg"}, **ctx})
    return r["status"], r.get("kind"), r["rule"]


def exc(t, msg, **kw):
    return {"out": "", "exc": {"type": t, "msg": msg, **kw}}


def test_exceptions_and_environment():
    tb = "Traceback (most recent call last):\n    ...\nValueError: bad"
    assert cl("f()", tb, exc("ValueError", "bad")) == ("exact", None, "exception_type_and_message")
    assert cl("f()", tb, exc("ValueError", "worse")) == ("differs", "cosmetic", "exception_message_changed")
    assert cl("f()", tb, exc("TypeError", "bad")) == ("differs", "result", "exception_type_changed")
    assert cl("f()", tb, {"out": "1"}) == ("differs", "result", "expected_exception_not_raised")
    assert cl("import pandas", "1", exc("ModuleNotFoundError", "No module named 'pandas'", name="pandas"))[0] == "not_run"
    assert cl("import pkg.sub", "1", exc("ModuleNotFoundError", "No module named 'pkg.sub'", name="pkg.sub"))[0] == "errors"
    assert cl("get()", "1", exc("OSError", "[Errno 101] Network is unreachable", errno=101)) == ("not_run", None, "needs_network")
    assert cl("x", "1", exc("NameError", "name 'x' is not defined", name="x")) == ("errors", "unclassified", "name_not_defined_in_transcript")
    assert cl("print x", "1", exc("SyntaxError", "Missing parentheses in call to 'print'")) == ("errors", "result", "python2_syntax")
    assert cl("f()", "1", exc("AttributeError", "gone")) == ("errors", "result", "unexpected_exception:AttributeError")
    assert cl("f()", "1", None, why_missing="package_time_limit") == ("not_run", None, "package_time_limit")
    assert cl("random.random()", "0.5", {"out": "0.7"}, tainted=True) == ("differs", "nondeterministic", "unseeded_random_or_clock_in_source")


def test_cascade_takes_its_root():
    roots = {0: {"status": "not_run", "rule": "needs_network"}, 1: {"status": "errors", "kind": "result", "rule": "unexpected_exception:KeyError"}}
    r = {"out": "", "exc": {"type": "NameError", "msg": "name 'd' is not defined", "name": "d"}, "cascade_of": 0}
    assert cl("d", "1", r, roots=roots) == ("not_run", None, "needs_network")
    r["cascade_of"] = 1
    assert cl("d", "1", r, roots=roots) == ("errors", "result", "cascade_from_earlier_failure")


def test_extract_doctest_ipython_testcode():
    md = "Intro\n\n```python\nimport math\n```\n\n```python\n>>> math.sqrt(4)\n2.0\n>>>x = 1\n>>> for i in range(2):\n...     print(i)\n0\n1\n```\ntext\n"
    ex = x.extract(md, markdown=True)
    assert [(e["style"], e["code"], e["want"]) for e in ex] == [
        ("doctest", "math.sqrt(4)", "2.0"), ("doctest", "x = 1", ""),
        ("doctest", "for i in range(2):\n    print(i)", "0\n1")]
    assert x.stated_definitions(md + "Use ``import portion as P`` first.") == {"math": ["import math"], "P": ["import portion as P"]}
    ip = "In [1]: a = 2\n\nIn [2]: a + 1\nOut[2]: 3\n\nIn [3]: print(a)\n2\n\nIn [4]: %timeit a\n10 ns\n"
    ex = x.extract(ip)
    assert [(e["code"], e["want"]) for e in ex] == [("a = 2", ""), ("a + 1", "3"), ("print(a)", "2"), ("%timeit a", "10 ns")]
    assert ex[3]["options"].get("MAGIC") and not ex[1]["options"].get("MAGIC")
    assert x.extract(">>> timeit 2*a + 3*b\n10 loops\n")[0]["options"].get("MAGIC")
    rst = ".. testsetup::\n\n    import os\n\n.. testcode::\n\n    print(1 + 1)\n\n.. testoutput::\n\n    2\n\nprose\n\n    >>> 1/0  # doctest: +SKIP\n    1\n"
    ex = x.extract(rst)
    assert [(e["style"], e["want"]) for e in ex] == [("testsetup", ""), ("testcode", "2"), ("doctest", "1")]
    assert ex[2]["options"] == {"SKIP": True}
    assert x.extract("no prompts here\n```python\nprint(1)\n```\n", markdown=True) == []


def test_doc_paths_and_tags():
    assert x.is_doc_path("docs/source/quickstart.rst") and x.is_doc_path("doc/index.md")
    assert not x.is_doc_path("README.rst") and not x.is_doc_path("docs/_build/x.rst") and not x.is_doc_path("docs/requirements.txt")
    assert x.is_history_path("docs/whatsnew/1.0.rst") and not x.is_history_path("docs/tutorial.rst")
    assert rig.pick_tag(["v1.2.3", "1.2", "v1.2.3rc1"], "pkg", "1.2.3") == "v1.2.3"
    assert rig.pick_tag(["my-pkg-1.2.3", "other"], "my_pkg", "1.2.3") == "my-pkg-1.2.3"
    assert rig.pick_tag(["v1.2.4"], "pkg", "1.2.3") is None


def test_grade_marks_omitted_import_and_time_limit():
    src = [{"source": "README", "origin": "pypi", "examples": [
        {"i": 0, "code": "np.sqrt(4)", "want": "2.0", "style": "doctest", "line": 1, "options": {}},
        {"i": 1, "code": "slow()", "want": "1", "style": "doctest", "line": 2, "options": {}},
        {"i": 2, "code": "after()", "want": "1", "style": "doctest", "line": 3, "options": {}}]}]
    ne = {"type": "NameError", "msg": "name 'np' is not defined", "name": "np"}
    recs = [{"event": "start", "source": "README", "pass": 1, "prelude": []},
            {"event": "begin", "source": "README", "pass": 1, "i": 0}, {"source": "README", "pass": 1, "i": 0, "out": "", "exc": ne},
            {"event": "begin", "source": "README", "pass": 1, "i": 1},
            {"event": "stopped", "source": "README", "pass": 1, "why": "source_time_limit"},
            {"event": "start", "source": "README", "pass": 2, "prelude": [{"name": "np", "stmt": "import numpy as np", "how": "guessed"}]},
            {"source": "README", "pass": 2, "i": 0, "out": "np.float64(2.0)\n"}]
    rows, _ = rig.grade({"name": "p", "version": "1"}, src, recs, {}, {"own_modules": {"p"}})
    got = [(r["status"], r["kind"], r["rule"]) for r in rows]
    assert got == [("errors", "cosmetic", "omitted_import"), ("not_run", None, "source_time_limit"), ("not_run", None, "after_source_time_limit")]
    assert rows[0]["repair"]["added"] == ["import numpy as np"] and rows[0]["repair"]["rule"] == "numpy2_scalar_repr"
    recs[5]["prelude"][0]["how"] = "stated"   # the same import written in the README outside the transcript
    rows, _ = rig.grade({"name": "p", "version": "1"}, src, recs, {}, {"own_modules": {"p"}})
    assert (rows[0]["status"], rows[0]["kind"], rows[0]["rule"]) == ("differs", "cosmetic", "numpy2_scalar_repr")
    assert rows[0]["stated_definitions_used"] == ["import numpy as np"]
