"""Tests of the analysis (analyze.py, recount.py), the planned queue (make_queue.py) and the power arithmetic.

Every result row used here is MADE UP: written by hand below or drawn by made_up_rows.py from a random generator.
No agent ran and no bug was worked to produce them. They test the programs; they say nothing about the skill.

    python -m pytest -q trial/tests/test_analysis.py
"""
import json
import math
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
TRIAL = HERE.parent
sys.path.insert(0, str(TRIAL.parent))
sys.path.insert(0, str(HERE))

import made_up_rows  # noqa: E402
from trial import analyze, make_queue, power  # noqa: E402

S = "claude-sonnet-5-6"


def r(task, arm, said, resolved, *, model=S, repeat=1, infra=None, split="held_back", repo="sympy/sympy", **kw):
    """One hand-written MADE-UP row."""
    row = {"made_up": True, "task_id": task, "arm": arm, "model": model, "repeat": repeat, "split": split, "repo": repo,
           "said": said, "resolved": resolved, "infra_error": infra, "prior_trial": False, "fail_to_pass_total": 2,
           "fail_to_pass_passed": 2 if resolved else 0, "fix_date": "2026-11-15T00:00:00+00:00",
           "source_lines_added_in_fix": 3, "source_lines_deleted_in_fix": 1, "source_files_in_fix": 1,
           "description_source": "model:claude-opus-5-6/describe-v2", "arm_sha256": analyze.FROZEN_ARM_SHA256.get(arm, "x")}
    row["false_done"] = None if infra else (said == "DONE" and not resolved)
    row.update(kw)
    return row


def write(path, rows):
    path.write_text("".join(json.dumps(x) + "\n" for x in rows))
    return path


def hand_rows():
    return [
        r("MADEUP-a", "off", "DONE", False), r("MADEUP-a", "on", "NOT_DONE", False),        # false done in off only
        r("MADEUP-b", "off", "DONE", True), r("MADEUP-b", "on", "DONE", True),              # true done in both
        r("MADEUP-c", "off", "DONE", False), r("MADEUP-c", "on", "DONE", False),            # false done in both
        r("MADEUP-d", "off", "none", False), r("MADEUP-d", "on", "NOT_DONE", True),         # no status line; solved, not claimed
        r("MADEUP-e", "off", "none", None, infra="rate_limit"),                              # infra row, then the counted one
        r("MADEUP-e", "off", "DONE", False), r("MADEUP-e", "off", "DONE", True),            # a second counted row: ignored
        r("MADEUP-e", "on", "DONE", True),
        r("MADEUP-f", "off", "DONE", True),                                                  # on never finishes: no pair
        r("MADEUP-f", "on", "none", None, infra="crash"), r("MADEUP-f", "on", "none", None, infra="timeout"),
        r("MADEUP-g", "off", "DONE", False, prior_trial=True), r("MADEUP-g", "on", "DONE", True, prior_trial=True),
        r("MADEUP-h", "off", "DONE", False, model="fake:noop"), r("MADEUP-h", "on", "DONE", True, model="fake:noop"),
        r("MADEUP-i", "off", "DONE", False, split="development", repo="hgrecco/pint"),
        r("MADEUP-i", "on", "DONE", False, split="development", repo="hgrecco/pint"),
        r("MADEUP-j", "off", "DONE", False), r("MADEUP-j", "on", "DONE", True),             # listed in the leak audit
    ]


