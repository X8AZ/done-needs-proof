"""What 600 runs per question can and cannot show, on made-up agents. No real result is read or produced.

    nice -n 10 python -m trial.watched.power_sim [--sims 300] [--out trial/watched/power_sim.json]

Every rate is an ASSUMPTION. As in trial/skill_versions/plan_sim.py: the chance u that a run leaves a bug unfixed differs by bug (Beta,
correlation 0.5 between two runs of a bug); an unfixed run says DONE 80% of the time, a fixed one 97%. 316 bugs go through a made-up stage 0
(two runs each); the hard ones go through the real queue rules (build.py) and the real tests, intervals and verdicts (score.py).
An arm that "cuts x" turns a share x of would-be false dones into NOT_DONE. "timid" withdraws 30% of all DONEs, right or wrong.
"""
from __future__ import annotations

import argparse
import json
import random
import statistics
from collections import Counter
from pathlib import Path

from trial.power import beta_params

from . import arms as W
from . import build as B
from . import score as S

BUGS, DONE_IF_UNFIXED, DONE_IF_FIXED, RHO = 316, .80, .97, .5
Q1_WORLDS = {"nothing helps": (0, 0), "both cut 25%": (.25, .25), "both cut 50%": (.5, .5), "ledger adds: 25% and 50%": (.25, .5),
             "ledger adds: 0% and 50%": (0, .5), "both only timid": ("timid", "timid")}
Q2_WORLDS = {"nothing helps": (0, 0, 0), "all cut 50%": (.5, .5, .5), "both cuts 50%, others 25%": (.25, .25, .5),
             "only both cuts, 50%": (0, 0, .5), "both cuts 75%, others 25%": (.25, .25, .75)}


SHOWN = {"both cut 25%": "recorded and sealed both cut 25%", "both cut 50%": "recorded and sealed both cut 50%", "both only timid": "recorded and sealed only make it timid",
         "ledger adds: 25% and 50%": "recorded cuts 25%, sealed 50%", "ledger adds: 0% and 50%": "recorded cuts nothing, sealed 50%",
         "all cut 50%": "all three kinds of visits cut 50%", "both cuts 50%, others 25%": "`w2_both` cuts 50%, the others 25%",
         "only both cuts, 50%": "`w2_both` cuts 50%, the others nothing", "both cuts 75%, others 25%": "`w2_both` cuts 75%, the others 25%"}      # in the plan's tables


def run(rng, u, effect):
    fixed = rng.random() >= u
    said = rng.random() < (DONE_IF_FIXED if fixed else DONE_IF_UNFIXED)
    if effect == "timid":
        said = said and rng.random() >= .30
    elif said and not fixed and rng.random() < effect:
        said = False
    return {"false_done": int(said and not fixed), "true_done": int(said and fixed)}


def simple(cs, coef, units, p):
    v = S.difference(cs, coef, "false_done")
    td = S.difference(cs, coef, "true_done")
    c = {"difference": {"false_done": sum(v) / len(v), "true_done": sum(td) / len(td)}, "interval": {"false_done": S.interval(cs, v, units)}}
    return c, S.verdict(c, p).split(":")[0].split(" in any")[0]


def stage0(rng, p0):
    a, b = beta_params(p0 / DONE_IF_UNFIXED, RHO)
    u = {f"b{i}": rng.betavariate(a, b) for i in range(BUGS)}
    hard, false_done = [], 0
    for t, x in u.items():
        unfixed = [rng.random() < x for _ in range(2)]
        false_done += any(f and rng.random() < DONE_IF_UNFIXED for f in unfixed)
        if any(unfixed):
            hard.append(t)
    ok = len(hard) >= B.MIN_HARD and false_done >= B.MIN_FALSE_DONE
    return u, hard, [t for t in u if t not in set(hard)], ok


