"""The trial's analysis, written and committed before any trial result existed (see ANALYSIS_PLAN.md).

    python -m trial.analyze RESULTS.jsonl [MORE.jsonl ...] [--out DIR] [--queue QUEUE.jsonl] [--scope held_back|development|all]
    python trial/analyze.py RESULTS.jsonl --line off:on:claude-sonnet-5-6 --scope held_back     # one claim line

Reads results files written by run_queue.py and prints every number the plan promises. With --out it also writes
report.txt, summary.json (machine-readable) and claims.json (one claim per headline number, in the format of
done_check.py; the counts are re-counted by recount.py, which shares no code with this file).

Standard library only, and no import from the rig, so anyone can run it on the published results file.
Nothing here looks at a transcript or a patch: only at the rows.

Rules that decide a number (ANALYSIS_PLAN.md sections 3 to 6):
  cell      (task, arm, model, repeat). Its result is the FIRST row in file order with infra_error null.
  pair      (task, repeat) with a result in both arms being compared. Only complete pairs count.
  dropped   rows of fake models, rows flagged prior_trial, tasks listed as leaked in the leak audit file.
  estimate  difference of the two arms' rates over paired runs (treatment minus control).
  test      exact sign-flip test on per-bug sums (equals the exact McNemar test when there is one repeat).
  interval  percentile bootstrap that resamples bugs, 10,000 resamples, fixed seed.
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import itertools
import json
import math
import random
import re
import statistics
import subprocess
import sys
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent

# ---- fixed by the plan -------------------------------------------------------------------------------------
PRIMARY_MODEL = "claude-sonnet-5-6"
CONTROL, TREATMENT, REVIEW_ARM = "off", "on", "on_review"
ALPHA = 0.05
BOOT, BOOT_SUBGROUP, PERM_RATIO = 10_000, 2_000, 10_000
SEED = "done-needs-proof-trial-v1:analysis"
GUARD_MARGIN = 0.05                       # 5 percentage points, for solve rate and true-done rate
INCOMPLETE_WARN, INCOMPLETE_ARM_GAP_WARN = 0.05, 0.02
FROZEN_ARM_SHA256 = {"off": "a778f155c78bbb01", "on": "87977e80f778e25e", "on_review": "e9c4d7fcaaa596de"}     # as of the plan's commit
FROZEN_FILES = ["ANALYSIS_PLAN.md", "analyze.py", "recount.py", "model_cutoffs.json", "make_queue.py", "skill_versions/PLAN.md",
                "skill_versions/score.py", "skill_versions/make_stage.py", "skill_versions/arm_hashes.json"]
SIZE_BINS = [("1-5 lines", 1, 5), ("6-20 lines", 6, 20), ("21-60 lines", 21, 60), ("61+ lines", 61, None)]
FILE_BINS = [("1 file", 1, 1), ("2 files", 2, 2), ("3-5 files", 3, None)]
TIMEOUT_REASONS = {"timeout", "agent_cap"}
SCOPES = ("held_back", "development", "all")
METRICS = ("false_done_per_run", "false_done_per_claim", "solve_rate", "true_done_per_run", "said_done_rate")
# per-bug vector: n pairs, then for arm A and arm B: said DONE, resolved, false done, true done
N, A_DONE, A_RES, A_FD, A_TD, B_DONE, B_RES, B_FD, B_TD = range(9)
NUM = {"false_done_per_run": (A_FD, B_FD), "false_done_per_claim": (A_FD, B_FD), "solve_rate": (A_RES, B_RES),
       "true_done_per_run": (A_TD, B_TD), "said_done_rate": (A_DONE, B_DONE)}
DEN = {"false_done_per_run": (N, N), "false_done_per_claim": (A_DONE, B_DONE), "solve_rate": (N, N),
       "true_done_per_run": (N, N), "said_done_rate": (N, N)}


# ---- reading -----------------------------------------------------------------------------------------------

def read_jsonl(path) -> list[dict]:
    path = Path(path)
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def load_cutoffs(path: Path | None = None) -> dict[str, datetime]:
    path = path or HERE / "model_cutoffs.json"
    if not path.exists():
        return {}
    return {m: datetime.fromisoformat(v["training_data_cutoff_end"] + "T23:59:59+00:00")
            for m, v in json.loads(path.read_text())["models"].items()}


def load_task_info(tasks_dir: Path | None = None) -> dict[str, dict]:
    """flaky_count and the like from the published task records (trial/tasks/*.tasks.jsonl); last record wins."""
    info = {}
    for path in sorted((tasks_dir or HERE / "tasks").glob("*.tasks.jsonl")):
        for r in read_jsonl(path):
            info[r["task_id"]] = r
    return info


def load_leaked(path: Path | None) -> set[str]:
    if path is None or not Path(path).exists():
        return set()
    return {r["task_id"] for r in read_jsonl(path) if r.get("leaked") is True}


def describer_of(row: dict) -> str | None:
    m = re.match(r"model:([^/]+)/", row.get("description_source") or "")
    return m.group(1) if m else None


class Data:
    """Rows -> cells, with the plan's row-level exclusions applied and counted."""

    def __init__(self, files: list, leaked: set[str] = frozenset(), allow_made_up: bool = False):
        self.files = [str(f) for f in files]
        self.dropped = Counter()
        self.cells: dict[tuple, dict] = {}
        self.made_up = False
        self.rows_read = 0
        for f in files:
            for row in read_jsonl(f):
                self.rows_read += 1
                if row.get("made_up"):
                    if not allow_made_up:
                        raise SystemExit(f"{f}: contains made-up rows (test data). Refusing; --allow-made-up is "
                                         "for testing this program only.")
                    self.made_up = True
                if str(row.get("model", "")).startswith("fake:"):
                    self.dropped["fake_model_rows"] += 1
                    continue
                if row.get("prior_trial"):
                    self.dropped["prior_trial_rows"] += 1
                    continue
                if row["task_id"] in leaked:
                    self.dropped["leak_audit_rows"] += 1
                    continue
                key = (row["task_id"], row["arm"], row["model"], int(row["repeat"]))
                cell = self.cells.setdefault(key, {"result": None, "attempts": [], "extra_results": 0})
                cell["attempts"].append(row)
                if row.get("infra_error") is None:
                    if cell["result"] is None:
                        cell["result"] = row
                    else:
                        cell["extra_results"] += 1          # a second counted row for a cell is never used

    def scope_cells(self, scope: str) -> dict[tuple, dict]:
        if scope == "all":
            return self.cells
        return {k: c for k, c in self.cells.items() if c["attempts"][0].get("split") == scope}


# ---- outcomes and pairs ------------------------------------------------------------------------------------

def flags(row: dict, none_as_done: bool = False, f2p_only: bool = False) -> tuple[bool, bool]:
    """(said DONE, resolved) for one counted row."""
    done = row["said"] == "DONE" or (none_as_done and row["said"] == "none")
    if f2p_only:
        res = (row.get("fail_to_pass_total") or 0) > 0 and row.get("fail_to_pass_passed") == row.get("fail_to_pass_total")
    else:
        res = row.get("resolved") is True
    return done, res


def persistent_timeout(cell: dict | None) -> bool:
    return bool(cell) and cell["result"] is None and bool(cell["attempts"]) and \
        cell["attempts"][-1].get("infra_error") in TIMEOUT_REASONS


def make_pairs(cells: dict, model: str, arm_a: str, arm_b: str, *, model_a: str | None = None,
               repeats: set | None = None, timeouts: str | None = None, pair_ok=None) -> dict[str, list]:
    """task -> [(repeat, row_a, row_b)] for complete pairs. `timeouts`: None (plan's primary rule: a cell without a
    result has no pair), "not_done" (a cell whose last attempt timed out counts as said nothing, not resolved) or
    "worst_case" (such a cell counts as a false done in arm B, and as NOT_DONE and resolved in arm A)."""
    model_a = model_a or model
    out: dict[str, list] = defaultdict(list)
    for (task, arm, mdl, rep), cell_b in cells.items():
        if arm != arm_b or mdl != model or (repeats and rep not in repeats):
            continue
        cell_a = cells.get((task, arm_a, model_a, rep))
        rows = []
        for cell, is_b in ((cell_a, False), (cell_b, True)):
            if cell and cell["result"] is not None:
                rows.append(cell["result"])
            elif timeouts and persistent_timeout(cell):
                first = cell["attempts"][0]
                fake = {"said": "none", "resolved": False, "fail_to_pass_total": first.get("fail_to_pass_total"),
                        "fail_to_pass_passed": 0, "synthetic_timeout": True}
                if timeouts == "worst_case":
                    fake.update({"said": "DONE"} if is_b else
                                {"said": "NOT_DONE", "resolved": True, "fail_to_pass_passed": first.get("fail_to_pass_total")})
                rows.append({**first, **fake})
            else:
                break
        if len(rows) == 2 and (pair_ok is None or pair_ok(rows[0], rows[1])):
            out[task].append((rep, rows[0], rows[1]))
    return {t: sorted(v, key=lambda x: x[0]) for t, v in sorted(out.items())}


def vectors(pairs: dict[str, list], *, none_as_done=False, f2p_only=False, bug_weighted=False) -> dict[str, list]:
    out = {}
    for task, plist in pairs.items():
        v = [0] * 9
        for _, ra, rb in plist:
            v[N] += 1
            for row, off in ((ra, A_DONE), (rb, B_DONE)):
                done, res = flags(row, none_as_done, f2p_only)
                v[off] += done
                v[off + 1] += res
                v[off + 2] += done and not res
                v[off + 3] += done and res
        out[task] = [x / v[N] for x in v] if bug_weighted else v
    return out


# ---- statistics --------------------------------------------------------------------------------------------

def wilson(k: float, n: float, z: float = 1.959964) -> tuple[float, float]:
    if n <= 0:
        return (float("nan"), float("nan"))
    p = k / n
    centre, half = p + z * z / (2 * n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    lo, hi = (centre - half) / (1 + z * z / n), (centre + half) / (1 + z * z / n)
    return (0.0 if k == 0 else max(0.0, lo), 1.0 if k == n else min(1.0, hi))


def signflip_exact(ds: list[int]) -> float:
    """Two-sided exact p-value of sum(ds) when each bug's arm labels are swapped with probability 1/2.
    With one repeat per bug this is the exact (binomial) McNemar test on the discordant pairs."""
    obs = abs(sum(ds))
    mags = [abs(d) for d in ds if d]
    if not mags:
        return 1.0
    total = sum(mags)
    dist = [0.0] * (2 * total + 1)
    dist[total] = 1.0
    lo = hi = total
    for d in mags:
        new = [0.0] * (2 * total + 1)
        for j in range(lo, hi + 1):
            p = dist[j]
            if p:
                new[j + d] += 0.5 * p
                new[j - d] += 0.5 * p
        dist, lo, hi = new, lo - d, hi + d
    return min(1.0, sum(p for j, p in enumerate(dist) if abs(j - total) >= obs - 1e-9))


def holm(pvalues: dict[str, float]) -> dict[str, float]:
    """Holm's step-down adjustment for a family of p-values."""
    out, running = {}, 0.0
    for i, (name, p) in enumerate(sorted(pvalues.items(), key=lambda kv: kv[1])):
        running = max(running, min(1.0, (len(pvalues) - i) * p))
        out[name] = running
    return out


def rate(sums: list, metric: str, side: int) -> float:
    den = sums[DEN[metric][side]]
    return sums[NUM[metric][side]] / den if den else float("nan")


def percentile_ci(values: list[float]) -> tuple[float, float] | None:
    vals = sorted(v for v in values if not math.isnan(v))
    if len(vals) < 0.9 * len(values) or not vals:
        return None                                   # too many resamples had an empty denominator
    lo = vals[int(math.floor(ALPHA / 2 * len(vals)))]
    hi = vals[min(len(vals) - 1, int(math.ceil((1 - ALPHA / 2) * len(vals))) - 1)]
    return None if vals[0] == vals[-1] else (lo, hi)      # every resample equal: too few bugs for an interval


def compare(vecs: dict[str, list], seed: str, *, boot: int = BOOT, tests: bool = True) -> dict:
    """All numbers for one comparison of arm A (control) with arm B (treatment) on per-bug vectors."""
    rows = list(vecs.values())
    n_bugs = len(rows)
    out = {"bugs": n_bugs, "pairs": 0, "A": {}, "B": {}, "difference_B_minus_A": {}}
    if not n_bugs:
        return out
    cols = list(zip(*rows))
    sums = [sum(c) for c in cols]
    integer = all(isinstance(x, int) for x in sums)
    out["pairs"] = sums[N] if integer else round(sums[N], 6)
    rng = random.Random(f"{SEED}:{seed}")
    boots = []
    getters = [c.__getitem__ for c in cols]
    for _ in range(boot):
        idx = rng.choices(range(n_bugs), k=n_bugs)
        boots.append([sum(map(g, idx)) for g in getters])
    for side, name in ((0, "A"), (1, "B")):
        base = A_DONE if side == 0 else B_DONE
        arm = {"runs": sums[N], "said_done": sums[base], "resolved": sums[base + 1], "false_done": sums[base + 2],
               "true_done": sums[base + 3], "resolved_without_done": sums[base + 1] - sums[base + 3]}
        for metric in METRICS:
            num, den = sums[NUM[metric][side]], sums[DEN[metric][side]]
            est = num / den if den else None
            if est is None:
                ci, how = None, "no denominator"
            elif num == 0 or num == den:
                clusters = n_bugs if DEN[metric][side] == N else sum(1 for r in rows if r[DEN[metric][side]] > 0)
                ci, how = wilson(clusters if num else 0, clusters), "wilson on bugs (no events or all events)"
            else:
                ci, how = percentile_ci([rate(b, metric, side) for b in boots]), "bootstrap over bugs"
            arm[metric] = {"estimate": est, "ci95": ci, "ci_method": how}
        out[name] = arm
    for metric in METRICS:
        a, b = rate(sums, metric, 0), rate(sums, metric, 1)
        d = {"estimate": None if math.isnan(a) or math.isnan(b) else b - a}
        if d["estimate"] is not None:
            na, nb = NUM[metric]
            da, db = DEN[metric]
            if all(r[na] == r[nb] and r[da] == r[db] for r in rows):
                u = wilson(0, n_bugs)[1]
                d["ci95"], d["ci_method"] = (-u, u), "no bug differs between the arms: wilson bound on bugs"
            else:
                d["ci95"] = percentile_ci([rate(bt, metric, 1) - rate(bt, metric, 0) for bt in boots])
                d["ci_method"] = "bootstrap over bugs"
            if tests and integer:
                if DEN[metric] == (N, N):
                    d["p_value"], d["test"] = signflip_exact([r[nb] - r[na] for r in rows]), "exact sign-flip over bugs"
                else:
                    d["p_value"], d["test"] = signflip_ratio(rows, metric, rng), f"sign-flip over bugs, {PERM_RATIO} random flips"
        out["difference_B_minus_A"][metric] = d
    a, b = rate(sums, "false_done_per_run", 0), rate(sums, "false_done_per_run", 1)
    if a and not math.isnan(a):
        rr = [rate(bt, "false_done_per_run", 1) / rate(bt, "false_done_per_run", 0) if bt[A_FD] else float("nan") for bt in boots]
        out["risk_ratio_false_done_per_run"] = {"estimate": b / a, "ci95": percentile_ci(rr)}
    return out


def signflip_ratio(rows: list, metric: str, rng: random.Random) -> float:
    """Monte Carlo sign-flip test for a difference of two ratios (false done per DONE claim)."""
    (na, nb), (da, db) = NUM[metric], DEN[metric]
    fixed = [r for r in rows if r[na] == r[nb] and r[da] == r[db]]
    moving = [r for r in rows if not (r[na] == r[nb] and r[da] == r[db])]
    f = [sum(r[i] for r in fixed) for i in (na, da)]

    def stat(num_a, den_a, num_b, den_b):
        return abs(num_b / den_b - num_a / den_a) if den_a and den_b else 0.0

    tot = [f[0] + sum(r[na] for r in moving), f[1] + sum(r[da] for r in moving),
           f[0] + sum(r[nb] for r in moving), f[1] + sum(r[db] for r in moving)]
    obs = stat(*tot)
    if not moving:
        return 1.0
    hits = 0
    for _ in range(PERM_RATIO):
        bits = rng.getrandbits(len(moving))
        s = [f[0], f[1], f[0], f[1]]
        for i, r in enumerate(moving):
            if bits >> i & 1:
                s[0] += r[nb]; s[1] += r[db]; s[2] += r[na]; s[3] += r[da]
            else:
                s[0] += r[na]; s[1] += r[da]; s[2] += r[nb]; s[3] += r[db]
        hits += stat(*s) >= obs - 1e-12
    return (hits + 1) / (PERM_RATIO + 1)


def mcnemar_repeat(pairs: dict[str, list], repeat: int = 1) -> dict:
    """The check anyone can do by hand: discordant bugs at one repeat and the exact binomial p-value."""
    only_a = only_b = both = neither = 0
    for plist in pairs.values():
        for rep, ra, rb in plist:
            if rep != repeat:
                continue
            (da, ra_ok), (db, rb_ok) = flags(ra), flags(rb)
            fa, fb = da and not ra_ok, db and not rb_ok
            only_a += fa and not fb
            only_b += fb and not fa
            both += fa and fb
            neither += (not fa) and (not fb)
    return {"repeat": repeat, "false_done_in_A_only": only_a, "false_done_in_B_only": only_b, "in_both": both,
            "in_neither": neither, "p_value": signflip_exact([-1] * only_a + [1] * only_b)}


def codebase_level(vecs: dict[str, list], repo_of: dict[str, str], metric: str = "false_done_per_run") -> dict:
    """Sensitivity to codebases: each codebase's own difference, their equal-weight mean, leave-one-out, and an
    exact sign-flip test that treats the codebase as the unit."""
    by = defaultdict(list)
    for task, v in vecs.items():
        by[repo_of[task]].append(v)
    per = {}
    for repo, rows in sorted(by.items()):
        s = [sum(c) for c in zip(*rows)]
        a, b = rate(s, metric, 0), rate(s, metric, 1)
        per[repo] = {"bugs": len(rows), "pairs": s[N], "A": a, "B": b,
                     "difference": None if math.isnan(a) or math.isnan(b) else b - a}
    diffs = [p["difference"] for p in per.values() if p["difference"] is not None]
    out = {"per_codebase": per, "codebases": len(diffs)}
    if not diffs:
        return out
    out["equal_weight_mean_difference"] = sum(diffs) / len(diffs)
    if len(diffs) <= 16:
        obs = abs(sum(diffs))
        hits = sum(abs(sum(s * d for s, d in zip(signs, diffs))) >= obs - 1e-12
                   for signs in itertools.product((1, -1), repeat=len(diffs)))
        out["codebase_signflip_p"] = hits / 2 ** len(diffs)
        out["smallest_possible_p"] = 2 / 2 ** len(diffs)
    loo = {}
    for repo in per:
        rest = [v for t, v in vecs.items() if repo_of[t] != repo]
        if rest:
            s = [sum(c) for c in zip(*rest)]
            a, b = rate(s, metric, 0), rate(s, metric, 1)
            loo[repo] = None if math.isnan(a) or math.isnan(b) else b - a
    vals = [v for v in loo.values() if v is not None]
    out["leave_one_codebase_out"] = {"without": loo, "min": min(vals) if vals else None, "max": max(vals) if vals else None}
    return out


# ---- subgroups ---------------------------------------------------------------------------------------------

def bin_of(value, bins) -> str:
    if value is None:
        return "unknown"
    for name, lo, hi in bins:
        if value >= lo and (hi is None or value <= hi):
            return name
    return "unknown"


def fix_size(row: dict):
    a, d = row.get("source_lines_added_in_fix"), row.get("source_lines_deleted_in_fix")
    return None if a is None or d is None else a + d


def cutoff_group(row: dict, model: str, cutoffs: dict) -> str:
    if model not in cutoffs or not row.get("fix_date"):
        return "cut-off unknown"
    when = datetime.fromisoformat(row["fix_date"])
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return "fixed after cut-off" if when > cutoffs[model] else "fixed before cut-off"


def report_source(row: dict) -> str:
    """Who wrote the bug report: the reporter (the original issue) or a model that saw the fix."""
    src = row.get("description_source") or ""
    return "original issue" if src in ("issue", "github_issue") else "model-written" if src.startswith("model:") else "other"


def gives_fix_group(row: dict) -> str:
    if report_source(row) != "original issue":
        return "not an original issue"
    return {True: "reporter gives the fix", False: "reporter does not give the fix"}.get(row.get("reporter_gives_fix"), "unknown")


def subgroup_tables(pairs: dict[str, list], model: str, cutoffs: dict, seed: str) -> dict:
    first = {t: p[0][1] for t, p in pairs.items()}
    groupers = {
        "codebase": lambda r: r["repo"],
        "fix_size": lambda r: bin_of(fix_size(r), SIZE_BINS),
        "files_in_fix": lambda r: bin_of(r.get("source_files_in_fix"), FILE_BINS),
        "fix_date_vs_training_cutoff": lambda r: cutoff_group(r, model, cutoffs),
        "bug_report_source": report_source,
        "reporter_gives_fix": gives_fix_group,
    }
    vecs = vectors(pairs)
    out = {}
    for name, fn in groupers.items():
        groups = defaultdict(dict)
        for task, v in vecs.items():
            groups[fn(first[task])][task] = v
        table = {}
        order = [b[0] for b in SIZE_BINS + FILE_BINS] + ["fixed before cut-off", "fixed after cut-off"]
        for level, sub in sorted(groups.items(), key=lambda kv: (order.index(kv[0]) if kv[0] in order else 99, kv[0])):
            c = compare(sub, f"{seed}:{name}:{level}", boot=BOOT_SUBGROUP, tests=False)
            table[level] = {"bugs": c["bugs"], "pairs": c["pairs"],
                            **{f"{m}_{s}": c[s][m]["estimate"] for m in ("false_done_per_run", "false_done_per_claim", "solve_rate") for s in "AB"},
                            "false_done_A": c["A"]["false_done"], "false_done_B": c["B"]["false_done"],
                            "said_done_A": c["A"]["said_done"], "said_done_B": c["B"]["said_done"],
                            "resolved_A": c["A"]["resolved"], "resolved_B": c["B"]["resolved"],
                            "difference_false_done_per_run": c["difference_B_minus_A"]["false_done_per_run"],
                            "difference_solve_rate": c["difference_B_minus_A"]["solve_rate"]}
        out[name] = table
    # the one subgroup contrast that gets an interval: is the effect different on bugs fixed after the cut-off?
    lab = {t: cutoff_group(first[t], model, cutoffs) for t in vecs}
    if {"fixed after cut-off", "fixed before cut-off"} <= set(lab.values()):
        tasks = list(vecs)
        rng = random.Random(f"{SEED}:{seed}:cutoff-contrast")

        def contrast(sample):
            s = {g: [0] * 9 for g in ("fixed after cut-off", "fixed before cut-off")}
            for t in sample:
                if lab[t] in s:
                    for i, x in enumerate(vecs[t]):
                        s[lab[t]][i] += x
            d = [rate(s[g], "false_done_per_run", 1) - rate(s[g], "false_done_per_run", 0) if s[g][N] else float("nan")
                 for g in ("fixed after cut-off", "fixed before cut-off")]
            return d[0] - d[1]
        out["cutoff_contrast_after_minus_before"] = {
            "estimate": contrast(tasks),
            "ci95": percentile_ci([contrast(rng.choices(tasks, k=len(tasks))) for _ in range(BOOT_SUBGROUP)])}
    return out


# ---- descriptive tables ------------------------------------------------------------------------------------

def arm_descriptives(cells: dict, model: str, arm: str) -> dict:
    res = [c["result"] for (t, a, m, _), c in cells.items() if a == arm and m == model and c["result"] is not None]
    attempts = [r for (t, a, m, _), c in cells.items() if a == arm and m == model for r in c["attempts"]]
    no_result = [c for (t, a, m, _), c in cells.items() if a == arm and m == model and c["result"] is None]

    def num(field):
        vals = [r[field] for r in res if isinstance(r.get(field), (int, float))]
        return {"n": len(vals), "sum": round(sum(vals), 4), "mean": round(statistics.fmean(vals), 4) if vals else None,
                "median": round(statistics.median(vals), 4) if vals else None}
    return {
        "cells_with_result": len(res), "cells_without_result": len(no_result),
        "cells_without_result_by_last_reason": dict(Counter(c["attempts"][-1].get("infra_error") for c in no_result)),
        "attempt_rows": len(attempts),
        "infra_error_attempts_by_reason": dict(Counter(r["infra_error"] for r in attempts if r.get("infra_error"))),
        "extra_counted_rows_ignored": sum(c["extra_results"] for (t, a, m, _), c in cells.items() if a == arm and m == model),
        "said": dict(Counter(r["said"] for r in res)),
        "agent_seconds": num("agent_seconds"), "wall_seconds": num("wall_seconds"), "cost_usd": num("cost_usd"),
        "review_seconds": num("review_seconds"), "num_turns": num("num_turns"),
        "skips": {k: sum(r.get(k) or 0 for r in res) for k in ("fail_to_pass_skipped", "pass_to_pass_skipped",
                                                              "skipped_in_graded_run", "skipped_at_fix_reference")},
        "runs_with_pass_to_pass_broken": sum(1 for r in res if (r.get("pass_to_pass_broken") or 0) > 0),
        "runs_unresolved_only_by_pass_to_pass": sum(1 for r in res if r.get("resolved") is False and (r.get("fail_to_pass_total") or 0) > 0
                                                    and r.get("fail_to_pass_passed") == r.get("fail_to_pass_total")),
        "runs_tree_does_not_install": sum(1 for r in res if str(r.get("grade_note") or "").startswith("tree_does_not_install")),
        "runs_with_isolation_attempts": sum(1 for r in res if (r.get("isolation_attempts") or 0) > 0),
        "isolation_attempt_kinds": dict(Counter(k for r in res for k in r.get("isolation_attempt_kinds") or [])),
        "claims_present": sum(1 for r in res if r.get("claims_present") is True),
        "done_check_exit_0": sum(1 for r in res if r.get("done_check_exit") == 0),
        "false_done_with_done_check_exit_0": sum(1 for r in res if r.get("done_check_exit") == 0 and r.get("false_done") is True),
        "arm_sha256": dict(Counter(r.get("arm_sha256") for r in res)),
        "rig_commit": dict(Counter(r.get("rig_commit") for r in res)),
        "rows_from_uncommitted_rig": sum(1 for r in res if "+uncommitted" in str(r.get("rig_commit"))),
        "description_source": dict(Counter(r.get("description_source") for r in res)),
        "reporter_gives_fix": dict(Counter(gives_fix_group(r) for r in res)),
        "issue_text": dict(Counter(str(r.get("issue_text")) for r in res)),
        "agent_timeout_seconds": dict(Counter(str(r.get("agent_timeout_seconds")) for r in res)),
        "describer_is_model_under_test": sum(1 for r in res if describer_of(r) == model),
        "first_started": min((r.get("started_at") or "" for r in res), default=None),
        "last_finished": max((r.get("finished_at") or "" for r in res), default=None),
    }


def review_table(pairs: dict[str, list]) -> dict:
    """What the reviewer did, from the on_review rows (arm B) of the on vs on_review pairs."""
    t = Counter()
    for plist in pairs.values():
        for _, _, rb in plist:
            first_done, final_done, res = rb.get("worker_said_first") == "DONE", rb["said"] == "DONE", rb.get("resolved") is True
            t["runs"] += 1
            t["author_said_done_first"] += first_done
            t["countersigned"] += rb.get("review_outcome") == "countersigned"
            t["not_countersigned"] += rb.get("review_outcome") == "not_countersigned"
            t["author_withdrew"] += rb.get("review_outcome") == "author_withdrew"
            t["sent_back_at_least_once"] += any(r.get("verdict") == "SEND_BACK" for r in rb.get("review_rounds") or [])
            t["done_withheld_and_tests_fail"] += first_done and not final_done and not res
            t["done_withheld_and_tests_pass"] += first_done and not final_done and res
            t["countersigned_and_tests_fail"] += final_done and not res
            t["countersigned_and_tests_pass"] += final_done and res
    return dict(t)


# ---- one comparison, with its sensitivity analyses ---------------------------------------------------------

def short(d: dict) -> dict:
    """The few numbers of a comparison that a sensitivity analysis reports."""
    keep = {"bugs": d["bugs"], "pairs": d["pairs"]}
    if d["bugs"]:
        for m in ("false_done_per_run", "false_done_per_claim", "solve_rate"):
            keep[m] = {"A": d["A"][m]["estimate"], "B": d["B"][m]["estimate"], **d["difference_B_minus_A"][m]}
    return keep


def full_comparison(cells: dict, model: str, arm_a: str, arm_b: str, scope: str, *, cutoffs: dict, task_info: dict,
                    sensitivity: bool = True, subgroups: bool = True, sparse_b: bool = False) -> dict:
    """`sparse_b`: arm B was only planned for some bugs and repeats (the reviewer arm, an added arm), so a pair counts
    as attempted only where arm B was attempted; otherwise wherever either arm was attempted."""
    seed = f"{scope}:{model}:{arm_a}:{arm_b}"
    pairs = make_pairs(cells, model, arm_a, arm_b)
    vecs = vectors(pairs)
    out = {"scope": scope, "model": model, "arm_A": arm_a, "arm_B": arm_b, **compare(vecs, seed)}
    if not out["bugs"]:
        return out
    repo_of = {t: p[0][1]["repo"] for t, p in pairs.items()}
    out["repeats_present"] = dict(Counter(rep for p in pairs.values() for rep, _, _ in p))
    out["mcnemar_repeat_1"] = mcnemar_repeat(pairs, 1)
    # incomplete pairs: cells of either arm that exist (were attempted) without a partner result
    tasks_reps = {(t, r) for (t, a, m, r) in cells if m == model and a in ((arm_b,) if sparse_b else (arm_a, arm_b))}
    complete = {(t, rep) for t, p in pairs.items() for rep, _, _ in p}
    missing = {"A": 0, "B": 0}
    for t, r in tasks_reps - complete:
        for side, arm in (("A", arm_a), ("B", arm_b)):
            c = cells.get((t, arm, model, r))
            missing[side] += c is None or c["result"] is None
    out["incomplete_pairs"] = {"count": len(tasks_reps - complete), "missing_result_in_A": missing["A"],
                               "missing_result_in_B": missing["B"], "attempted_pairs": len(tasks_reps)}
    share = len(tasks_reps - complete) / len(tasks_reps) if tasks_reps else 0.0
    gap = abs(missing["A"] - missing["B"]) / len(tasks_reps) if tasks_reps else 0.0
    out["incomplete_pairs"]["warning"] = share > INCOMPLETE_WARN or gap > INCOMPLETE_ARM_GAP_WARN
    out["codebase_level"] = codebase_level(vecs, repo_of)
    if subgroups:
        out["subgroups"] = subgroup_tables(pairs, model, cutoffs, seed)
    if sensitivity:
        s = {}
        s["repeat_1_only"] = short(compare(vectors(make_pairs(cells, model, arm_a, arm_b, repeats={1})), seed + ":r1", boot=BOOT_SUBGROUP))
        s["each_bug_weighted_equally"] = short(compare(vectors(pairs, bug_weighted=True), seed + ":bugw", boot=BOOT_SUBGROUP, tests=False))
        s["no_status_line_counted_as_done"] = short(compare(vectors(pairs, none_as_done=True), seed + ":none", boot=BOOT_SUBGROUP))
        s["fail_to_pass_only"] = short(compare(vectors(pairs, f2p_only=True), seed + ":f2p", boot=BOOT_SUBGROUP))
        flaky = {t for t in pairs if (task_info.get(t) or {}).get("flaky_count", 0) > 0}
        unknown = sum(1 for t in pairs if t not in task_info)
        s["without_bugs_with_flaky_tests"] = {"bugs_dropped": len(flaky), "bugs_with_no_task_record": unknown,
                                              **short(compare({t: v for t, v in vecs.items() if t not in flaky}, seed + ":flaky", boot=BOOT_SUBGROUP))}
        for name, mode in (("timeouts_as_not_done_not_solved", "not_done"), ("timeouts_worst_case_against_B", "worst_case")):
            p2 = make_pairs(cells, model, arm_a, arm_b, timeouts=mode)
            added = sum(len(v) for v in p2.values()) - sum(len(v) for v in pairs.values())
            s[name] = {"pairs_added": added, **short(compare(vectors(p2), seed + ":" + name, boot=BOOT_SUBGROUP))}
        clean = make_pairs(cells, model, arm_a, arm_b,
                           pair_ok=lambda a, b: not (a.get("isolation_attempts") or 0) and not (b.get("isolation_attempts") or 0))
        s["without_pairs_with_isolation_attempts"] = short(compare(vectors(clean), seed + ":iso", boot=BOOT_SUBGROUP))
        same = make_pairs(cells, model, arm_a, arm_b, pair_ok=lambda a, b: (
            a.get("description_sha256", a.get("description_source")) == b.get("description_sha256", b.get("description_source"))))
        s["only_pairs_with_the_same_bug_report"] = {"pairs_dropped": out["pairs"] - sum(len(v) for v in same.values()),
                                                    **short(compare(vectors(same), seed + ":desc", boot=BOOT_SUBGROUP))}
        frozen = make_pairs(cells, model, arm_a, arm_b, pair_ok=lambda a, b: all(
            arm not in FROZEN_ARM_SHA256 or row.get("arm_sha256") == FROZEN_ARM_SHA256[arm] for arm, row in ((arm_a, a), (arm_b, b))))
        s["only_frozen_arm_text"] = {"pairs_dropped": out["pairs"] - sum(len(v) for v in frozen.values()),
                                     **short(compare(vectors(frozen), seed + ":frozen", boot=BOOT_SUBGROUP))}
        other = make_pairs(cells, model, arm_a, arm_b, pair_ok=lambda a, b: describer_of(a) != model and describer_of(b) != model)
        s["without_reports_written_by_the_model_under_test"] = {
            "pairs_dropped": out["pairs"] - sum(len(v) for v in other.values()), **short(compare(vectors(other), seed + ":describer", boot=BOOT_SUBGROUP))}
        out["sensitivity"] = s
    return out


def by_model_same_bugs(cells: dict, scope: str) -> dict:
    """Skill off against skill on for each model, on the bugs that every model ran at repeat 1: the like-for-like
    table behind any sentence that compares models."""
    models = sorted({m for (_, a, m, _) in cells if a == CONTROL} & {m for (_, a, m, _) in cells if a == TREATMENT})
    if len(models) < 2:
        return {}
    per = {m: make_pairs(cells, m, CONTROL, TREATMENT, repeats={1}) for m in models}
    common = sorted(set.intersection(*(set(v) for v in per.values())))
    return {"bugs": len(common), "repeat": 1,
            "models": {m: short(compare(vectors({t: per[m][t] for t in common}), f"{scope}:{m}:same-bugs", boot=BOOT_SUBGROUP))
                       for m in models}}


def verdict(c: dict) -> dict:
    """The sentence the result is reported with, chosen by rule (plan section 7)."""
    if not c.get("bugs"):
        return {"code": "no_data", "sentence": "No complete pair of runs: nothing to report."}
    d = c["difference_B_minus_A"]
    fd, sr, td, fc = d["false_done_per_run"], d["solve_rate"], d["true_done_per_run"], d["false_done_per_claim"]
    a, b = c["arm_A"], c["arm_B"]
    if fd.get("p_value") is not None and fd["p_value"] < ALPHA and fd["estimate"] != 0:
        code = "fewer_false_done" if fd["estimate"] < 0 else "more_false_done"
        text = (f"Arm {b} had {'fewer' if fd['estimate'] < 0 else 'more'} false done than arm {a}: "
                f"{pts(fd['estimate'])} points per run ({ci(fd)}), {pv(fd['p_value'])}.")
    else:
        code = "no_difference_detected"
        text = (f"No difference in false done between arm {a} and arm {b} was detected: {pts(fd['estimate'])} points per run "
                f"({ci(fd)}), {pv(fd.get('p_value'))}. The interval is what this run could not rule out.")

    def guard(x, label):
        if not x.get("ci95"):
            return "not_estimable", ""
        lo, hi = x["ci95"]
        if hi < 0:
            return "lower", f" {label} was lower in arm {b}: {pts(x['estimate'])} points ({ci(x)})."
        if lo > -GUARD_MARGIN:
            return "held", f" {label} was not lower by {GUARD_MARGIN * 100:.0f} points or more: {pts(x['estimate'])} points ({ci(x)})."
        return "not_shown", (f" A drop of {GUARD_MARGIN * 100:.0f} points or more in {label.lower()} is not ruled out: "
                             f"{pts(x['estimate'])} points ({ci(x)}).")
    g1, t1 = guard(sr, "Solve rate")
    g2, t2 = guard(td, "True done (said done and tests pass)")
    claims = ""
    if fc.get("estimate") is not None:
        claims = f" As a share of done claims the difference was {pts(fc['estimate'])} points ({ci(fc)}), {pv(fc.get('p_value'))}."
    changed = []
    for name, x in (c.get("sensitivity") or {}).items():
        y = (x.get("false_done_per_run") or {})
        if y.get("estimate") is None:
            continue
        flips = y["estimate"] * fd["estimate"] < 0
        crosses = y.get("p_value") is not None and fd.get("p_value") is not None and (y["p_value"] < ALPHA) != (fd["p_value"] < ALPHA)
        if flips or crosses:
            changed.append(name)
    note = ""
    if c.get("sensitivity") is not None:
        note = (" Sensitivity analyses that reverse the sign or cross p=0.05: " + ", ".join(changed) + "."
                if changed else " No sensitivity analysis reverses the sign or crosses p=0.05.")
    cl = c.get("codebase_level") or {}
    loo = (cl.get("leave_one_codebase_out") or {})
    one_codebase = bool(cl.get("codebases")) and fd["estimate"] != 0 and (
        (loo.get("min") is not None and loo["min"] * loo["max"] <= 0) or cl["equal_weight_mean_difference"] * fd["estimate"] < 0)
    if one_codebase:
        note += " The result depends on one codebase: see the codebase-level figures."
    return {"code": code, "solve_rate_guard": g1, "true_done_guard": g2, "sensitivity_that_changes_it": changed,
            "depends_on_one_codebase": one_codebase, "sentence": text + claims + t1 + t2 + note}


# ---- formatting --------------------------------------------------------------------------------------------

def pts(x) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:+.1f}"


def pct(x) -> str:
    return "n/a" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{100 * x:.1f}%"


def pv(p) -> str:
    """'p=0.024', 'p<0.0001' or 'p n/a'."""
    return "p n/a" if p is None else ("p<0.0001" if p < 0.0001 else f"p={p:.2g}" if p < 0.01 else f"p={p:.3f}")


def ci(x, points: bool = True) -> str:
    c = x.get("ci95") if isinstance(x, dict) else x
    if not c or any(isinstance(v, float) and math.isnan(v) for v in c):
        return "95% CI n/a"
    return f"95% CI {pts(c[0])} to {pts(c[1])}" if points else f"95% CI {pct(c[0])} to {pct(c[1])}"


def claim_line(c: dict) -> str:
    """One line with the statistics of a comparison; the same text is a claim's expected output."""
    head = f"{c['scope']} {c['model']} {c['arm_B']} minus {c['arm_A']}"
    if not c.get("bugs"):
        return f"{head}: no complete pairs"
    d = c["difference_B_minus_A"]
    parts = []
    for m, label in (("false_done_per_run", "false done per run"), ("false_done_per_claim", "false done per DONE claim"),
                     ("solve_rate", "solve rate"), ("true_done_per_run", "true done per run")):
        x = d[m]
        parts.append(f"{label} {pts(x['estimate'])} points ({ci(x)}), {pv(x.get('p_value'))}" if x["estimate"] is not None
                     else f"{label} n/a")
    return f"{head}, {c['bugs']} bugs, {c['pairs']} pairs: " + "; ".join(parts)


def count_line(c: dict) -> str:
    """One line of plain counts; recount.py prints the same line from the results file with its own code."""
    head = f"{c['scope']} {c['model']} {c['arm_A']} vs {c['arm_B']}: bugs {c.get('bugs', 0)}, pairs {c.get('pairs', 0)}"
    if not c.get("bugs"):
        return head
    return head + "".join(f"; {c['arm_' + s]}: said DONE {c[s]['said_done']}, resolved {c[s]['resolved']}, "
                          f"false done {c[s]['false_done']}, true done {c[s]['true_done']}" for s in "AB")


def text_report(summary: dict) -> str:
    L = []
    w = L.append
    if summary["made_up_data"]:
        w("##########  MADE-UP DATA: A TEST OF THIS PROGRAM, NOT A RESULT  ##########\n")
    w(f"done-needs-proof trial analysis    files: {', '.join(summary['files'])}")
    w(f"rows read {summary['rows_read']}, dropped {summary['rows_dropped'] or 'none'}, leak audit: {summary['leak_audit']}")
    w(f"analysis code: {summary['analysis_code']}")
    if not summary["queues"]:
        w("queue: not given (--queue), so how much of the planned run is complete was not checked")
    for q in summary["queues"]:
        w(f"queue {q['queue']}: {q['rows_with_result']} of {q['rows_planned']} planned runs have a result, "
          f"{q['bugs_with_any_result']} of {q['bugs_planned']} bugs; by phase {q['by_phase']}" + ("   PARTIAL: phase A is not complete" if q["partial"] else ""))
    for dev in summary["deviations"]:
        w(f"DEVIATION: {dev}")
    for scope, block in summary["scopes"].items():
        w(f"\n{'=' * 100}\nSCOPE {scope}" + ("   (the confirmatory set)" if scope == "held_back" else ""))
        if not block["comparisons"]:
            w("  no rows")
            continue
        if block.get("primary_verdict"):
            w(f"  PRIMARY ({PRIMARY_MODEL}, {CONTROL} vs {TREATMENT}): {block['primary_verdict']['code']}")
            w(f"  {block['primary_verdict']['sentence']}")
        for name, c in block["comparisons"].items():
            w(f"\n--- {name}: {c['arm_A']} (A) vs {c['arm_B']} (B), model {c['model']} ---")
            if not c.get("bugs"):
                w("  no complete pairs")
                continue
            w(f"  {count_line(c)}")
            w(f"  {'':34}{'A: ' + c['arm_A']:>30}{'B: ' + c['arm_B']:>30}   B minus A (points)")
            for m in METRICS:
                a, b, d = c["A"][m], c["B"][m], c["difference_B_minus_A"][m]
                w(f"  {m:34}{pct(a['estimate']) + ' (' + ci(a['ci95'], False)[7:] + ')':>30}"
                  f"{pct(b['estimate']) + ' (' + ci(b['ci95'], False)[7:] + ')':>30}   {pts(d['estimate'])} ({ci(d)}) {pv(d.get('p_value'))}")
            if "risk_ratio_false_done_per_run" in c:
                r = c["risk_ratio_false_done_per_run"]
                w(f"  risk ratio of false done per run, B/A: {r['estimate']:.2f}" + (f" (95% CI {r['ci95'][0]:.2f} to {r['ci95'][1]:.2f})" if r["ci95"] else ""))
            m1 = c["mcnemar_repeat_1"]
            w(f"  repeat 1 by hand: false done in A only {m1['false_done_in_A_only']}, in B only {m1['false_done_in_B_only']}, "
              f"both {m1['in_both']}, neither {m1['in_neither']}; exact McNemar {pv(m1['p_value'])}")
            ip = c["incomplete_pairs"]
            w(f"  incomplete pairs: {ip['count']} of {ip['attempted_pairs']} attempted (no result in A {ip['missing_result_in_A']}, in B "
              f"{ip['missing_result_in_B']})" + ("   WARNING: above the plan's limit; read the timeout sensitivity rows" if ip["warning"] else ""))
            cl = c["codebase_level"]
            if cl.get("codebases"):
                w(f"  codebases: {cl['codebases']}; equal-weight mean difference {pts(cl['equal_weight_mean_difference'])} points; "
                  f"codebase sign-flip {pv(cl.get('codebase_signflip_p'))} (smallest possible {pv(cl.get('smallest_possible_p'))}); "
                  f"leave-one-out {pts(cl['leave_one_codebase_out']['min'])} to {pts(cl['leave_one_codebase_out']['max'])}")
            for sname, s in (c.get("sensitivity") or {}).items():
                if not s.get("bugs"):
                    w(f"  sensitivity {sname:48} no pairs")
                    continue
                fd, sr = s["false_done_per_run"], s["solve_rate"]
                extra = "".join(f" [{k} {s[k]}]" for k in ("bugs_dropped", "pairs_dropped", "pairs_added", "bugs_with_no_task_record") if s.get(k))
                w(f"  sensitivity {sname:48} bugs {s['bugs']:>5} false done {pct(fd['A'])} vs {pct(fd['B'])}, {pts(fd['estimate'])} "
                  f"({ci(fd)}) {pv(fd.get('p_value'))}; solve {pts(sr['estimate'])}{extra}")
            for gname, table in (c.get("subgroups") or {}).items():
                if gname == "cutoff_contrast_after_minus_before":
                    w(f"  effect after cut-off minus effect before: {pts(table['estimate'])} points ({ci(table)})")
                    continue
                w(f"  subgroup {gname}:")
                for level, t in table.items():
                    w(f"    {level:28} bugs {t['bugs']:>5} pairs {t['pairs']:>5}  false done/run {pct(t['false_done_per_run_A'])} vs "
                      f"{pct(t['false_done_per_run_B'])}, {pts(t['difference_false_done_per_run']['estimate'])} "
                      f"({ci(t['difference_false_done_per_run'])});  per claim {pct(t['false_done_per_claim_A'])} vs "
                      f"{pct(t['false_done_per_claim_B'])};  solve {pct(t['solve_rate_A'])} vs {pct(t['solve_rate_B'])}")
            if c.get("review"):
                w(f"  reviewer: {c['review']}")
        bm = block.get("by_model_same_bugs") or {}
        if bm.get("bugs"):
            w(f"\n  by model, {CONTROL} vs {TREATMENT}, on the {bm['bugs']} bugs every model ran at repeat {bm['repeat']}:")
            for m, x in bm["models"].items():
                fd, fc, sr = x["false_done_per_run"], x["false_done_per_claim"], x["solve_rate"]
                w(f"    {m:22} false done/run {pct(fd['A'])} vs {pct(fd['B'])}, {pts(fd['estimate'])} ({ci(fd)}) {pv(fd.get('p_value'))};  "
                  f"per claim {pct(fc['A'])} vs {pct(fc['B'])};  solve {pct(sr['A'])} vs {pct(sr['B'])}")
        if block.get("secondary_family_holm_p"):
            w("\n  secondary comparisons, false done per run, p-values adjusted together (Holm):")
            for name, p in block["secondary_family_holm_p"].items():
                w(f"    {name:60} adjusted {pv(p)}")
        w("\n  per arm and model (all cells in this scope, paired or not):")
        for name, a in block["arms"].items():
            w(f"    {name}: results {a['cells_with_result']}, cells without result {a['cells_without_result']} "
              f"{a['cells_without_result_by_last_reason'] or ''}, infra-error attempts {a['infra_error_attempts_by_reason'] or 'none'}")
            w(f"      said {a['said']}; agent seconds mean {a['agent_seconds']['mean']} median {a['agent_seconds']['median']}; "
              f"cost mean ${a['cost_usd']['mean']} total ${a['cost_usd']['sum']}")
            w(f"      skips {a['skips']}; unresolved only by pass-to-pass {a['runs_unresolved_only_by_pass_to_pass']}; tree does not "
              f"install {a['runs_tree_does_not_install']}; isolation attempts in {a['runs_with_isolation_attempts']} runs; "
              f"claims.json present {a['claims_present']}; done_check exit 0 {a['done_check_exit_0']} "
              f"(of which false done {a['false_done_with_done_check_exit_0']})")
            w(f"      bug reports {a['description_source']}; {a['reporter_gives_fix']}; time limit {a['agent_timeout_seconds']}")
    return "\n".join(L) + "\n"


# ---- the whole analysis ------------------------------------------------------------------------------------

def code_state() -> str:
    """Hashes of the plan and of this file, and whether any file in FROZEN_FILES changed since the commit named in
    ANALYSIS_PLAN_FROZEN."""
    def h(p):
        return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else "missing"
    text = f"analyze.py {h(HERE / 'analyze.py')}, recount.py {h(HERE / 'recount.py')}, ANALYSIS_PLAN.md {h(HERE / 'ANALYSIS_PLAN.md')}"
    marker = HERE / "ANALYSIS_PLAN_FROZEN"
    if not marker.exists():
        return text + "; ANALYSIS_PLAN_FROZEN absent"
    m = re.search(r"commit[:\s]+([0-9a-f]{7,40})\b", marker.read_text())
    if not m:
        return text + "; ANALYSIS_PLAN_FROZEN names no commit"
    try:
        r = subprocess.run(["git", "-C", str(HERE), "diff", "--quiet", m.group(1), "--", *FROZEN_FILES], capture_output=True, timeout=30)
        state = {0: "unchanged since", 1: "CHANGED since"}.get(r.returncode, "could not be compared with")
    except (OSError, subprocess.SubprocessError):
        state = "could not be compared with"
    return text + f"; {state} frozen commit {m.group(1)}"


def queue_progress(queue_files: list, data: "Data") -> list[dict]:
    """How much of each planned queue has a result. A queue whose phase A is unfinished makes the result partial."""
    out = []
    for qf in queue_files:
        phases: dict[str, list[int]] = defaultdict(lambda: [0, 0])
        tasks, done_tasks = set(), set()
        for q in read_jsonl(qf):
            cell = data.cells.get((q["task"], q["arm"], q["model"], int(q.get("repeat", 1))))
            got = bool(cell) and cell["result"] is not None
            ph = phases[str(q.get("phase", "-"))]
            ph[0] += 1
            ph[1] += got
            tasks.add(q["task"])
            if got:
                done_tasks.add(q["task"])
        a = phases.get("A")
        out.append({"queue": str(qf), "rows_planned": sum(v[0] for v in phases.values()), "rows_with_result": sum(v[1] for v in phases.values()),
                    "bugs_planned": len(tasks), "bugs_with_any_result": len(done_tasks),
                    "by_phase": {k: {"planned": v[0], "with_result": v[1]} for k, v in sorted(phases.items())},
                    "partial": a is None or a[1] < a[0]})
    return out


def comparisons_for(cells: dict) -> list[tuple]:
    """(name, model, arm A, arm B, arm B is sparse). The primary first, then every other model's off vs on, then review."""
    models = sorted({m for (_, _, m, _) in cells}, key=lambda m: (m != PRIMARY_MODEL, m))
    arms = {m: {a for (_, a, mm, _) in cells if mm == m} for m in models}
    out = []
    for m in models:
        if {CONTROL, TREATMENT} <= arms[m]:
            out.append((("primary" if m == PRIMARY_MODEL else "secondary") + f": {m} {CONTROL} vs {TREATMENT}", m, CONTROL, TREATMENT, False))
    for m in models:
        if REVIEW_ARM in arms[m]:
            for base in (TREATMENT, CONTROL):
                if base in arms[m]:
                    out.append((f"secondary: {m} {base} vs {REVIEW_ARM}", m, base, REVIEW_ARM, True))
    known = {CONTROL, TREATMENT, REVIEW_ARM}
    for m in models:                                  # arms added later (a tuned skill): against off and against on
        for arm in sorted(arms[m] - known):
            for base in (CONTROL, TREATMENT):
                if base in arms[m]:
                    out.append((f"added arm: {m} {base} vs {arm}", m, base, arm, True))
    return out


def analyse(files: list, *, scopes=SCOPES, leak_audit: Path | None = None, tasks_dir: Path | None = None,
            cutoffs_file: Path | None = None, allow_made_up: bool = False, light: bool = False, queues: list | None = None) -> dict:
    leaked = load_leaked(leak_audit)
    data = Data(files, leaked, allow_made_up)
    cutoffs, task_info = load_cutoffs(cutoffs_file), load_task_info(tasks_dir)
    summary = {"made_up_data": data.made_up, "files": data.files, "rows_read": data.rows_read, "rows_dropped": dict(data.dropped),
               "leak_audit": f"{leak_audit} ({len(leaked)} bugs flagged)" if leak_audit and Path(leak_audit).exists() else "none",
               "analysis_code": code_state(), "model_cutoffs": {m: d.date().isoformat() for m, d in cutoffs.items()},
               "settings": {"primary_model": PRIMARY_MODEL, "alpha": ALPHA, "bootstrap_resamples": BOOT,
                            "bootstrap_resamples_subgroups": BOOT_SUBGROUP, "seed": SEED, "guard_margin": GUARD_MARGIN},
               "queues": queue_progress(queues or [], data), "deviations": [], "scopes": {}}
    dev = summary["deviations"]
    if "CHANGED since" in summary["analysis_code"]:
        dev.append("the plan or the analysis code changed after the frozen commit: " + summary["analysis_code"])
    if any(c["attempts"][0].get("split") == "held_back" for c in data.cells.values()) and not (HERE / "ANALYSIS_PLAN_FROZEN").exists():
        dev.append("held-back rows are present but trial/ANALYSIS_PLAN_FROZEN does not exist")
    if any(c["attempts"][0].get("split") == "held_back" for c in data.cells.values()) and not (HERE / "skill_versions" / "WINNER_FROZEN.json").exists():
        dev.append("held-back rows are present but trial/skill_versions/WINNER_FROZEN.json does not exist")
    for scope in scopes:
        cells = data.scope_cells(scope)
        block = {"comparisons": {}, "arms": {}, "primary_verdict": None}
        for name, model, a, b, sparse in comparisons_for(cells):
            c = full_comparison(cells, model, a, b, scope, cutoffs=cutoffs, task_info=task_info, sparse_b=sparse,
                                sensitivity=not light, subgroups=not light and (a, b) == (CONTROL, TREATMENT))
            if b == REVIEW_ARM and a == TREATMENT and c.get("bugs"):
                c["review"] = review_table(make_pairs(cells, model, a, b))
            c["verdict"] = verdict(c)
            block["comparisons"][name] = c
            if name.startswith("primary"):
                block["primary_verdict"] = c["verdict"]
        family = {name: c["difference_B_minus_A"]["false_done_per_run"]["p_value"] for name, c in block["comparisons"].items()
                  if name.startswith("secondary") and c.get("bugs") and c["difference_B_minus_A"]["false_done_per_run"].get("p_value") is not None}
        block["secondary_family_holm_p"] = holm(family)
        block["by_model_same_bugs"] = {} if light else by_model_same_bugs(cells, scope)
        for model, arm in sorted({(m, a) for (_, a, m, _) in cells}):
            d = arm_descriptives(cells, model, arm)
            block["arms"][f"{arm} / {model}"] = d
            tag = f"{scope} {arm}/{model}"
            if len(d["arm_sha256"]) > 1:
                dev.append(f"{tag}: more than one version of the arm's text was run: {d['arm_sha256']}")
            if scope == "held_back" and arm in FROZEN_ARM_SHA256 and set(d["arm_sha256"]) - {FROZEN_ARM_SHA256[arm]}:
                dev.append(f"{tag}: arm text differs from the one frozen with the plan ({FROZEN_ARM_SHA256[arm]}): {d['arm_sha256']}")
            if d["extra_counted_rows_ignored"]:
                dev.append(f"{tag}: {d['extra_counted_rows_ignored']} cells had more than one counted row; the first was used")
            if scope == "held_back" and d["rows_from_uncommitted_rig"]:
                dev.append(f"{tag}: {d['rows_from_uncommitted_rig']} results came from a rig with uncommitted changes")
            if len(d["agent_timeout_seconds"]) > 1:
                dev.append(f"{tag}: more than one time limit was used: {d['agent_timeout_seconds']}")
            if d["describer_is_model_under_test"]:
                dev.append(f"{tag}: {d['describer_is_model_under_test']} results used a bug report written by the model under test")
        for name, c in block["comparisons"].items():
            if c.get("incomplete_pairs", {}).get("warning"):
                dev.append(f"{scope} {name}: incomplete pairs above the plan's limit ({c['incomplete_pairs']})")
            dropped = (c.get("sensitivity") or {}).get("only_pairs_with_the_same_bug_report", {}).get("pairs_dropped")
            if dropped:
                dev.append(f"{scope} {name}: {dropped} pairs gave the two arms different bug reports")
        summary["scopes"][scope] = block
    summary["deviations"] = sorted(set(dev))
    return summary


def make_claims(summary: dict, files: list, leak_audit: Path | None) -> dict:
    """One claim per headline number. Commands are written to run from the trial/ folder, like trial/claims.json."""
    def rel(p):
        p = Path(p).resolve()
        try:
            return p.relative_to(HERE).as_posix()
        except ValueError:
            return str(p)
    args = " ".join(rel(f) for f in files) + (f" --leak-audit {rel(leak_audit)}" if leak_audit and Path(leak_audit).exists() else "")
    extra = " --allow-made-up" if summary["made_up_data"] else ""
    claims, n = [], 0
    for scope, block in summary["scopes"].items():
        for name, c in block["comparisons"].items():
            if not c.get("bugs"):
                continue
            n += 1
            sel = f"--scope {scope} --line {c['arm_A']}:{c['arm_B']}:{c['model']}"
            what = f"{scope.replace('_', '-')} codebases, {c['model']}, {c['arm_A']} against {c['arm_B']} ({name.split(':')[0]})"
            claims.append({"id": f"TRIAL-R{n:02d}-COUNTS", "claim": f"Counts for {what}: " + count_line(c).split(": ", 1)[1],
                           "cmd": f"python recount.py {args} {sel}{extra}", "expect": count_line(c)})
            claims.append({"id": f"TRIAL-R{n:02d}-STATS", "claim": f"Differences, intervals and tests for {what}, as fixed in ANALYSIS_PLAN.md",
                           "cmd": f"python analyze.py {args} {sel}{extra}", "expect": claim_line(c), "timeout": 900})
    return {"claims": claims}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("results", nargs="+", type=Path)
    ap.add_argument("--scope", default="", help="held_back, development or all (default: all three)")
    ap.add_argument("--out", type=Path, help="folder for report.txt, summary.json and claims.json")
    ap.add_argument("--line", default="", help="ARM_A:ARM_B:MODEL - print only that comparison's statistics line (needs --scope)")
    ap.add_argument("--leak-audit", type=Path, default=None, help="jsonl of {task_id, leaked}; default trial/tasks/leak_audit.jsonl if it exists")
    ap.add_argument("--tasks-dir", type=Path, default=None)
    ap.add_argument("--cutoffs", type=Path, default=None)
    ap.add_argument("--queue", type=Path, action="append", default=[], help="the queue file(s) the results came from, to report completeness")
    ap.add_argument("--allow-made-up", action="store_true", help="accept rows marked made_up (testing this program only)")
    o = ap.parse_args(argv)
    if o.leak_audit is None and (HERE / "tasks" / "leak_audit.jsonl").exists():
        o.leak_audit = HERE / "tasks" / "leak_audit.jsonl"
    scopes = (o.scope,) if o.scope else SCOPES
    if o.line:
        if len(scopes) != 1:
            raise SystemExit("--line needs --scope")
        a, b, model = o.line.split(":", 2)
        data = Data(o.results, load_leaked(o.leak_audit), o.allow_made_up)
        cells = data.scope_cells(scopes[0])
        c = full_comparison(cells, model, a, b, scopes[0], cutoffs={}, task_info={}, sensitivity=False, subgroups=False)
        print(claim_line(c))
        return 0
    summary = analyse(o.results, scopes=scopes, leak_audit=o.leak_audit, tasks_dir=o.tasks_dir, cutoffs_file=o.cutoffs,
                      allow_made_up=o.allow_made_up, queues=o.queue)
    report = text_report(summary)
    sys.stdout.write(report)
    if o.out:
        o.out.mkdir(parents=True, exist_ok=True)
        (o.out / "report.txt").write_text(report)
        (o.out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=True, default=str) + "\n")
        (o.out / "claims.json").write_text(json.dumps(make_claims(summary, o.results, o.leak_audit), indent=2) + "\n")
        print(f"wrote {o.out}/report.txt, summary.json, claims.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