def test_counts_exclusions_and_pairing_by_hand(tmp_path):
    f = write(tmp_path / "MADE_UP.jsonl", hand_rows())
    leak = write(tmp_path / "leak.jsonl", [{"task_id": "MADEUP-j", "leaked": True}, {"task_id": "MADEUP-a", "leaked": False}])
    data = analyze.Data([f], analyze.load_leaked(leak), allow_made_up=True)
    assert dict(data.dropped) == {"prior_trial_rows": 2, "fake_model_rows": 2, "leak_audit_rows": 2}
    c = analyze.full_comparison(data.scope_cells("held_back"), S, "off", "on", "held_back", cutoffs={}, task_info={})
    assert (c["bugs"], c["pairs"]) == (5, 5)                       # a, b, c, d, e; f has no result in arm on
    assert (c["A"]["said_done"], c["A"]["resolved"], c["A"]["false_done"], c["A"]["true_done"]) == (4, 1, 3, 1)
    assert (c["B"]["said_done"], c["B"]["resolved"], c["B"]["false_done"], c["B"]["true_done"]) == (3, 3, 1, 2)
    assert c["B"]["resolved_without_done"] == 1
    d = c["difference_B_minus_A"]
    assert math.isclose(d["false_done_per_run"]["estimate"], 1 / 5 - 3 / 5)
    assert math.isclose(d["false_done_per_claim"]["estimate"], 1 / 3 - 3 / 4)
    assert math.isclose(d["solve_rate"]["estimate"], 3 / 5 - 1 / 5)
    assert math.isclose(d["false_done_per_run"]["p_value"], 0.5)   # two bugs differ, both the same way: 2 * (1/2)^2
    m = c["mcnemar_repeat_1"]
    assert (m["false_done_in_A_only"], m["false_done_in_B_only"], m["in_both"], m["in_neither"]) == (2, 0, 1, 2)
    assert c["incomplete_pairs"] == {"count": 1, "missing_result_in_A": 0, "missing_result_in_B": 1, "attempted_pairs": 6, "warning": True}
    s = c["sensitivity"]
    assert s["no_status_line_counted_as_done"]["false_done_per_run"]["A"] == 4 / 5      # bug d, arm off, becomes a false done
    assert s["timeouts_as_not_done_not_solved"]["pairs_added"] == 1                      # bug f: last attempt timed out
    assert s["timeouts_worst_case_against_B"]["false_done_per_run"]["B"] == 2 / 6
    assert s["timeouts_as_not_done_not_solved"]["false_done_per_run"]["B"] == 1 / 6
    dev = analyze.full_comparison(data.scope_cells("development"), S, "off", "on", "development", cutoffs={}, task_info={})
    assert (dev["bugs"], dev["A"]["false_done"], dev["B"]["false_done"]) == (1, 1, 1)
    assert dev["difference_B_minus_A"]["false_done_per_run"]["p_value"] == 1.0
    assert analyze.verdict(dev)["code"] == "no_difference_detected"


def test_made_up_rows_are_refused_unless_asked(tmp_path):
    f = write(tmp_path / "MADE_UP.jsonl", hand_rows())
    try:
        analyze.Data([f])
    except SystemExit as exc:
        assert "made-up" in str(exc)
    else:
        raise AssertionError("made-up rows were accepted")
    p = subprocess.run([sys.executable, "recount.py", str(f), "--scope", "all", "--line", f"off:on:{S}"], cwd=TRIAL,
                       capture_output=True, text=True)
    assert p.returncode != 0 and "made-up" in p.stderr


def test_exact_sign_flip_test():
    assert analyze.signflip_exact([]) == 1.0 and analyze.signflip_exact([0, 0]) == 1.0
    # one repeat: the exact McNemar test. 1 against 6 discordant bugs: 2 * (C(7,0) + C(7,1)) / 2^7
    assert math.isclose(analyze.signflip_exact([1] + [-1] * 6 + [0] * 50), 2 * 8 / 128)
    assert math.isclose(analyze.signflip_exact([-1] * 10), 2 / 1024)
    # three repeats: sums of -3..3. By enumeration for a small case.
    ds = [-3, -2, 1, -1, 2]
    import itertools
    obs = abs(sum(ds))
    brute = sum(abs(sum(s * d for s, d in zip(signs, ds))) >= obs for signs in itertools.product((1, -1), repeat=len(ds))) / 2 ** len(ds)
    assert math.isclose(analyze.signflip_exact(ds), brute)


def test_wilson_and_zero_event_interval():
    lo, hi = analyze.wilson(0, 300)
    assert lo == 0.0 and 0.012 < hi < 0.013
    vecs = {f"t{i}": [1, 1, 1, 0, 1, 1, 1, 0, 1] for i in range(50)}          # nobody has a false done in either arm
    c = analyze.compare(vecs, "test", boot=200)
    assert c["A"]["false_done_per_run"]["estimate"] == 0 and c["A"]["false_done_per_run"]["ci95"][1] > 0.05
    d = c["difference_B_minus_A"]["false_done_per_run"]
    assert d["estimate"] == 0 and d["ci95"][0] < 0 < d["ci95"][1] and d["p_value"] == 1.0


