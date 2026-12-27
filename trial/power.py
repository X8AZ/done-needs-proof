"""What difference in false done the trial can detect, worked out before any result (ANALYSIS_PLAN.md section 8).

    python trial/power.py [--out trial/results/power.json] [--check]

Every base rate here is an ASSUMPTION, not a measurement. The model, per bug:

    the bug's chance of a false done in one skill-off run is p, drawn from a Beta distribution with mean p0 and
    spread rho (rho is the correlation between two runs of the same bug in the same arm);
    with the skill on, the chance is p times (1 - relative reduction);
    runs are independent given p.

The test is the plan's: the exact sign-flip test on per-bug sums, two-sided, alpha 0.05. Its power is computed
with the normal approximation to that test and, with --check, compared with a simulation that runs the real test
from analyze.py. "Detectable" means found with 80% probability.

Also printed: the 95% upper bound on a rate when no event is seen in N bugs, and the half-width of the interval
for a solve-rate difference.
"""
from __future__ import annotations

import argparse
import json
import math
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import analyze  # noqa: E402

Z, POWER = 1.959964, 0.80
BUGS = [300, 600, 1000]
BASE_RATES = [0.02, 0.05, 0.10, 0.20, 0.30]
RHOS = [0.2, 0.5, 0.8]
REPEATS = [1, 3]


def phi(x: float) -> float:
    return 0.5 * (1 + math.erf(x / math.sqrt(2)))


def moments(p0: float, rho: float, rr: float, repeats: int) -> tuple[float, float]:
    """Mean and variance of one bug's D = (false dones with skill on) - (false dones with skill off)."""
    var_p = rho * p0 * (1 - p0)
    m2 = var_p + p0 * p0
    mu = -repeats * p0 * (1 - rr)
    within = repeats * (rr * p0 - rr * rr * m2 + p0 - m2)
    between = repeats * repeats * (1 - rr) ** 2 * var_p
    return mu, within + between


def power(n: int, p0: float, rho: float, rr: float, repeats: int) -> float:
    mu, var = moments(p0, rho, rr, repeats)
    if var <= 0:
        return 0.0
    return phi((math.sqrt(n) * abs(mu) - Z * math.sqrt(var + mu * mu)) / math.sqrt(var))


def detectable(n: int, p0: float, rho: float, repeats: int) -> dict | None:
    """Smallest reduction (in points of false done per run) found with 80% probability; None if even removing
    every false done would be found less often than that."""
    if power(n, p0, rho, 0.0, repeats) < POWER:
        return None
    lo, hi = 0.0, 1.0                       # rr: hi = no effect, lo = every false done removed
    for _ in range(60):
        mid = (lo + hi) / 2
        if power(n, p0, rho, mid, repeats) >= POWER:
            lo = mid
        else:
            hi = mid
    return {"absolute_points": round(100 * p0 * (1 - lo), 2), "relative_reduction_percent": round(100 * (1 - lo), 1)}


def beta_params(p0: float, rho: float) -> tuple[float, float]:
    k = (1 - rho) / rho
    return p0 * k, (1 - p0) * k


def simulate(n: int, p0: float, rho: float, rr: float, repeats: int, sims: int, seed: int) -> float:
    """Share of simulated trials in which the plan's exact test gives p < 0.05."""
    rng = random.Random(seed)
    a, b = beta_params(p0, rho)
    hits = 0
    for _ in range(sims):
        ds = []
        for _ in range(n):
            p = rng.betavariate(a, b)
            off = sum(rng.random() < p for _ in range(repeats))
            on = sum(rng.random() < p * rr for _ in range(repeats))
            ds.append(on - off)
        hits += analyze.signflip_exact(ds) < 0.05
    return hits / sims


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--check", action="store_true", help="also simulate the real test at a few points (about a minute)")
    o = ap.parse_args(argv)
    table = []
    for repeats in REPEATS:
        for p0 in BASE_RATES:
            for n in BUGS:
                row = {"repeats": repeats, "assumed_false_done_per_run_skill_off": p0, "bugs": n}
                for rho in RHOS:
                    row[f"detectable_rho_{rho}"] = detectable(n, p0, rho, repeats)
                table.append(row)
    zero = {str(n): round(100 * (1 - 0.025 ** (1 / n)), 2) for n in BUGS}
    solve = []
    for repeats in REPEATS:
        for n in BUGS:
            for p in (0.5, 0.7, 0.9):
                _, var = moments(p, 0.5, 1.0, repeats)
                solve.append({"repeats": repeats, "bugs": n, "assumed_solve_rate": p, "rho": 0.5,
                              "ci_half_width_points": round(100 * Z * math.sqrt(var / n) / repeats, 2)})
    out = {"what": "detectable reduction in false done per run, 80% power, two-sided alpha 0.05, paired by bug",
           "assumptions": "base rates and rho are assumptions; effect is a proportional reduction of every bug's rate",
           "detectable": table, "upper_95_bound_percent_when_zero_events_in_n_bugs": zero,
           "solve_rate_difference_ci_half_width": solve}
    if o.check:
        checks = []
        for n, p0, repeats in ((300, 0.10, 1), (600, 0.10, 3), (1000, 0.05, 3), (600, 0.20, 1)):
            d = detectable(n, p0, 0.5, repeats)
            rr = 1 - d["relative_reduction_percent"] / 100
            checks.append({"bugs": n, "p0": p0, "repeats": repeats, "rho": 0.5, "relative_reduction_percent": d["relative_reduction_percent"],
                           "power_by_formula": round(power(n, p0, 0.5, rr, repeats), 3),
                           "power_by_simulation_of_the_exact_test": simulate(n, p0, 0.5, rr, repeats, 1000, 7),
                           "false_positive_rate_by_simulation": simulate(n, p0, 0.5, 1.0, repeats, 1000, 11), "simulations": 1000})
        out["simulation_check"] = checks
    print(f"{'repeats':>7} {'off rate':>8} {'bugs':>5}   detectable reduction in points (relative %), rho = 0.2 / 0.5 / 0.8")
    for row in table:
        cells = []
        for rho in RHOS:
            d = row[f"detectable_rho_{rho}"]
            cells.append("not detectable" if d is None else f"{d['absolute_points']:.2f} ({d['relative_reduction_percent']:.0f}%)")
        print(f"{row['repeats']:>7} {100 * row['assumed_false_done_per_run_skill_off']:>7.0f}% {row['bugs']:>5}   " + " / ".join(cells))
    print("upper 95% bound on a rate when no event is seen in N bugs (percent):", zero)
    for c in out.get("simulation_check", []):
        print("check:", c)
    if o.out:
        o.out.parent.mkdir(parents=True, exist_ok=True)
        o.out.write_text(json.dumps(out, indent=1) + "\n")
        print(f"wrote {o.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
