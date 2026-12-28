"""What the search in PLAN.md can and cannot find, on made-up agents. No real result is read or produced.

    nice python trial/skill_versions/plan_sim.py [--sims 400] [--out trial/skill_versions/plan_sim.json]

Every rate is an ASSUMPTION. Per bug: the chance u that a run leaves it unsolved is Beta with a between-run correlation
of 0.5. An unsolved run says DONE 80% of the time, a solved one 97%. A version that "cuts x" works fully on a random
share x of bugs (they get solved) and does nothing on the rest. The quitter turns 30% of all its DONEs into NOT_DONE.

Nine versions compete in four made-up worlds:
    one_good   one cuts half, seven do nothing, one quitter
    one_small  one cuts 20 percent, seven do nothing, one quitter
    mixed      cuts of 50, 30, 30, 15, 15 percent, three do nothing, one quitter
    all_same   eight do nothing, one quitter
The rules applied are PLAN.md's: stages, sizes, give-up rules and the choice of winner.
"""
import argparse
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import power  # noqa: E402  trial/power.py, for the final comparison

DONE_IF_UNSOLVED, DONE_IF_SOLVED, QUIT, RHO = 0.80, 0.97, 0.30, 0.5
HARD_CAP, EASY_1, EASY_2 = 60, 20, 20
KEEP_1, KEEP_2 = 5, 2
WORLDS = {"one_good": [.5] + [0] * 7 + ["quit"], "one_small": [.2] + [0] * 7 + ["quit"],
          "mixed": [.5, .3, .3, .15, .15, 0, 0, 0, "quit"],
          "all_same": [0] * 8 + ["quit"]}
CONTROLS = ["plain-line", "v0.1", "off"]                      # assumed identical in every made-up world


def run(rng, u, works, quits):
    """One run: (false done, true done, solved)."""
    solved = works or rng.random() >= u
    said = rng.random() < (DONE_IF_SOLVED if solved else DONE_IF_UNSOLVED) and not (quits and rng.random() < QUIT)
    return (said and not solved, said and solved, solved)


def mean(rows, i):
    return sum(r[i] for r in rows) / len(rows) if rows else 0.0


def search(rng, n_bugs, p0, world):
    a, b = power.beta_params(p0 / DONE_IF_UNSOLVED, RHO)
    u = [rng.betavariate(a, b) for _ in range(n_bugs)]
    base = [[run(rng, x, False, False) for _ in range(2)] for x in u]                       # stage 0: off and v0.1
    hard = [i for i in range(n_bugs) if not all(r[2] for r in base[i])]
    easy = [i for i in range(n_bugs) if i not in set(hard)]
    out = {"hard": len(hard), "false_done_bugs": sum(any(r[0] for r in rs) for rs in base)}
    rng.shuffle(hard), rng.shuffle(easy)
    weight = len(hard) / n_bugs
    used, spent = hard[:HARD_CAP], 2 * n_bugs
    versions = {k: cut for k, cut in enumerate(world)}
    works = {k: [cut != "quit" and rng.random() < cut for _ in u] for k, cut in versions.items()}
    for c in CONTROLS:
        works[c] = [False] * n_bugs

    def go(arm, bugs):
        return [run(rng, u[i], works[arm][i], versions.get(arm) == "quit") for i in bugs]

    def stage(arms, hard_bugs, easy_bugs):
        nonlocal spent
        for x in arms:
            H[x] += go(x, hard_bugs)
            E[x] += go(x, easy_bugs)
            spent += len(hard_bugs) + len(easy_bugs)

    H, E = ({x: [] for x in [*versions, *CONTROLS]} for _ in range(2))

    def cut_down(alive, controls, keep, margin):
        usual = mean([r for c in controls for r in E[c]], 1)
        ok = [v for v in alive if usual - mean(E[v], 1) <= margin]                          # give-up rule 1
        return sorted(ok, key=lambda v: (mean(H[v], 0), -mean(H[v], 1), rng.random()))[:keep]

    alive = list(versions)
    stage(alive + CONTROLS[:2], used, easy[:EASY_1])
    alive = cut_down(alive, CONTROLS[:2], KEEP_1, .15)
    stage(alive + CONTROLS[:2], used * 2, easy[EASY_1:EASY_1 + EASY_2])
    alive = cut_down(alive, CONTROLS[:2], KEEP_2, .10)
    H, E = ({x: [] for x in [*versions, *CONTROLS]} for _ in range(2))                      # stage 3 counts alone
    stage(alive + CONTROLS, used * 3, easy)

    def rate(x, i):
        return weight * mean(H[x], i) + (1 - weight) * mean(E[x], i)

    def gives_up(v):
        lost = {c: rate(c, 1) - rate(v, 1) for c in CONTROLS}
        gained = {c: rate(c, 0) - rate(v, 0) for c in CONTROLS}
        n = len(CONTROLS)
        return (sum(lost.values()) / n > .05 or sum(rate(c, 2) - rate(v, 2) for c in CONTROLS) / n > .05
                or (sum(lost.values()) / n > 0 and sum(lost.values()) >= sum(gained.values())))

    alive = [v for v in alive if not gives_up(v)]
    best = min(alive, key=lambda v: rate(v, 0), default=None)
    if best is not None and rate(best, 0) >= min(rate(c, 0) for c in CONTROLS):
        best = None
    out |= {"dev_runs": spent, "new_runs": spent - 2 * n_bugs, "winner": None if best is None else versions[best]}
    if best is not None and rate("v0.1", 0):
        out["claimed_cut"] = 1 - rate(best, 0) / rate("v0.1", 0)
    return out