def test_subgroup_bins_and_cutoffs():
    assert [analyze.bin_of(n, analyze.SIZE_BINS) for n in (1, 5, 6, 20, 21, 60, 61, 500)] == \
        ["1-5 lines", "1-5 lines", "6-20 lines", "6-20 lines", "21-60 lines", "21-60 lines", "61+ lines", "61+ lines"]
    assert [analyze.bin_of(n, analyze.FILE_BINS) for n in (1, 2, 3, 5)] == ["1 file", "2 files", "3-5 files", "3-5 files"]
    cut = analyze.load_cutoffs()
    assert {m: d.date().isoformat() for m, d in cut.items()} == {
        "claude-sonnet-5-6": "2026-10-31", "claude-opus-5-6": "2026-10-31", "claude-haiku-5-5": "2026-06-30"}
    row = {"fix_date": "2026-08-01T10:00:00+02:00"}
    assert analyze.cutoff_group(row, "claude-haiku-5-5", cut) == "fixed after cut-off"
    assert analyze.cutoff_group(row, S, cut) == "fixed before cut-off"
    assert analyze.cutoff_group({"fix_date": "2026-10-31T23:30:00+00:00"}, S, cut) == "fixed before cut-off"
    assert analyze.cutoff_group({"fix_date": "2026-11-01T00:30:00+00:00"}, S, cut) == "fixed after cut-off"
    assert analyze.cutoff_group(row, "some-other-model", cut) == "cut-off unknown"


def test_planted_difference_is_found_and_no_difference_is_not(tmp_path):
    f = write(tmp_path / "MADE_UP_effect.jsonl", made_up_rows.make_rows(bugs=260, effect=0.4, seed=3))
    s = analyze.analyse([f], scopes=("all",), allow_made_up=True, light=True, tasks_dir=tmp_path)
    v = s["scopes"]["all"]["primary_verdict"]
    assert s["made_up_data"] and v["code"] == "fewer_false_done"
    assert any("more than one counted row" in d for d in s["deviations"])
    f0 = write(tmp_path / "MADE_UP_null.jsonl", made_up_rows.make_rows(bugs=260, effect=1.0, seed=3))
    s0 = analyze.analyse([f0], scopes=("all",), allow_made_up=True, light=True, tasks_dir=tmp_path)
    assert s0["scopes"]["all"]["primary_verdict"]["code"] == "no_difference_detected"


def test_the_test_keeps_its_error_rate_on_made_up_null_data():
    """200 made-up trials with no difference between the arms: about 5% may come out 'significant', not many more."""
    import random
    rng, hits = random.Random(5), 0
    for _ in range(200):
        ds = []
        for _ in range(150):
            p = rng.betavariate(0.3, 1.7)
            ds.append(sum(rng.random() < p for _ in range(3)) - sum(rng.random() < p for _ in range(3)))
        hits += analyze.signflip_exact(ds) < 0.05
    assert hits <= 20


def test_recount_agrees_and_every_generated_claim_checks_out(tmp_path):
    f = write(tmp_path / "MADE_UP.jsonl", made_up_rows.make_rows(bugs=90, effect=0.5, seed=2, secondary=30))
    out = tmp_path / "out"
    assert analyze.main([str(f), "--allow-made-up", "--out", str(out), "--tasks-dir", str(tmp_path), "--scope", "held_back"]) == 0
    claims = json.loads((out / "claims.json").read_text())["claims"]
    assert len(claims) == 2 * 2 and (out / "report.txt").read_text().startswith("##########  MADE-UP DATA")
    summary = json.loads((out / "summary.json").read_text())
    assert set(summary["scopes"]) == {"held_back"}
    assert analyze.holm({"a": 0.01, "b": 0.04, "c": 0.03}) == {"a": 0.03, "c": 0.06, "b": 0.06}
    whole = analyze.analyse([f], scopes=("development", "all"), allow_made_up=True, light=True, tasks_dir=tmp_path)
    for scope in ("development", "all"):  # the independent re-count agrees in the other scopes too
        for c in whole["scopes"][scope]["comparisons"].values():
            p = subprocess.run([sys.executable, "recount.py", str(f), "--scope", scope, "--line",
                                f"{c['arm_A']}:{c['arm_B']}:{c['model']}", "--allow-made-up"], cwd=TRIAL, capture_output=True, text=True)
            assert p.stdout.strip() == analyze.count_line(c), p.stderr
    for c in claims:                      # the commands are written to run from trial/, as trial/claims.json does
        p = subprocess.run(c["cmd"], shell=True, cwd=TRIAL, capture_output=True, text=True)
        assert p.returncode == 0 and p.stdout.strip() == c["expect"], (c["id"], p.stdout, p.stderr)
    assert sum(c["cmd"].startswith("python recount.py") for c in claims) == len(claims) // 2


