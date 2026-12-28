"""Tests for the extractor and the grading rules. Run: python -m pytest -q rerun/tests"""
import json
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import classify as c  # noqa: E402
import extract as x  # noqa: E402
import rig  # noqa: E402
import runner  # noqa: E402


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
    assert v("<function __main__.my_function(data:int) -> int>", "<function my_function at 0x7f473cce6f20>") == ("differs", "cosmetic", "class_or_function_repr_style")


def test_result_and_unclassified():
    assert v("'JLLFSH'", "'JLYFSH'") == ("differs", "result", "value_changed")
    assert v("True", "False") == ("differs", "result", "value_changed")
    assert v("5 apples", "5 rotten apples") == ("differs", "unclassified", "text_changed")
    assert v("x is valid", "x is not valid") == ("differs", "unclassified", "text_changed")
    assert v("<Quantity(1.98287528e+14, 'fathom / fortnight')>", 'Quantity(198287924976377.94, "fathom / fortnight")') == ("differs", "small_drift", "number_moved_less_than_1e-5")
    assert v("42", "") == ("differs", "result", "no_output_produced")       # a value was shown, now None
    assert v("some words", "") == ("differs", "unclassified", "no_output_produced")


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
    assert cl("x", "1", exc("NameError", "name 'x' is not defined", name="x")) == ("errors", "incomplete", "name_not_defined_in_transcript")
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
    # ran without error, but on a stale object left over from before the failed load: not a finding of its own
    stale = {"out": "(2, 3, 4)\n", "cascade_of": 0}
    assert cl("img.shape", "(128, 96, 24, 2)", stale, roots=roots) == ("not_run", None, "needs_network")
    assert cl("img.shape", "(2, 3, 4)", stale, roots=roots) == ("exact", None, "exact_text")
    assert cl("img.shape", "(2, 3, 4)", {"out": "(9,)\n", "cascade_of": 5}, roots=roots) == ("differs", "result", "value_changed")


def test_taint_follows_variables():
    ex = [{"code": c} for c in ["import numpy as np", "a = np.random.rand(3)", "b = a * 2", "b.sum()", "pkg.names", "a = 5", "a + 1"]]
    assert c.taint_flags(ex) == [False, True, True, True, False, False, False]


def test_statement_continued_without_dots_is_joined():
    ex = x.extract(">>> t = [f(i)\n          for i in range(3)]\n>>> for i in t:\n    print(i)\n0\n")
    assert ex[0]["code"] == "t = [f(i)\n          for i in range(3)]" and ex[0]["want"] == ""
    assert ex[1]["code"] == "for i in t:\n    print(i)" and ex[1]["want"] == "0" and ex[1]["options"]["JOINED_CONTINUATION"] == 1
    assert x.extract(">>> x = 1\n1\n")[0]["code"] == "x = 1"