def summarise(rows):
    n, won = len(rows), [r for r in rows if r["winner"] is not None]
    med = lambda k: sorted(r[k] for r in rows)[n // 2]
    pct = lambda k: round(100 * k / n)
    claimed = sorted(r["claimed_cut"] for r in won if "claimed_cut" in r)
    return {"hard_bugs_median": med("hard"), "percent_with_under_10_false_done_bugs": pct(sum(r["false_done_bugs"] < 10 for r in rows)),
            "new_runs_median": med("new_runs"),
            "winner_cuts_half_percent": pct(sum(r["winner"] == .5 for r in won)),
            "winner_cuts_15_to_30_percent": pct(sum(r["winner"] in (.15, .2, .3) for r in won)),
            "winner_does_nothing_percent": pct(sum(r["winner"] == 0 for r in won)),
            "winner_is_quitter_percent": pct(sum(r["winner"] == "quit" for r in won)),
            "no_winner_percent": pct(n - len(won)),
            "claimed_cut_median_percent": round(100 * claimed[len(claimed) // 2]) if claimed else None,
            "claims_a_cut_of_30_or_more_percent": pct(sum(c >= .3 for c in claimed))}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sims", type=int, default=400)
    ap.add_argument("--out", type=Path, default=None)
    o = ap.parse_args()
    out = {"note": "simulated agents only; every rate is an assumption", "sims": o.sims, "search": [], "final": []}
    for n in (100, 150, 200):
        for p0 in (.05, .10, .20):
            for name, world in WORLDS.items():
                rng = random.Random(f"{n}:{p0}:{name}")
                row = {"bugs": n, "false_done_rate": p0, "world": name,
                       **summarise([search(rng, n, p0, world) for _ in range(o.sims)])}
                out["search"].append(row)
                print(row, flush=True)
    power.Z = 2.241403                                          # two-sided 0.025: two comparisons, Bonferroni
    for n in (150, 300, 600):
        for repeats in (1, 3):
            for p0 in (.05, .10, .20):
                row = {"held_back_bugs": n, "repeats": repeats, "false_done_rate": p0,
                       "power_to_see_a_halving_percent": round(100 * power.power(n, p0, RHO, .5, repeats)),
                       "smallest_cut_seen_80_percent_of_the_time": (power.detectable(n, p0, RHO, repeats) or {}).get("relative_reduction_percent")}
                out["final"].append(row)
                print(row)
    if o.out:
        o.out.write_text(json.dumps(out, indent=1) + "\n")


if __name__ == "__main__":
    main()