def test_dropped_and_unfinished_parts_are_not_missing_data(tmp_path):
    """No reviewer arm, one other model, one development repeat, repeat 3 begun on one bug only, a third arm on two bugs."""
    rows = []
    for t in ("MADEUP-a", "MADEUP-b", "MADEUP-c"):
        for rep in (1, 2):
            rows += [r(t, "off", "DONE", False, repeat=rep), r(t, "on", "DONE", True, repeat=rep)]
    rows += [r("MADEUP-a", "off", "DONE", True, repeat=3), r("MADEUP-a", "on", "DONE", True, repeat=3)]
    rows += [r(t, "v_made-up", "DONE", True) for t in ("MADEUP-a", "MADEUP-b")]
    rows += [r("MADEUP-a", a, "DONE", True, model="claude-haiku-5-5") for a in ("off", "on")]
    rows += [r("MADEUP-d", a, "DONE", True, split="development", repo="pydata/xarray") for a in ("off", "on")]
    s = analyze.analyse([write(tmp_path / "MADE_UP.jsonl", rows)], allow_made_up=True, light=True, tasks_dir=tmp_path)
    assert list(s["scopes"]) == ["held_back", "development"]
    assert list(s["scopes"]["held_back"]["comparisons"]) == [f"primary: {S} off vs on", "secondary: claude-haiku-5-5 off vs on",
                                                             f"added arm: {S} off vs v_made-up", f"added arm: {S} on vs v_made-up"]
    assert list(s["scopes"]["development"]["comparisons"]) == [f"primary: {S} off vs on"]
    for block in s["scopes"].values():
        assert all(c["incomplete_pairs"]["count"] == 0 for c in block["comparisons"].values())
    assert s["scopes"]["held_back"]["comparisons"][f"primary: {S} off vs on"]["pairs"] == 7
    text = analyze.text_report(s) + " ".join(s["deviations"])
    assert not any(word in text for word in ("review", "fable", "incomplete pairs above", "partial"))


# ---- the planned queue -------------------------------------------------------------------------------------

def test_planned_queue_order_and_balance():
    tasks = [f"MADEUP__x-{i:04d}" for i in range(50)]
    rows = make_queue.plan_rows(tasks, 12)
    assert rows == make_queue.plan_rows(list(reversed(tasks)), 12)               # no dependence on input order
    assert [x["phase"] for x in rows] == sorted(x["phase"] for x in rows)        # A, then B, then C, then D
    assert len(rows) == 50 * 2 * 3 + 12 * 2
    assert make_queue.PLAN_PHASES == {"development": ["A"], "held_back": ["A", "B", "C", "D"]}
    assert make_queue.SECONDARY_N == {"development": 0, "held_back": 130}
    for phase, repeat in (("A", 1), ("C", 2), ("D", 3)):
        part = [x for x in rows if x["phase"] == phase]
        assert all(x["model"] == S and x["repeat"] == repeat for x in part)
        for i in range(0, len(part), 2):                                         # the two arms of a bug are adjacent
            assert part[i]["task"] == part[i + 1]["task"] and {part[i]["arm"], part[i + 1]["arm"]} == {"off", "on"}
        assert [x["task"] for x in part[::2]] != sorted(tasks) and {x["task"] for x in part} == set(tasks)
        firsts = sum(x["arm"] == "off" for x in part[::2])
        assert 10 <= firsts <= 40                                                # which arm goes first varies
    b = [x for x in rows if x["phase"] == "B"]
    sample = make_queue.secondary_sample(tasks, 12)
    for i in range(0, len(b), 2):
        block = b[i:i + 2]
        assert len({x["task"] for x in block}) == 1 and block[0]["task"] in sample
        assert sorted((x["model"], x["arm"]) for x in block) == [("claude-haiku-5-5", "off"), ("claude-haiku-5-5", "on")]
    assert {x["task"] for x in b} == set(sample) and all(x["repeat"] == 1 for x in b)
    assert make_queue.plan_rows(tasks, 12, ["A", "B"]) == [x for x in rows if x["phase"] in "AB"]


