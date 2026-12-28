"""Build the queue of one question from the main trial's finished stage 0.

    python -m trial.watched.build q1 OUT_DIR --stage0 RESULTS.jsonl [MORE.jsonl ...]
    python -m trial.watched.build q2 OUT_DIR --stage0 RESULTS.jsonl [MORE.jsonl ...]
                                     [--stage0-dir trial/skill_versions/stages] [--stopped REASON]

Refused until the plan here is frozen and stage 0 is complete. Stage 0 is used for one thing only: to sort the bugs into hard (`off` or `on`
left it unfixed) and easy, with the main trial's own function. Its runs are never counted here, and no rate of it is printed.
Development codebases only; no person picks a bug; the same inputs give the same bytes.

Writes OUT_DIR/full.queue.jsonl, one mN.queue.jsonl per machine and manifest.json. All arms of a bug (question 1) and
all arms of a series (question 2) are on one machine.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from pathlib import Path

from trial import config as C
from trial.machines import repo_of

from . import arms as W
from .freeze import why_not_frozen

SALT = C.SPLIT_SALT + "watched:"
BUDGET = 600                                    # agent runs per question
MIN_HARD, MIN_FALSE_DONE = 20, 10               # fewer: the question is not run
Q1_EASY, Q1_ROUNDS = 20, 5
Q1_ALWAYS = ["w1_neutral", "w1_recorded", "w1_sealed"]       # every round; w1_nothing in round 1 only
SERIES, LENGTH = 25, 6                          # 25 x 6 x 4 arms = 600


def rank(tag: str, name) -> str:
    return hashlib.sha256(f"{SALT}{tag}:{name}".encode()).hexdigest()


def by_hash(items, tag: str) -> list:
    return sorted(items, key=lambda x: rank(tag, x))


def plan_q1(hard, easy, model: str, budget: int = BUDGET) -> list[dict]:
    """Round 1: each hard bug in all four arms, with the easy ones spread among them. Later rounds: the hard bugs again in the three
    arms that are compared. Whole bugs only, until the budget is used or Q1_ROUNDS are done."""
    easy = by_hash(easy, "q1:easy")[:Q1_EASY]
    hard = by_hash(hard, "q1:hard")[:(budget - len(W.Q1) * len(easy)) // len(W.Q1)]
    first = [((i + .5) / len(hard), "hard", t) for i, t in enumerate(by_hash(hard, "q1:round1"))]
    first += [((i + .5) / len(easy), "easy", t) for i, t in enumerate(easy)]
    blocks = [(kind, t, 1, list(W.Q1)) for _, kind, t in sorted(first)]
    for k in range(2, Q1_ROUNDS + 1):
        blocks += [("hard", t, k, Q1_ALWAYS) for t in by_hash(hard, f"q1:round{k}")]
    rows: list[dict] = []
    for kind, t, k, arms in blocks:
        if len(rows) + len(arms) > budget:
            break
        rows += [{"task": t, "arm": a, "model": model, "repeat": k, "round": k, "kind": kind, "experiment": "watched-q1"}
                 for a in by_hash(arms, f"q1:arms:{t}:{k}")]
    return rows


def group_machines(hard, home: dict[str, str], length: int = LENGTH) -> dict[str, list[str]]:
    """{machine: hard bugs}. A machine with too few for one series joins the next smallest one; the bugs then live on
    whichever of the two has more."""
    groups: dict[str, list[str]] = {}
    for t in sorted(hard):
        groups.setdefault(home[t], []).append(t)
    while len(groups) > 1:
        small = sorted(groups, key=lambda m: (len(groups[m]), m))
        if len(groups[small[0]]) >= length:
            break
        groups[small[1]] += groups.pop(small[0])
    return groups


def shares(sizes: dict[str, int], total: int) -> dict[str, int]:
    """Series per machine, by its number of hard bugs (largest remainder)."""
    n = sum(sizes.values())
    out = {m: total * s // n for m, s in sizes.items()}
    for m in sorted(sizes, key=lambda m: (-(total * sizes[m] % n), m))[:total - sum(out.values())]:
        out[m] += 1
    return out


def draw_series(bugs: list[str], files: dict[str, set], count: int, length: int, tag: str) -> list[list[str]]:
    """`count` lists of `length` different bugs. Every bug is used once before any is used again. Two bugs whose fixes touch the same
    source file are kept out of one series where that is possible: what a visit shows about one could help with the other."""
    if len(bugs) < length:
        raise SystemExit(f"{len(bugs)} hard bugs are too few for a series of {length}")
    out, waiting, sweep = [], [], 0
    for _ in range(count):
        mine: list[str] = []
        for strict in (True, False):
            i = 0
            while len(mine) < length:
                if i >= len(waiting):
                    if strict and len(waiting) >= 2 * len(bugs):
                        break                          # looked at every bug; accept a shared file rather than none
                    waiting += by_hash(bugs, f"{tag}:sweep{sweep}")
                    sweep += 1
                    continue
                t = waiting[i]
                if t in mine or (strict and any(files.get(t, set()) & files.get(m, set()) for m in mine)):
                    i += 1
                    continue
                mine.append(waiting.pop(i))
        out.append(mine)
    return out


def plan_q2(groups: dict[str, list[str]], files: dict[str, set], model: str, count: int = SERIES, length: int = LENGTH) -> tuple[list[dict], dict[int, str]]:
    """(rows, series -> machine). The four arms of a place are next to each other; position 1 of every series comes first."""
    n_of, rows, where, s = shares({m: len(b) for m, b in groups.items()}, count), [], {}, 0
    for m in sorted(groups):
        for bugs in draw_series(groups[m], files, n_of[m], length, f"q2:{m}"):
            s += 1
            where[s] = m
            for p, t in enumerate(by_hash(bugs, f"q2:order:{s}"), 1):
                rows += [{"task": t, "arm": a, "model": model, "repeat": s, "series": s, "position": p, "kind": "hard", "experiment": "watched-q2"}
                         for a in by_hash(W.Q2, f"q2:arms:{s}:{p}")]
    order = {s: i for i, s in enumerate(by_hash(where, "q2:series"))}
    return sorted(rows, key=lambda r: (r["position"], order[r["series"]])), where


def source_files(tasks) -> dict[str, set]:
    from trial.validate import latest
    out = {}
    for repo in sorted({repo_of(t) for t in tasks}):
        for tid, rec in latest(C.TASKS / f"{C.recipe_name(repo)}.tasks.jsonl").items():
            out[tid] = {f["path"] for f in rec["source_files"]}
    return out


def save(out: Path, rows: list[dict], machine_of, extra: dict) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    if (out / "full.queue.jsonl").exists():
        raise SystemExit(f"{out}/full.queue.jsonl exists; a queue is built once")
    text = "".join(json.dumps(r) + "\n" for r in rows)
    (out / "full.queue.jsonl").write_text(text)
    parts: dict[str, list[dict]] = {}
    for r in rows:
        parts.setdefault(machine_of(r), []).append(r)
    for m, rs in sorted(parts.items()):
        (out / f"{m}.queue.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rs))
    man = {"written": C.now(), "queue_sha256": hashlib.sha256(text.encode()).hexdigest(), "runs": len(rows),
           "runs_per_arm": dict(Counter(r["arm"] for r in rows)), "runs_per_machine": {m: len(r) for m, r in sorted(parts.items())},
           "bugs_used": len({r["task"] for r in rows}), "arm_sha256": {a: W.sha256_of(a) for a in sorted({r["arm"] for r in rows})}, **extra}
    (out / "manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return man


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("question", choices=["q1", "q2"])
    ap.add_argument("out", type=Path)
    ap.add_argument("--stage0", type=Path, nargs="+", required=True)
    ap.add_argument("--stage0-dir", type=Path, default=None)
    ap.add_argument("--stopped", default=None, help="stage 0 ended for good before it was complete; the reason is recorded")
    ap.add_argument("--assignments", type=Path, default=C.HERE / "assignments.json")
    ap.add_argument("--allow-made-up", action="store_true", help="for the tests only")
    o = ap.parse_args(argv)
    if not o.allow_made_up and (why := why_not_frozen()):
        raise SystemExit(f"refused: {why}. The plan is fixed before stage 0 is looked at")
    from trial.skill_versions import score as S
    stage0 = S.load_stage(o.stage0_dir or S.STAGES_DIR, 0)
    data = S.load_results(o.stage0, allow_made_up=o.allow_made_up)
    S.require_complete(data, stage0, o.stopped)
    bugs = S.sort_bugs(data, stage0)
    hard, easy = bugs["hard"], bugs["easy"]
    if len(hard) < MIN_HARD or len(bugs["false_done_bugs"]) < MIN_FALSE_DONE:
        print(f"NOT BUILT: the plan needs at least {MIN_HARD} hard bugs and {MIN_FALSE_DONE} bugs with a false done in stage 0, "
              "and stage 0 has fewer. With so few, neither question can be answered; publish that instead.")
        return 3
    home = json.loads(o.assignments.read_text())
    held = [t for t in hard + easy if C.split_of(repo_of(t)) != "development"]
    if held:
        raise SystemExit(f"held-back bugs in stage 0: {held[:3]}")
    extra = {"question": o.question, "model": stage0["model"], "hard_bugs": len(hard), "easy_bugs": len(easy), "stopped": o.stopped,
             "stage0_files": {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in o.stage0}, "made_up": o.allow_made_up}
    if o.question == "q1":
        rows = plan_q1(hard, easy, stage0["model"])
        man = save(o.out, rows, lambda r: home[r["task"]], extra)
    else:
        groups = group_machines(hard, home)
        rows, where = plan_q2(groups, source_files(hard), stage0["model"])
        extra["bugs_away_from_home"] = {m: sorted({r["task"] for r in rows if where[r["series"]] == m and home[r["task"]] != m}) for m in groups}
        man = save(o.out, rows, lambda r: where[r["series"]], extra)
    print(json.dumps({k: man[k] for k in ("runs", "runs_per_arm", "runs_per_machine", "bugs_used")}, indent=1))
    print("On each machine first: python -m trial.rebuild mN.queue.jsonl rebuilt.json   (builds only the graders it does not have)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