def test_extract_doctest_ipython_testcode():
    md = "Intro\n\n```python\nimport math\n```\n\n```python\n>>> math.sqrt(4)\n2.0\n>>>x = 1\n>>> for i in range(2):\n...     print(i)\n0\n1\n```\ntext\n"
    ex = x.extract(md, markdown=True)
    assert [(e["style"], e["code"], e["want"]) for e in ex] == [
        ("block", "import math", ""), ("doctest", "math.sqrt(4)", "2.0"), ("doctest", "x = 1", ""),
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


def test_extract_handles_how_pages_are_really_written():
    # prompts inside a testsetup body are prompts, not code (hidden seeds were lost this way)
    ex = x.extract(".. testsetup::\n\n    >>> import numpy as np\n    >>> np.random.seed(0)\n\n>>> 1\n1\n")
    assert ex[0]["code"] == "import numpy as np\nnp.random.seed(0)"
    # '>>>' used for continuation lines
    ex = x.extract(">>> class A:\n>>>     x = 1\n>>> A.x\n1\n")
    assert [e["code"] for e in ex] == ["class A:\n    x = 1", "A.x"]
    # a comment at its own prompt between a statement and its output
    ex = x.extract(">>> f(2)\n>>>    # which is\n(3, 4)\n")
    assert len(ex) == 1 and ex[0]["want"] == "(3, 4)"
    # comment lines are not an output; a mistyped prompt ends one
    assert x.extract(">>> [1]\n# node 1\n# ...\n") == []
    assert x.extract(">>> a\n(2)\n>> b\n3\n")[0]["want"] == "(2)"
    # author's skip directives
    assert x.extract(".. doctest-skip::\n\n   >>> k\n   5\n\n>>> 1\n1\n")[0]["options"] == {"SKIP": True}
    # blocks after the last stated output are dropped, blocks before it are kept
    ex = x.extract("```python\na = 1\n```\n>>> a\n1\n```python\nb = 1\n```\n")
    assert [e["style"] for e in ex] == ["block", "doctest"]


def test_extract_finds_the_code_a_page_shows_without_prompts():
    rst = "An example follows::\n\n    # map.py\n    class P:\n        m = 1\n\nThat gives::\n\n    >>> P().m\n    1\n\nTitle\n:::::\nIn words::\n\n    word\n\n>>> 2\n2\n"
    assert [(e["style"], e["code"]) for e in x.extract(rst)] == [("block", "# map.py\nclass P:\n    m = 1"), ("doctest", "P().m"), ("doctest", "2")]
    md = "```python\nc = 1\n\n>>> c\n1\n```\n"
    assert [(e["style"], e["code"]) for e in x.extract(md, markdown=True)] == [("block", "c = 1"), ("doctest", "c")]


def test_a_failed_call_taints_its_object_unless_the_page_shows_the_error():
    assert runner.acted_on("client.connect(1).x()") == {"client"} and runner.acted_on("y = client.connect()") == set()
    assert runner.SHOWS_ERROR.search("pkg.TraitError: no") and runner.SHOWS_ERROR.search("Traceback (most recent") and not runner.SHOWS_ERROR.search("3 errors")


def test_only_known_or_declared_modules_are_added():
    d = rig.declared_extras({"info": {"requires_dist": ["numpy>=1", "beautifulsoup4>=4.13; extra == 'net'", "torch; extra == 'all'"]}})
    assert d == {"beautifulsoup4"}
    assert [rig.module_dist(m, d) for m in ("bs4", "numpy", "torch", "evil", "IPython")] == ["beautifulsoup4", "numpy", None, None, "ipython"]


def test_second_run_network_types_and_absent_files():
    def cl(want, rec, **ctx):
        r = c.classify({"code": "f('data.h5')", "want": want, "options": {}}, rec, {"own_modules": set(), **ctx})
        return r["status"], r.get("kind"), r["rule"]
    assert cl("Au, Cu", {"out": "Cu, Au\n"}, second_out="Au, Cu\n") == ("differs", "nondeterministic", "changes_from_run_to_run")
    assert cl("5.34", {"out": "5.01\n"}, second_out="5.01\n") == ("differs", "result", "number_changed")
    assert cl("1", {"exc": {"type": "DNSError", "msg": "x", "bases": ["ConnectionError"]}})[2] == "needs_network"
    e = {"type": "ValidationError", "msg": "Invalid dtype"}
    assert cl("1", {"exc": e, "absent_files": ["data.h5"]})[2] == "needs_file_not_shipped" and cl("1", {"exc": e})[1] == "result"
    assert c.compare_output("{'a': '\"x\"', 'b': 1}", "{'b': 1, 'a': '\"x\"'}")["rule"] == "same_python_literal"


def test_a_prompt_that_marks_the_output():
    e = x.extract("```python\nr = f()\nr.ok\n>>> True\n# next\nr.kind\n>>> 'A'\n```\n", True)
    assert [(r["code"], r["want"]) for r in e if r["want"]] == [("r = f()\nr.ok", "True"), ("# next\nr.kind", "'A'")]
    e = x.extract(">>> f()\nname\n>>> 5\n5\n")
    assert [(r["code"], r["want"]) for r in e if r["want"]] == [("f()", "name"), ("5", "5")]


def test_code_above_the_first_prompt_and_rst_headings():
    rst = "Title\n~~~~~\n\nAn example::\n\n    class A:\n        b = 1\n\n    \"\"\"\n    >>> A().b\n    1\n\nAnother::\n\n    import os\n    c = 2\n\n::\n\n    >>> c\n    2\n"
    e = x.extract(rst)
    assert [(r["style"], r["code"], r["want"]) for r in e] == [
        ("block", "class A:\n    b = 1", ""), ("doctest", "A().b", "1"), ("block", "import os\nc = 2", ""), ("doctest", "c", "2")]


def test_a_skipped_step_taints_what_follows_from_it():
    ex = [{"code": k, "options": o} for k, o in (("BFGS(h2).run()", {"SKIP": True}), ("db.write(h2)", {}), ("h = Atoms('H')", {}),
                                                ("e = db.get(1)", {}), ("h.x", {}), ("print(e)", {}), ("e = 3", {}), ("e", {}))]
    assert c.skip_flags(ex) == [False, True, False, True, False, True, False, False]
    r = c.classify({"code": "print(e)", "want": "5.3", "options": {}}, {"out": "5.0\n"}, {"own_modules": set(), "skipped": True})
    assert (r["status"], r["rule"]) == ("not_run", "depends_on_a_step_the_author_marked_skip")
    assert c.compare_output("'abc'", "b'abc'")["rule"] == "python2_string_shown_for_bytes"
    assert c.compare_output("'abc'", "b'abd'")["kind"] == "result"


def test_myst_code_block_directive_is_python():
    e = x.extract("```{code-block} python\n:caption: x\n\nclass B:\n    b = 1\n```\n\n```{code-block} python\n>>> B().b\n1\n```\n", True)
    assert [(r["style"], r["code"], r["want"]) for r in e] == [("block", "class B:\n    b = 1", ""), ("doctest", "B().b", "1")]


def test_dict_order_is_cosmetic_and_list_order_is_not():
    assert c.compare_output("{'a': <X at 0x7f01020304>, 'b': <Y at 0x7f01020305>}", "{'b': <Y at 0x7f01020306>, 'a': <X at 0x7f01020307>}")["kind"] == "cosmetic"
    assert c.compare_output("[<X a>, <Y b>]", "[<Y b>, <X a>]")["kind"] == "result"


def test_file_listing_and_attribute_taint():
    assert c.file_flags([{"code": s} for s in ("import os", "f = os.listdir('.')", "g = sorted(f)", "g", "h = 1", "h")]) == [False, True, True, True, False, False]
    assert c.taint_flags([{"code": s} for s in ("a = A()", "a.val = lambda: time()", "a.val")]) == [False, True, True]


def test_rules_added_after_reading_the_sample():
    def v(w, g, **o):
        r = c.compare_output(w, g, o)
        return r["status"], r.get("kind"), r["rule"]
    assert v("1.10190", "1.1019062026405517") == ("tolerance", None, "numeric_printed_precision_truncated")
    assert v("1.10180", "1.1019062026405517")[2] == "number_changed"
    assert v("<type 'numpy.ndarray'>", "<class 'numpy.ndarray'>")[1:] == ("cosmetic", "class_or_function_repr_style")
    assert v("pkg.Gene", "<class 'pkg.client.Gene'>")[1] == "cosmetic" and v("pkg.Gene", "<class 'pkg.client.Taxon'>")[1] != "cosmetic"
    assert v("'/Users/me/dev'", "'/mnt/sbx/home/dev'")[2] == "home_directory_path"
    assert v("{1, 2, 3}", "[3, 1, 2]") == ("differs", "result", "same_elements_different_order_or_container")
    assert v("L(a='x', b=1)", "L(a='x', s='A', b=1)")[2] == "repr_field_added_or_removed"
    assert v("L(a='x', b=1)", "L(a='x', s='A', b=2)")[1] != "cosmetic"
    assert v("2.00001", "2.00002", FLOAT_CMP=True) == ("tolerance", None, "author_float_cmp_rtol_1e-5") and v("2.0", "2.1", FLOAT_CMP=True)[1] == "result"
    assert v("Hi:", "Hi:\n\n  more")[0] == "exact" and v("Hi:", "Hi: more")[0] == "differs"
    assert v("2.0  # an aside", "2.0") == ("exact", None, "exact_text_authors_comment_removed")
    assert v("(0.5, 1.8e-09, -0.01720925)", "(0.5, 7.8e-09, -0.01720929)") == ("differs", "small_drift", "number_moved_less_than_1e-5")
    assert v("(0.5, 1.8e-09)", "(0.5, 7.8e-09)")[2] == "number_changed_only_near_zero" and v("(1000001, 2.0)", "(1000002, 2.0)")[1] == "result"
    assert v("f(a,\n... b)", "f(a, b)")[1] == "cosmetic"


def test_exceptions_environment_and_python2():
    def cl(code, want, rec, opts=None, **ctx):
        r = c.classify({"code": code, "want": want, "options": opts or {}}, rec, {"own_modules": {"pkg"}, **ctx})
        return r["status"], r.get("kind"), r["rule"]
    e = lambda t, m, **k: {"out": "", "exc": {"type": t, "msg": m, **k}}  # noqa: E731
    assert cl("f()", "pkg.errors.TraitError: bad\nvalue", e("TraitError", "bad value")) == ("exact", None, "exception_shown_without_traceback")
    assert cl("f()", "Traceback (most recent call last):\n  ...\nUnitsError : a unit\nof b", e("UnitsError", "a unit of b"))[0] == "exact"
    assert cl("f()", "Traceback (most recent call last):\n  ...\nValueError: a\n'b' c", e("KeyError", "a 'b' c"))[2] == "exception_type_changed"
    assert cl("g()", "1", e("CalculationFailed", "nwchem failed with error code 127"))[2] == "needs_external_program"
    assert cl("g()", "1", e("LibraryMissingError", "libftdi library not found"))[2] == "needs_system_library"
    assert cl("g()", "1", e("ValueError", "Provide API Key"))[2] == "needs_credentials"
    assert cl("g()", "1", e("KeyError", "bbox"))[1] == "result" and cl("g()", "1", {**e("KeyError", "bbox"), "net": True})[2] == "needs_network"
    assert cl("x", "2", {"out": "2\n", "net": True})[0] == "exact"
    assert cl("print x", "2", {"out": "2\n", "py2_print": True}) == ("errors", "cosmetic", "python2_print_statement")
    assert cl("print x", "2", {"out": "3\n", "py2_print": True}) == ("errors", "result", "python2_print_statement_then_number_changed")
    assert cl("y", "2", e("NameError", "name 'y' is not defined", name="y"))[1] == "incomplete"
    assert runner.fix_print("print r[0].name, 'a'") == "print(r[0].name, 'a')" and runner.fix_print("print(x)") is None


def test_runner_uses_page_blocks_only_when_the_transcript_needs_them(tmp_path):
    def run(text):
        ex = x.extract(text, markdown=True)
        for i, e in enumerate(ex):
            e["i"] = i
        spec = {"own_modules": [], "elsewhere": {}, "example_secs": 5, "source_secs": 20, "deadline_secs": 60, "sources": [
            {"source": "p", "stated": {}, "examples": [{"i": e["i"], "code": e["code"], "style": e["style"], "want": e["want"], "skip": False} for e in ex]}]}
        (tmp_path / "s.json").write_text(json.dumps(spec))
        out = subprocess.run([sys.executable, "-I", runner.__file__, str(tmp_path / "s.json")], capture_output=True, text=True, timeout=60).stdout
        recs = [json.loads(ln) for ln in out.split("\n") if ln]
        src = [{"source": "p", "origin": "t", "examples": ex, "stated": {}}]
        rows, _ = rig.grade({"name": "p", "version": "1"}, src, recs, {}, {"own_modules": set()})
        return rows, max(r["pass"] for r in recs if "pass" in r)
    rows, passes = run("```python\nstore = []\nstore.append(4)\n```\n>>> store\n[4]\n>>> nope\n1\n")
    assert passes >= 2 and rows[0]["status"] == "exact" and rows[0]["page_code_blocks_used"]
    assert (rows[1]["kind"], rows[1]["rule"]) == ("incomplete", "name_not_defined_in_transcript")
    rows, passes = run("```python\na = 9\n```\n>>> a = 1\n>>> a\n1\n")
    assert passes == 1 and "page_code_blocks_used" not in rows[0]


# ---- rules changed after the second reader's 40 rows

def test_float_cmp_accepts_the_spacing_the_authors_checker_accepts():
    # astropy docs/coordinates/transforming.rst#6
    want, got = "( 229.27251463, -1.12844288)>", "(229.27251463, -1.12844288)>"
    assert v(want, got, FLOAT_CMP=True) == ("tolerance", None, "author_float_cmp_spacing")
    assert v(want, got) == ("differs", "cosmetic", "whitespace_only")          # no mark, no allowance
    assert v("( 229.3, -1.1)>", got, FLOAT_CMP=True)[0:2] != ("exact", None)


def _page(*code_want):
    return [{"source": "p", "origin": "t", "examples": [
        {"i": i, "code": cw[0], "want": cw[1], "style": "doctest", "line": i, "options": {}} for i, cw in enumerate(code_want)]}]


def _ne(name):
    return {"type": "NameError", "msg": f"name '{name}' is not defined", "name": name}


def test_names_lost_with_a_failed_star_import_take_its_reason():
    # naima docs/sherpa.rst#4: show_model comes from 'from sherpa.astro.ui import *', and sherpa has no wheel
    src = _page(("from sherpa.astro.ui import *", ""), ("show_model()", "Model: 1"))
    no_mod = {"type": "ModuleNotFoundError", "msg": "No module named 'sherpa'", "name": "sherpa"}
    recs = [{"event": "start", "source": "p", "pass": 1, "prelude": []},
            {"source": "p", "pass": 1, "i": 0, "out": "", "exc": no_mod},
            {"source": "p", "pass": 1, "i": 1, "out": "", "exc": _ne("show_model"), "missing_name": "show_model"}]
    (row,), _ = rig.grade({"name": "naima", "version": "1"}, src, recs, {}, {"own_modules": {"naima"}})
    assert (row["status"], row["rule"], row["root"]) == ("not_run", "needs_module_not_installed_with_package:sherpa", 0)
    recs[1] = {"source": "p", "pass": 1, "i": 0, "out": ""}      # the import worked: the page really omits the name
    (row,), _ = rig.grade({"name": "naima", "version": "1"}, src, recs, {}, {"own_modules": {"naima"}})
    assert (row["status"], row["kind"], row["rule"]) == ("errors", "incomplete", "name_not_defined_in_transcript")


def test_a_class_the_package_defines_in_a_submodule_is_found(tmp_path, monkeypatch):
    # maggma README#3 (MongoStore), traits internals.rst#12 (TraitList)
    pkg = tmp_path / "pk" / "stores"
    pkg.mkdir(parents=True)
    (tmp_path / "pk" / "__init__.py").write_text("")
    (pkg / "__init__.py").write_text("from pk.stores.mongo import MongoStore\n")
    (pkg / "mongo.py").write_text("class MongoStore:\n    pass\n")
    (tmp_path / "pk" / "tests").mkdir()
    (tmp_path / "pk" / "tests" / "other.py").write_text("class OnlyInTests:\n    pass\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    assert runner.where_defined("MongoStore", ["pk"]) == ["from pk.stores import MongoStore", "from pk.stores.mongo import MongoStore"]
    assert runner.where_defined("OnlyInTests", ["pk"]) == [] and runner.where_defined("nope", ["pk"]) == []


def test_a_guessed_import_that_leads_to_the_network_is_not_an_error_of_the_page():
    # maggma README#3: with MongoStore imported, the example goes on to look for the author's database server
    src = _page(("store = MongoStore(host='my_hostname')", ""), ("store.count()", "4"))
    recs = [{"event": "start", "source": "p", "pass": 1, "prelude": []},
            {"source": "p", "pass": 1, "i": 0, "out": "", "exc": _ne("MongoStore"), "missing_name": "MongoStore"},
            {"source": "p", "pass": 1, "i": 1, "out": "", "exc": _ne("store"), "cascade_of": 0},
            {"event": "start", "source": "p", "pass": 2, "prelude": [{"name": "MongoStore", "stmt": "from maggma.stores import MongoStore", "how": "guessed"}]},
            {"source": "p", "pass": 2, "i": 0, "out": ""},
            {"source": "p", "pass": 2, "i": 1, "out": "", "net": True, "exc": {"type": "ServerSelectionTimeoutError", "msg": "my_hostname:27017: [Errno -3] Temporary failure in name resolution", "name": None}}]
    (row,), _ = rig.grade({"name": "maggma", "version": "1"}, src, recs, {}, {"own_modules": {"maggma"}})
    assert (row["status"], row["rule"], row["was_rule"]) == ("not_run", "needs_network", "cascade_from_earlier_failure")


def test_a_failed_with_block_leaves_its_object_unusable():
    # maggma README#3: 'with store: store.update(turtles)' never reached the server, so store.count() cannot answer
    assert runner.acted_on("with store:\n    store.update(turtles)") == {"store"}
    assert runner.acted_on("with store as s:\n    s.update(x)") == {"store", "s"}
    assert runner.acted_on("for d in docs:\n    print(d)\n    db.write(d)") == {"db"}
    assert runner.acted_on("client.connect()") == {"client"}


def test_a_placeholder_path_is_the_authors_machine():
    # maggma docs/getting_started/using_file_store.md#8: an index of '/path/to/my/data' is empty here
    assert c.file_flags([{"code": "fs = FileStore('/path/to/my/data', max_depth=0)"}, {"code": "[d for d in fs.query({})]"}]) == [True, True]
    assert c.file_flags([{"code": "p = Path('path/together')"}, {"code": "p.name"}]) == [False, False]


def test_a_class_of_the_same_name_from_another_package_is_another_class():
    # biothings-client docs/doc/quickstart.rst#5 states mygene's class and gets its own; #2 only gets a longer path
    assert v("biothings_client.MyGeneInfo", "<class 'biothings_client.client.base.MyGeneInfo'>") == ("differs", "cosmetic", "class_or_function_repr_style")
    assert v("mygene.MyGeneInfo", "<class 'biothings_client.client.base.MyGeneInfo'>")[1] != "cosmetic"
    assert v("<class 'pandas.core.frame.DataFrame'>", "<class 'pandas.DataFrame'>")[1] == "cosmetic"
    assert v("<type 'str'>", "<class 'str'>")[1] == "cosmetic"


def test_full_run_names_only_what_both_readers_agree_on():
    import full_counts
    chk = full_counts.load("checked.jsonl")
    for c in chk:
        assert bool(c["package"]) == (c["second"] == c["first"])
        assert c["package"] or not {"cause", "fix", "whose", "rows", "version"} & set(c)
    confirmed = {c["package"] for c in chk if c["package"] and c["second"] != "false_alarm"}
    fixes = {p.stem: p.read_text(encoding="utf-8") for p in (full_counts.HERE / "fixes").glob("*.md")}
    assert set(fixes) == confirmed
    assert all("Nothing has been sent" in t for t in fixes.values())


def test_results_page_check_notices_a_changed_figure():
    import full_counts
    F = full_counts.figures()
    text = (full_counts.HERE / "RESULTS.md").read_text(encoding="utf-8")
    assert full_counts.fill(text, F) == text
    F["match"] = (F["match"][0], F["match"][1] + 1)
    assert full_counts.fill(text, F) != text


def test_unflagged_draw_keeps_the_limit_and_the_plan():
    import collections
    import random
    import unflagged as u
    groups = [(g, [(f"{g}{i}", f"p{i % 100}") for i in range(200)]) for g in sorted(u.DRAW)]
    d = u.one_draw(groups, random.Random(1))
    assert max(collections.Counter(p for _, p, _ in d).values()) <= u.CAP
    assert collections.Counter(g for _, _, g in d)["exact"] == u.DRAW["exact"]
    s = u.lines(u.OUT / "sample.jsonl")
    assert collections.Counter(r["group"] for r in s) == u.DRAW
    assert max(collections.Counter(r["package"] for r in s).values()) <= u.CAP


def test_unflagged_outcomes():
    import unflagged as u
    assert u.outcome("changed", "exact") == u.outcome("changed", "errors/incomplete") == "miss"
    assert u.outcome("cosmetic", "differs/unclassified") == "no_label_given"
    assert u.outcome("same", "exact") == u.outcome("omitted_import", "errors/cosmetic") == "label_fits"
    assert u.outcome("rig", "errors/incomplete") == "wrong_label_no_harm"
    judged = {j["n"]: j["label"] for j in u.lines(u.OUT / "judgements.jsonl")}
    assert all(r["label"] == judged[r["n"]] and r["outcome"] == u.outcome(r["label"], r["group"]) for r in u.lines(u.OUT / "joined.jsonl"))


def test_unflagged_interval_and_the_rows_for_a_person():
    import unflagged as u
    lo, hi = u.interval([(1.0, 0.1, 100.0)], 20_000)
    assert 4 < lo < 6 and 16 < hi < 18
    d = u.OUT / "for_a_person"
    rows = (d / "rows.md").read_text(encoding="utf-8")
    assert rows.count("\n## ") + 1 == 60 == len((d / "labels.csv").read_text(encoding="utf-8").split()) - 1
    rules = {r["rule"] for r in u.lines(u.OUT / "joined.jsonl")}
    assert not [x for x in rules | {"unclassified", "small_drift", "nondeterministic"} if x in rows]