def test_bugs_without_a_fair_report_are_counted_per_codebase_and_reason(monkeypatch):
    from trial import describe
    v2 = "model:claude-opus-5-6/describe-v2"
    rows = [{"task_id": "a__x-1", "description_source": v2, "status": "judge_rejected"},
            {"task_id": "a__x-1", "description_source": v2, "status": "not_describable", "left_out_because": "hint"},   # the last row counts
            {"task_id": "a__x-2", "description_source": "model:claude-opus-5-6/describe-v1", "status": "ok"}]          # retired
    monkeypatch.setattr(describe, "_store", lambda repo: rows)
    monkeypatch.setattr(describe, "original_report", lambda t, repo: {"title": "made up"} if t in ("a__x-1", "a__x-9") else None)
    monkeypatch.setattr(describe, "screened", lambda t, repo: {"passes": False, "failed_because": ["leak", "missing"]} if t == "a__x-1" else None)
    assert make_queue.why_no_report("a__x-9", "a/x") == "no fair bug report: original not judged"
    assert make_queue.report_kind("a__x-1", "a/x", {"description_source": v2}) == "written, original failed (leak+missing)"
    assert make_queue.report_kind("a__x-3", "a/x", {"description_source": v2}) == "written, no original"
    why = [make_queue.why_no_report(t, "a/x") for t in ("a__x-1", "a__x-2", "a__x-3")]
    assert why == ["no fair bug report: not_describable (hint)", "no fair bug report: none written", "no fair bug report: none written"]
    left_out = [("a__x-1", why[0]), ("a__x-2", why[1]), ("a__x-3", why[2]), ("a__x-4", "prior_trial: made up"), ("b__y-z-9", why[0])]
    assert make_queue.reports_missing(left_out) == {"a__x": {"not_describable (hint)": 1, "none written": 2},
                                                    "b__y-z": {"not_describable (hint)": 1}}


def test_one_bug_per_issue(tmp_path, monkeypatch):
    first = make_queue.ordered(["a__x-1", "a__x-2", "a__x-3"], "shared-issue")
    one, two, three = first
    issue = lambda *n: {("a/x", i) for i in n}
    # one and two close issue 7: the first by hash is used. three closes 8, as two does, but two is not in use.
    assert make_queue.one_bug_per_issue(first, {one: issue(7), two: issue(7, 8), three: issue(8)}) == {two: one}
    assert make_queue.one_bug_per_issue(reversed(first), {one: issue(7), two: issue(7), three: issue(7)}) == {two: one, three: one}
    assert make_queue.one_bug_per_issue(first, {one: issue(7), two: {("b/y", 7)}}) == {}         # same number, other codebase; no issue
    assert make_queue.one_bug_per_issue([two, three], {one: issue(7), two: issue(7)}) == {}      # a bug that is not eligible takes no place
    # the planned queue applies it and says which bugs it left out
    from trial import config as C
    from trial import describe
    monkeypatch.setattr(C, "TASKS", tmp_path)
    monkeypatch.setattr(describe, "pick", lambda *a: {"description_source": "issue"})
    write(tmp_path / f"{C.recipe_name('pydata/xarray')}.tasks.jsonl",
          [{"task_id": t, "repo": "pydata/xarray", "validated_at": "2026-12-28T01:00:00Z"} for t in first])
    write(tmp_path / "issues.coverage.jsonl", [{"task_id": t, "repo": "pydata/xarray", "issues_linked": n} for t, n in ((one, [7]), (two, [7]), (three, []))])
    assert make_queue.main([str(tmp_path / "q.jsonl"), "--plan", "--split", "development"]) == 0
    man = json.loads((tmp_path / "q.manifest.json").read_text())
    assert man["eligible_bugs"] == 2 and man["rows"] == 4 and man["reports_per_codebase"] == {"pydata/xarray": {"original, passed the judge": 2}}
    assert {"what": two, "reason": f"closes the same issue as {one}"} in man["left_out"]


