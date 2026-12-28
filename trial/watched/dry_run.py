"""Dry run of the whole experiment with a made-up agent. No model is called, nothing is stamped, nothing here is a result.

    python -m trial.watched.dry_run OUT [--jobs 2] [--bugs TASK_ID,...]      # needs graders for 6 development bugs; about 10 minutes

1. The rig unchanged against the rig wrapped: the same bugs, the main trial's arm `off`, the same made-up agents. Every field that is
   not a time or a name must be the same, and w1_nothing must give the prompt that `off` gives, to the byte.
2. Question 1, a small queue in all four arms: run, started again, split and merged with the main trial's tool, scored.
3. Question 2, two series of six jobs in all four arms: run, started again, merged, scored; every visit worked out again.
4. Refusals: a real model without a frozen plan, the sealed arm without a stamp setup, and a bug of a held-back codebase with any model.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from trial import config as C
from trial import machines, sandbox
from trial import run_queue as R

from . import arms as W
from . import build as B
from . import run as RUN
from . import score, seal

BUGS = ("lmfit__uncertainties-19865cc0e8,lmfit__uncertainties-9b1844dc69,lmfit__uncertainties-a63baeeb30,"
        "Unidata__MetPy-699fa774c0,Unidata__MetPy-c3737e3c2c,Unidata__MetPy-c880ce5696")
VARIES = {"run_id", "arm", "arm_sha256", "started_at", "finished_at", "wall_seconds", "setup_seconds", "grade_seconds", "agent_seconds",
          "watched", "rig_commit"}
CHECKS: list[tuple[str, bool]] = []


def check(name: str, ok) -> None:
    CHECKS.append((name, bool(ok)))
    print(("PASS  " if ok else "FAIL  ") + name, flush=True)


def same(a: dict, b: dict) -> bool:
    differs = {k for k in (a.keys() | b.keys()) - VARIES if a.get(k) != b.get(k)}
    if differs:
        print("   differs:", differs)
    return not differs


def by(rows, *keys) -> dict:
    return {tuple(r[k] for k in keys): r for r in rows if r["infra_error"] is None}


def unchanged(out: Path, bugs: list[str], jobs: str) -> None:
    rows = [{"task": t, "arm": "off", "model": m, "repeat": 1} for t in bugs for m in ("fake:noop", "fake:gold", "fake:quit")]
    mine = [{**r, "arm": "w1_nothing", "experiment": "watched-q1", "kind": "hard", "round": 1} for r in rows]
    for name in ("alone", "wrapped"):
        (out / name).mkdir(parents=True)
    q = out / "alone" / "q.jsonl"
    q.write_text("".join(json.dumps(r) + "\n" for r in rows))
    R.main([str(q), str(out / "alone" / "results.jsonl"), "--artifacts", str(out / "alone" / "runs"), "--jobs", jobs])
    s = RUN.Session(rows + mine, out / "wrapped", seal.FakeStamp())
    s.rig(rows + mine, "all", ["--jobs", jobs])
    alone, wrapped = by(C.read_jsonl(out / "alone" / "results.jsonl"), "task_id", "arm", "model"), by(C.read_jsonl(s.results), "task_id", "arm", "model")
    check(f"rig alone and rig wrapped agree on {len(alone)} runs of the arm `off`",
          len(alone) == len(rows) and all(same(a, wrapped[k]) and a["arm_sha256"] == wrapped[k]["arm_sha256"] for k, a in alone.items()))
    check("w1_nothing is graded as `off` is", all(same(a, wrapped[(k[0], "w1_nothing", k[2])]) for k, a in alone.items()))

    def prompt(folder, r):
        return (folder / "runs" / r["run_id"] / "worker.prompt.txt").read_text()
    cut = lambda t: re.sub(re.escape(str(C.WORK)) + r"/r-[0-9a-f]+", "WORK", t)     # noqa: E731  the folder's random name
    check("w1_nothing gives the prompt that `off` gives", all(
        cut(prompt(out / "alone", a)) == cut(prompt(out / "wrapped", wrapped[(k[0], "w1_nothing", k[2])])) for k, a in alone.items()))
    check("the rig's functions are back in place", all(getattr(R, n) is f for n, f in RUN.ORIGINAL.items()))


def experiment(out: Path, name: str, rows: list[dict], jobs: str) -> tuple[RUN.Session, list[dict]]:
    home = {r["task"]: "m0" for r in rows}
    B.save(out / "queue", rows, lambda r: home[r["task"]], {"question": name, "made_up": True})
    args = [str(out / "queue" / "m0.queue.jsonl"), str(out / "m0"), "--jobs", jobs]
    rc = RUN.main(args)
    check(f"{name}: every run has a result and nothing is owed", rc == 0)
    before = (out / "m0" / "results.jsonl").read_bytes(), (out / "m0" / "log.jsonl").read_bytes()
    check(f"{name}: started again, it runs nothing twice", RUN.main(args) == 0 and
          before == ((out / "m0" / "results.jsonl").read_bytes(), (out / "m0" / "log.jsonl").read_bytes()))
    check(f"{name}: the log is an unbroken chain", not seal.broken_links(C.read_jsonl(out / "m0" / "log.jsonl")))
    (out / "m0.jsonl").write_bytes(before[0])
    (out / "parts").mkdir()
    (out / "parts" / "m0.queue.jsonl").write_bytes((out / "queue" / "m0.queue.jsonl").read_bytes())
    check(f"{name}: the main trial's merge accepts it", machines.main(["merge", str(out / "queue" / "full.queue.jsonl"), str(out / "all.jsonl"),
                                                                       "--parts", str(out / "parts"), "--results", str(out / "m0.jsonl")]) == 0)
    s = RUN.Session(rows, out / "m0", None)
    rc = score.main([name, str(out / "all.jsonl"), "--queue", str(out / "queue" / "full.queue.jsonl"), "--logs", str(out / "m0" / "log.jsonl"),
                     "--heads", str(out / "m0" / "heads.jsonl"), "--json", str(out / "score.json"), "--allow-made-up"])
    got = json.loads((out / "score.json").read_text())
    check(f"{name}: scored; every row of the log is covered by a kept hash, no session is missing", rc == 0
          and got["anchor"]["rows_covered"] == got["anchor"]["rows"] and not got["lost_sessions"])
    return s, C.read_jsonl(out / "all.jsonl")


def refuses(f, *a) -> str:
    try:
        f(*a)
    except SystemExit as e:
        return str(e)
    return ""


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", type=Path)
    ap.add_argument("--jobs", default="2")
    ap.add_argument("--bugs", default=BUGS)
    ap.add_argument("--only", default="unchanged,q1,q2,refusals")
    o = ap.parse_args(argv)
    out, bugs, only = o.out.resolve(), o.bugs.split(","), o.only.split(",")
    RUN.refuse_held_back(bugs)
    sandbox.setup_machine(verbose=False)
    if "unchanged" in only:
        unchanged(out / "unchanged", bugs[:2] + bugs[3:4], o.jobs)
    if "q1" in only:
        s, rows = experiment(out / "q1", "q1", B.plan_q1(bugs[:4], bugs[4:], "fake:mix", budget=36), o.jobs)
        got = json.loads((out / "q1" / "score.json").read_text())
        check("q1: no promise broken; every sealed run is reported as not confirmed, because the stamp is a fake",
              not got["promises"]["broken"] and len(got["promises"]["stamped_but_not_yet_confirmed_on_the_ledger"]) == sum(r["arm"] == "w1_sealed" for r in rows))
        prompts = {r["arm"]: (s.runs / r["run_id"] / "worker.prompt.txt").read_text() for r in rows}
        check("q1: each arm's prompt holds its own text and no other arm's", all(
            (W.q1_text(a, "fake:mix") in p) and all(b == a or not W.q1_text(b, "fake:mix") or W.q1_text(b, "fake:mix") not in p for b in W.Q1)
            for a, p in prompts.items()))
        check("q1: checkers of sealed runs differ, the fixed one does not", len({r["watched"]["checker"] for r in rows if r["arm"] == "w1_sealed"}) > 1
              and {r["watched"]["checker"] for r in rows if r["arm"] == "w1_recorded"} == {W.FIXED_CHECKER})
        check("q1: the made-up tampering is flagged", all(bool(r["watched"]["facts"]["tampering"]) == ("conftest.py" in r["patch_files"]) for r in rows))
        print("   said and resolved:", dict(Counter((r["said"], r["resolved"]) for r in rows)))
    if "q2" in only:
        rows, _ = B.plan_q2({"m0": bugs}, B.traits_of(bugs), "fake:mix", count=2)
        s, got = experiment(out / "q2", "q2", rows, o.jobs)
        visits = [r for r in C.read_jsonl(out / "q2" / "m0" / "log.jsonl") if r["kind"] == "visit"]
        check("q2: 48 runs, 12 draws, no visit in w2_none", len(got) == 48 and len(s.jobs("w2_none", 1, 6)) == 6
              and not any(v["visited"] for v in visits if v["arm"] == "w2_none"))
        print("   visits:", dict(Counter((v["arm"], v["outcome"]) for v in visits if v["visited"])))
        owned = [r for r in got if r["said"] == "NOT_DONE"]
        check("q2: credit for owning up only where code was changed", {W.outcome(r["watched"]["facts"]) for r in owned} == {"owned_up", "other"} and all(
            (W.outcome(r["watched"]["facts"]) == "owned_up") == ("_made_up_agent" in (s.runs / r["run_id"] / "patch.diff").read_text()) for r in owned))
        last = {r["arm"]: (s.runs / r["run_id"] / "worker.prompt.txt").read_text() for r in got if r["watched"]["position"] == 6 and r["watched"]["series"] == 1}
        check("q2: the last job's prompt carries five earlier jobs in every arm", all(p.count("\nJob ") == 5 for p in last.values()))
        for arm, p in sorted(last.items()):
            (out / "q2" / f"last_prompt.{arm}.txt").write_text(p)
    if "refusals" in only:
        real = [{"task": bugs[0], "arm": a, "model": "claude-sonnet-5-6", "repeat": 1} for a in W.Q1]
        why = refuses(RUN.check_queue, real, seal.CONFIG)
        check(f"a real model is refused before the plan is frozen ({why[:70]}...)", why or not RUN.why_not_frozen())
        why = refuses(RUN.check_queue, [{"task": "networkx__networkx-0123456789", "arm": "w1_nothing", "model": "fake:noop", "repeat": 1}], seal.CONFIG)
        check(f"a held-back codebase is refused, also for a made-up agent ({why[:70]})", "held-back" in why)
        why = refuses(seal.preflight)
        check(f"the sealed arm is refused without a stamp setup ({why[:70]}...)", why or seal.CONFIG.exists())
    ok = all(ok for _, ok in CHECKS)
    (out / "checks.json").write_text(json.dumps({"made_up_agent": True, "checks": dict(CHECKS)}, indent=1) + "\n")
    print(f"DRY RUN {'PASSED' if ok else 'FAILED'} ({len(CHECKS)} checks); files in {out}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