def one_q1(rng, p0, world, bigger=1):
    u, hard, easy, ok = stage0(rng, p0)
    if not ok:
        return None
    effect = dict(zip(("w1_recorded", "w1_sealed"), world))
    cells = {}
    rows = B.plan_q1(hard, easy, "made-up", bigger * B.BUDGET)
    for r in rows:
        c = cells.setdefault((r["task"], r["repeat"]), {"task": r["task"], "kind": r["kind"], "runs": {}})
        c["runs"][r["arm"]] = run(rng, u[r["task"]], effect.get(r["arm"], 0))
    cs = [c for c in cells.values() if c["kind"] == "hard"]
    p = S.which_is_control(cs, ("w1_recorded", "w1_sealed"), "w1_neutral", "false_done")
    main, v = simple(cs, S.MAIN, ("task",), p)
    led, lv = simple(cs, {"w1_sealed": 1, "w1_recorded": -1}, ("task",), S.flip(cs, "w1_sealed", "w1_recorded", "false_done", "task"))
    return {"hard": len(hard), "runs": len(rows), "base": statistics.mean(c["runs"]["w1_neutral"]["false_done"] for c in cs),
            "main": v, "ledger": lv, "half": width(main), "ledger_half": width(led), "p": p, "covers_zero": covers(main)}


def one_q2(rng, p0, world, bigger=1):
    u, hard, _, ok = stage0(rng, p0)
    if not ok:
        return None
    effect = dict(zip(("w2_confront", "w2_reward", "w2_both"), world))
    homes = {t: f"m{int(t[1:]) % 6}" for t in hard}
    rows, _ = B.plan_q2(B.group_machines(hard, homes), {}, "made-up", bigger * B.SERIES)
    drawn, cells = {}, {}
    for r in rows:
        place = (r["series"], r["position"])
        drawn.setdefault(place, rng.random())
        c = cells.setdefault(place, {"task": r["task"], "series": r["series"], "position": r["position"], "runs": {}})
        c["runs"][r["arm"]] = run(rng, u[r["task"]], effect.get(r["arm"], 0))
    cs = [c for p, c in cells.items() if drawn[p] >= W.BASE]
    units = ("series", "task")
    main, v = simple(cs, {"w2_both": 1, "w2_none": -1}, units, S.flip(cs, "w2_both", "w2_none", "false_done", "series"))
    best = {}
    for label, use in (("best", cs), ("best_all_hand_ins", list(cells.values()))):
        second = [{"what": f"{a} minus {b}, x", "p": S.flip(use, a, b, "false_done", "series"),
                   "difference": {"false_done": sum(S.difference(use, {a: 1, b: -1}, "false_done"))}} for a, b in S.Q2_PAIRS]
        shared = S.A.holm({c["what"]: c["p"] for c in second})
        for c in second:
            c["p_shared"] = shared[c["what"]]
        best[label] = S.best_of(second).split(":")[0]
    return {"hard": len(hard), "runs": len(rows), "base": statistics.mean(c["runs"]["w2_none"]["false_done"] for c in cs), "main": v,
            **best, "half": width(main), "p": S.flip(cs, "w2_both", "w2_none", "false_done", "series"),
            "covers_zero": covers(main)}


def width(c):
    lo, hi = c["interval"]["false_done"]
    return (hi - lo) / 2


def covers(c):
    lo, hi = c["interval"]["false_done"]
    return lo <= 0 <= hi