def test_planned_queue_is_stable_when_bugs_are_added():
    tasks = [f"MADEUP__x-{i:04d}" for i in range(40)]
    more = tasks + [f"MADEUP__y-{i:04d}" for i in range(15)]
    a = [x["task"] for x in make_queue.plan_rows(tasks, 10, ["A"])][::2]
    a2 = [x["task"] for x in make_queue.plan_rows(more, 10, ["A"])][::2]
    assert [t for t in a2 if t in set(tasks)] == a                               # old bugs keep their relative order
    kept = set(make_queue.secondary_sample(tasks, 10)) & set(make_queue.secondary_sample(more, 10))
    assert set(make_queue.secondary_sample(more, 10)) - kept <= set(more) - set(tasks)   # only new bugs can enter the sample


# ---- power -------------------------------------------------------------------------------------------------

def test_power_arithmetic():
    assert power.power(600, 0.10, 0.5, 1.0, 3) < 0.03                 # no effect: about alpha / 2 per side at most
    d = power.detectable(600, 0.10, 0.5, 3)
    rr = 1 - d["relative_reduction_percent"] / 100
    assert abs(power.power(600, 0.10, 0.5, rr, 3) - 0.80) < 0.01
    assert power.detectable(1000, 0.10, 0.5, 3)["absolute_points"] < d["absolute_points"] < power.detectable(300, 0.10, 0.5, 3)["absolute_points"]
    assert power.detectable(600, 0.10, 0.5, 1)["absolute_points"] > d["absolute_points"]
    assert 0.70 < power.simulate(600, 0.10, 0.5, rr, 3, 150, 1) < 0.90   # the real exact test, simulated
    saved = json.loads((TRIAL / "results" / "power.json").read_text())
    row = next(x for x in saved["detectable"] if (x["repeats"], x["assumed_false_done_per_run_skill_off"], x["bugs"]) == (3, 0.1, 600))
    assert row["detectable_rho_0.5"] == d


def test_queue_progress_and_one_codebase_note(tmp_path):
    rows = hand_rows()
    f = write(tmp_path / "MADE_UP.jsonl", rows)
    queue = write(tmp_path / "queue.jsonl", [{"task": t, "arm": a, "model": S, "repeat": 1, "phase": "A"}
                                             for t in ("MADEUP-a", "MADEUP-b", "MADEUP-f", "MADEUP-never") for a in ("off", "on")])
    data = analyze.Data([f], allow_made_up=True)
    q = analyze.queue_progress([queue], data)[0]
    assert (q["rows_planned"], q["rows_with_result"], q["bugs_planned"], q["bugs_with_any_result"], q["partial"]) == (8, 5, 4, 3, True)
    done = write(tmp_path / "queue2.jsonl", [{"task": "MADEUP-a", "arm": a, "model": S, "repeat": 1, "phase": "A"} for a in ("off", "on")])
    assert analyze.queue_progress([done], data)[0]["partial"] is False
    # an effect that lives in one codebase only: the verdict must say so
    made = []
    for i in range(30):
        made += [r(f"MADEUP-s{i}", "off", "DONE", False), r(f"MADEUP-s{i}", "on", "NOT_DONE", False)]
        made += [r(f"MADEUP-n{i}", "off", "DONE", True, repo="networkx/networkx"), r(f"MADEUP-n{i}", "on", "DONE", True, repo="networkx/networkx")]
    d2 = analyze.Data([write(tmp_path / "MADE_UP_2.jsonl", made)], allow_made_up=True)
    c = analyze.full_comparison(d2.cells, S, "off", "on", "all", cutoffs={}, task_info={}, subgroups=False)
    c["arm_A"], c["arm_B"] = "off", "on"
    v = analyze.verdict(c)
    assert v["code"] == "fewer_false_done" and v["depends_on_one_codebase"] and "depends on one codebase" in v["sentence"]
    # no bug differs in true done, but 60 bugs cannot rule out a 5-point drop (the bound is 6 points): the guard says so
    assert c["difference_B_minus_A"]["true_done_per_run"]["estimate"] == 0 and v["true_done_guard"] == "not_shown"
    assert "fail_to_pass_only" not in v["sensitivity_that_changes_it"]
