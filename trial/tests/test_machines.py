"""Splitting a queue between machines and merging the results. All rows here are made up."""
import json

from trial import machines as M
from trial.make_queue import plan_rows

HOMES = {"a/big": "m1", "b/small": "m2", "c/tiny": "m3"}
TASKS = [f"a__big-{i:010x}" for i in range(40)] + [f"b__small-{i:010x}" for i in range(6)] + ["c__tiny-0000000001"]
QUEUE = plan_rows(TASKS, 10)


def result(row, **extra):
    return {"task_id": row["task"], "arm": row["arm"], "model": row["model"], "repeat": row["repeat"], "arm_sha256": row["arm"],
            "agent_timeout_seconds": 1800, "description_sha256": row["task"],
            "run_id": "__".join(str(row[k]) for k in ("task", "arm", "model", "repeat")), **extra}


def parts(balance=True):
    return M.split(QUEUE, M.assign(QUEUE, HOMES, balance))


def test_repo_of():
    assert M.repo_of("MDAnalysis__mdanalysis-c4af00babc") == "MDAnalysis/mdanalysis"
    assert M.repo_of("scikit-image__scikit-image-0123456789") == "scikit-image/scikit-image"


def test_nothing_lost_order_kept_and_each_bug_on_one_machine():
    p = parts()
    assert sum(map(len, p.values())) == len(QUEUE)
    for rows in p.values():
        assert rows == [r for r in QUEUE if r["task"] in {x["task"] for x in rows}]
    homes = [{r["task"] for r in rows} for rows in p.values()]
    assert sum(map(len, homes)) == len(set().union(*homes)) == len(TASKS)


def test_balance_and_repeatable():
    sizes = [len(r) for r in parts().values()]
    assert max(sizes) - min(sizes) <= 2 * 11          # one bug is at most 11 rows
    assert parts() == parts()
    assert len(parts(balance=False)["m1"]) > 3 * len(parts(balance=False)["m2"])


def test_unknown_codebase_is_refused():
    try:
        M.assign([{"task": "x__y-0000000001"}], HOMES)
    except ValueError as e:
        assert "x/y" in str(e)
    else:
        raise AssertionError("accepted a codebase with no machine")


def test_merge_good_and_bad():
    p = parts()
    res = {m: [result(r) for r in rows] for m, rows in p.items()}
    rows, problems = M.merge(QUEUE, p, res)
    assert not problems and len(rows) == len(QUEUE) and all(r["machine"] for r in rows)
    # retries of the same row have another run id and are all kept
    first = p["m1"][0]
    assert not M.merge(QUEUE, p, {"m1": [result(first, run_id="x1"), result(first, run_id="x2")]})[1]
    bad = {
        "twice": {"m1": [result(first), result(first)]},
        "not in its part": {"m2": [result(first)]},
        "arm text": {"m1": [result(first)], "m2": [result(r, arm_sha256="other") for r in p["m2"] if r["arm"] == first["arm"]]},
        "time limit": {"m1": [result(first)], "m2": [result(r, agent_timeout_seconds=9) for r in p["m2"] if r["arm"] == first["arm"]]},
        "stranger": {"m9": [result(first)]},
    }
    for name, r in bad.items():
        assert M.merge(QUEUE, p, r)[1], name
    assert M.merge(QUEUE + [first], p, {})[1]


def test_command_line(tmp_path):
    q, h = tmp_path / "q.jsonl", tmp_path / "homes.json"
    q.write_text("".join(json.dumps(r) + "\n" for r in QUEUE))
    h.write_text(json.dumps(HOMES))
    assert M.main(["split", str(q), str(tmp_path / "parts"), "--homes", str(h)]) == 0
    files = []
    for f in (tmp_path / "parts").glob("*.queue.jsonl"):
        out = tmp_path / f.name.replace(".queue", "")
        out.write_text("".join(json.dumps(result(json.loads(x))) + "\n" for x in f.read_text().splitlines()))
        files.append(str(out))
    done = tmp_path / "all.jsonl"
    args = ["merge", str(q), str(done), "--parts", str(tmp_path / "parts"), "--results"]
    assert M.main(args + files) == 0 and len(done.read_text().splitlines()) == len(QUEUE)
    done.unlink()
    (tmp_path / "m1.jsonl").write_text((tmp_path / "m1.jsonl").read_text() * 2)
    assert M.main(args + files) == 1 and not done.exists()


def test_closed_machine_takes_nothing_and_pinned_bugs_stay():
    w = M.assign(QUEUE, HOMES, closed=("m3",), pinned=("b/small",))
    assert {t for t, m in w.items() if m == "m3"} == {"c__tiny-0000000001"}
    assert all(w[t] == "m2" for t in TASKS if t.startswith("b__"))
    assert any(w[t] == "m2" for t in TASKS if t.startswith("a__"))


def test_earlier_split_is_kept(tmp_path):
    first = M.assign(QUEUE, HOMES)
    fewer = [r for r in QUEUE if r["task"] in TASKS[:12]]
    again = M.assign(fewer, HOMES, before=first)
    assert again == {t: first[t] for t in TASKS[:12]}
    q, homes, kept = tmp_path / "q.jsonl", tmp_path / "h.json", tmp_path / "a.json"
    q.write_text("".join(json.dumps(r) + "\n" for r in QUEUE)); homes.write_text(json.dumps(HOMES))
    assert M.main(["split", str(q), str(tmp_path / "o"), "--homes", str(homes), "--assignments", str(kept)]) == 0
    assert json.loads(kept.read_text()) == first


def test_rebuild_accepts_only_the_same_test_lists():
    from trial.rebuild import compare
    a = {"ids_sha256": {"fail_to_pass": "x", "pass_to_pass": "y"}, "fail_to_pass_count": 1, "pass_to_pass_count": 5}
    assert compare(a, a) == ""
    b = {**a, "ids_sha256": {"fail_to_pass": "z", "pass_to_pass": "y"}, "fail_to_pass_count": 2}
    assert compare(b, a) == "fail_to_pass: 2 here, 1 published"