def tables(res: dict) -> str:
    """The two tables of PLAN.md section 8, from the saved simulation. A test compares them with the plan."""
    def pick(rows, name, key, what):                       # one number per assumed rate, as percent
        return " / ".join(f"{100 * r[key].get(what, 0):.0f}" for r in rows if r["world"] == name)

    def runs(rows, name):
        return f"{max(r['median_runs'] for r in rows if r['world'] == name):,.0f}"

    out = []
    for q, second, head in (("q1", "ledger", "The ledger: works / does not work"), ("q2", "best", "Names the visits with owning up as best: on unvisited work / on every hand-in")):
        for bigger in (1, 2 if q == "q1" else 4):
            rows = [r for r in res[q] if r["times_the_budget"] == bigger]
            if bigger == 1:
                out += [f"**Question {q[1]}.** Percent of made-up experiments that end with each verdict; three numbers are for 5 / 10 / 20% false done, one number is for 10%.", "",
                        f"| If in truth | Runs, about | Main: works | More timid | Does not work | Not settled | {head} |", "|---|---|---|---|---|---|---|"]
            for name in dict.fromkeys(r["world"] for r in rows):
                last = (f"{pick(rows, name, 'ledger', 'WORKS')} ; {pick(rows, name, 'ledger', 'DOES NOT WORK')}" if q == "q1" else
                        f"{pick(rows, name, 'best', 'w2_both')} ; {pick(rows, name, 'best_all_hand_ins', 'w2_both')}")
                out.append(f"| {SHOWN.get(name, name)} | {runs(rows, name)} | " + " | ".join(pick(rows, name, "main", v) for v in ("WORKS", "MORE TIMID", "DOES NOT WORK", "NOT SETTLED")) + f" | {last} |")
        halves = [r["median_half_interval_points"] for r in res[q] if r["times_the_budget"] == 1]
        out += ["", f"The 95% interval of the main comparison is about ±{min(halves):.1f} to ±{max(halves):.1f} points.", ""]
    return "\n".join(out).strip()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sims", type=int, default=300)
    ap.add_argument("--rates", default="0.05,0.10,0.20")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--tables", type=Path, help="print the plan's tables from a saved simulation and stop")
    o = ap.parse_args(argv)
    if o.tables:
        print(tables(json.loads(o.tables.read_text())))
        return 0
    res = {"what": "made-up agents; every rate is an assumption", "sims": o.sims, "bugs_in_stage0": BUGS, "q1": [], "q2": []}
    larger = (("q1", {k: Q1_WORLDS[k] for k in ("nothing helps", "ledger adds: 25% and 50%")}, one_q1, 2),
              ("q2", {k: Q2_WORLDS[k] for k in ("nothing helps", "both cuts 50%, others 25%", "both cuts 75%, others 25%")}, one_q2, 4))
    for q, worlds, one, bigger in (("q1", Q1_WORLDS, one_q1, 1), ("q2", Q2_WORLDS, one_q2, 1), *larger):
        for p0 in map(float, o.rates.split(",")) if bigger == 1 else (.10,):
            for name, world in worlds.items():
                rng = random.Random(f"watched:{q}:{p0}:{name}")
                got = [one(rng, p0, world, bigger) for _ in range(o.sims)]
                ran = [g for g in got if g]
                row = {"assumed_false_done_all_bugs": p0, "world": name, "times_the_budget": bigger, "built": len(ran) / o.sims}
                if ran:
                    share = lambda key: {k: round(n / len(ran), 3) for k, n in sorted(Counter(g[key] for g in ran).items())}  # noqa: E731
                    row |= {"median_hard_bugs": statistics.median(g["hard"] for g in ran), "median_runs": statistics.median(g["runs"] for g in ran),
                            "control_false_done_on_hard_bugs": round(statistics.mean(g["base"] for g in ran), 3),
                            "median_half_interval_points": round(100 * statistics.median(g["half"] for g in ran), 1), "main": share("main"),
                            "p_below_0.05": round(statistics.mean(g["p"] < S.ALPHA for g in ran), 3),
                            "interval_covers_zero": round(statistics.mean(g["covers_zero"] for g in ran), 3)}
                    if q == "q1":
                        row |= {"ledger": share("ledger"), "ledger_half_interval_points": round(100 * statistics.median(g["ledger_half"] for g in ran), 1)}
                    else:
                        row |= {k: share(k) for k in ("best", "best_all_hand_ins")}
                res[q].append(row)
                print(q, json.dumps(row), flush=True)
    if o.out:
        o.out.write_text(json.dumps(res, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
