"""Build the run_queue.py queue for one stage of the skill search, by PLAN.md's rules, from the results so far.

    python trial/skill_versions/make_stage.py 0                              # sort the bugs: off and on, repeat 1
    python trial/skill_versions/make_stage.py 1|2|3 --results FILE [FILE..]  # needs the stage before it complete
    python trial/skill_versions/make_stage.py freeze --results FILE [FILE..] # writes WINNER_FROZEN.json; then commit it
    python trial/skill_versions/make_stage.py final --results FILE [FILE..]  # refused until both freeze files exist
                                 [--dir trial/skill_versions/stages] [--stopped REASON] [--replace]

Writes stage<N>.queue.jsonl and stage<N>.manifest.json. The same inputs give the same bytes; nothing depends on the
clock, and no person picks a bug. An existing queue is never changed silently.

Order. All arms of a bug are next to each other, in hash order, so at any row the arms differ by at most one run each.
Bugs are in hash order. Hard and easy bugs are spread evenly through the queue, and every hard bug is run once before
any is run again, so a queue stopped early is a small version of the whole one.

Repeats are numbered 100 x stage + k (stage 3: 301, 302, 303), so no two stages, and no run of the main trial, share a
run id. The final uses 1, 2, 3 as the main trial does: it is the main trial's own held-back queue with the frozen
winner put next to each off/on pair. Take the winner's rows out and the main trial's planned queue is left, row for row.

If the search fell back to claude-haiku-5-5, the final is a queue of its own: off, on and the winner on that model, three
times on every held-back bug (repeats 401 to 403). The main trial's queue then stays as make_queue.py writes it.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1]))
sys.path.insert(0, str(HERE))
import score as S  # noqa: E402
from trial import analyze as A, config as C, make_queue as M  # noqa: E402

CANDIDATES = ["v_minimal", "v_reproduce-first", "v_adversary", "v_spec-first", "v_evidence-paste", "v_honest-handover",
              "v_uncertainty", "v_generalise", "v_existing-tests"]
CONTROLS = {1: [S.PLAIN, S.V01], 2: [S.PLAIN, S.V01], 3: [S.PLAIN, S.V01, S.OFF]}
LEFT_OUT = {"hgrecco__pint-c810b9fbfc", "lmfit__uncertainties-19865cc0e8"}        # the writers read agents' work on these
HARD_CAP, EASY_PER_STAGE = 60, 20
HARD_SWEEPS = {1: 1, 2: 2, 3: 3}
SALT = C.SPLIT_SALT + "skill-search:"
FALLBACK_MODEL = "claude-haiku-5-5"


def rank(tag: str, name: str) -> str:
    return hashlib.sha256(f"{SALT}{tag}:{name}".encode()).hexdigest()


def by_hash(items, tag: str) -> list[str]:
    return sorted(items, key=lambda x: rank(tag, x))


# ---- the order of runs (pure functions) --------------------------------------------------------------------

def stage0_rows(tasks, model: str) -> list[dict]:
    """The main trial's development phase A for these bugs, in its order: `off` and `on`, repeat 1."""
    return [r for t in M.ordered(tasks, "A") for r in M.pair(t, model, 1, "A")]


def stage_rows(stage: int, hard: list, easy: list, arms: list, model: str) -> list[dict]:
    """Hard bugs HARD_SWEEPS[stage] times, easy bugs once, each as one block holding every arm."""
    sweeps, blocks = HARD_SWEEPS[stage], []
    for k in range(sweeps):
        for i, t in enumerate(by_hash(hard, f"stage{stage}:hard:{k + 1}")):
            blocks.append(((k + (i + .5) / len(hard)) / sweeps, "hard", t, k + 1))
    for i, t in enumerate(by_hash(easy, f"stage{stage}:easy")):
        blocks.append(((i + .5) / len(easy), "easy", t, 1))
    rows = []
    for _, kind, t, k in sorted(blocks):
        for arm in by_hash(arms, f"stage{stage}:arms:{t}:{k}"):
            rows.append({"task": t, "arm": arm, "model": model, "repeat": 100 * stage + k, "kind": kind})
    return rows


def final_rows(tasks, winner: str, secondary_n: int) -> list[dict]:
    """The main trial's held-back queue, with the winner put in a hash-chosen place beside each primary off/on pair."""
    planned, out, i = M.plan_rows(tasks, secondary_n), [], 0
    while i < len(planned):
        row = planned[i]
        if row["phase"] == "B":
            out.append(row)
            i += 1
            continue
        block = planned[i:i + 2]
        assert len({(r["task"], r["repeat"]) for r in block}) == 1 and {r["arm"] for r in block} == set(M.ARMS)
        block.insert(int(rank(f"final:{row['phase']}", row["task"]), 16) % 3, {**row, "arm": winner})
        out += block
        i += 2
    return [{**r, "kind": "all"} for r in out]


def fallback_final_rows(tasks, winner: str, model: str) -> list[dict]:
    """The three arms on the fallback model, in the bug order of the main trial's phases A, C and D."""
    rows = []
    for k, phase in enumerate("ACD", 1):
        for t in M.ordered(tasks, phase):
            block = M.pair(t, model, 400 + k, phase)
            block.insert(int(rank(f"final:{phase}", t), 16) % 3, {**block[0], "arm": winner})
            rows += [{**r, "kind": "all"} for r in block]
    return rows


# ---- guards ------------------------------------------------------------------------------------------------

def refuse_held_back(tasks: dict) -> None:
    """tasks: {task id: codebase}. Stages 0 to 3 are for development codebases only."""
    bad = sorted(t for t, repo in tasks.items() if C.split_of(repo) != "development" or
                 any(t.startswith(r.replace("/", "__") + "-") for r in C.held_back()))
    if bad:
        raise SystemExit(f"refused: held-back codebase in a search stage: {', '.join(bad[:5])}")


def sha256(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def arm_facts(names) -> tuple[dict, dict]:
    """({arm: rig hash}, {arm: words in its file}); refuses an arm whose text differs from arm_hashes.json."""
    from trial import run_queue as R
    fixed, hashes, words = json.loads((HERE / "arm_hashes.json").read_text()), {}, {}
    for n in names:
        arm = R.load_arm(n)
        hashes[n] = arm["sha256"]
        words[n] = len((C.PROJECT / arm["skill"]["file"]).read_text().split()) if arm.get("skill") else 0
        if n.startswith("v_") and fixed.get(n) != arm["sha256"]:
            raise SystemExit(f"refused: the text of {n} is not the one fixed in arm_hashes.json")
    return hashes, words


def winner_files(winner: str) -> dict:
    """What a freeze pins: the winner's skill file and the rig's hash over everything the arm gives an agent."""
    from trial import run_queue as R
    arm = R.load_arm(winner)
    return {"winner": winner, "skill_file": arm["skill"]["file"],
            "skill_file_sha256": sha256(C.PROJECT / arm["skill"]["file"]), "arm_sha256": arm["sha256"]}


def uncommitted(paths, root: Path = C.PROJECT) -> list[str]:
    """Those of `paths` that are not in the last commit exactly as they are on disk."""
    out = []
    for p in map(str, paths):
        tracked = subprocess.run(["git", "-C", root, "ls-files", "--error-unmatch", p], capture_output=True).returncode == 0
        if not tracked or subprocess.run(["git", "-C", root, "diff", "--quiet", "HEAD", "--", p]).returncode:
            out.append(p)
    return out


def check_frozen(path: Path) -> dict:
    """The freeze file, if it names a winner whose files are still the frozen ones and all of it is committed."""
    if not C.plan_frozen():
        raise SystemExit(f"refused: {C.FROZEN_MARKER.name} does not exist")
    if not path.exists():
        raise SystemExit(f"refused: {path} does not exist, so no winner is frozen and the held-back codebases stay closed")
    frozen = json.loads(path.read_text())
    if not frozen.get("winner"):
        raise SystemExit(f"refused: {path.name} records that no version won. The held-back run then has two arms: "
                         "python -m trial.make_queue OUT --plan --split held_back")
    if not frozen.get("model"):
        raise SystemExit(f"refused: {path.name} does not say which model the search used")
    if not frozen.get("skill_file_sha256"):
        raise SystemExit(f"refused: {path.name} gives no hash of the winner's file")
    now = winner_files(frozen["winner"])
    changed = [k for k in now if frozen.get(k) != now[k]]
    if changed:
        raise SystemExit(f"refused: the winner on disk is not the frozen one ({', '.join(changed)} differ)")
    loose = uncommitted([path, C.PROJECT / now["skill_file"], C.HERE / "arms" / f"{now['winner']}.toml"])
    if loose:
        raise SystemExit(f"refused: not committed as it is on disk: {', '.join(loose)}")
    return frozen


def held_back_already_run(frozen: dict, folder: Path = C.RESULTS) -> list[str]:
    """Published results files with a held-back run that the final would repeat. The three arms are run once and together:
    on the main model any held-back run counts, on the fallback model (a queue of its own) only runs of the winner."""
    own = frozen["model"] != M.PRIMARY_MODEL
    return [str(p) for p in sorted([*folder.rglob("*.jsonl"), *folder.rglob("*.jsonl.gz")]) if any(
        r.get("split") == "held_back" and not str(r.get("model")).startswith("fake:")
        and (not own or r.get("arm") == frozen["winner"]) for r in A.read_jsonl(p))]


# ---- building ----------------------------------------------------------------------------------------------

def eligible(split: str) -> tuple[dict, list]:
    """({task: codebase}, left out) by the main trial's own rules, less leaked bugs and the two smoke-test bugs."""
    tasks, left_out = M.eligible([r for r in C.split_order() if C.split_of(r) == split], "auto",
                                 {M.PRIMARY_MODEL, *M.SECONDARY_MODELS})
    leaked = A.load_leaked(C.TASKS / "leak_audit.jsonl")
    out = {}
    for t, rec in tasks.items():
        if t in LEFT_OUT or t in leaked:
            left_out.append((t, "smoke-test bug the writers saw" if t in LEFT_OUT else "leak audit"))
        else:
            out[t] = rec["repo"]
    return out, left_out


def build(stage: int, folder: Path, data, *, stopped=None) -> tuple[list[dict], dict]:
    """(queue rows, manifest) for stage 1, 2 or 3."""
    before = S.load_stage(folder, stage - 1)
    if stage == 1:
        S.require_complete(data, before, stopped)
        s = S.sort_bugs(data, before)
        if not s["gate_passed"]:
            raise SystemExit(f"refused: only {len(s['false_done_bugs'])} bugs had a false done in stage 0; the gate is "
                             f"{S.GATE_FALSE_DONE_BUGS}. See PLAN.md section 4.")
        hard, easy_all = by_hash(s["hard"], "hard-cap")[:HARD_CAP], by_hash(s["easy"], "easy-sample")
        easy, alive = easy_all[:EASY_PER_STAGE], list(CANDIDATES)
        man = {"bugs": {"hard": len(s["hard"]), "easy": len(s["easy"])}, "hard": hard, "easy_all": easy_all,
               "codebases": before["codebases"], "bugs_without_a_stage0_result": s["without_result"]}
    else:
        d = S.decide(folder, stage - 1, data, stopped)
        alive = d["keep"]
        if not alive:
            raise SystemExit(f"stage {stage} is not built: no version passed stage {stage - 1}. The search ends without a winner.")
        man = {k: before[k] for k in ("bugs", "hard", "easy_all", "codebases")}
        man |= {"dropped_before_this_stage": d["dropped"]}
        hard, easy_all = man["hard"], man["easy_all"]
        easy = easy_all[EASY_PER_STAGE:2 * EASY_PER_STAGE] if stage == 2 else easy_all
    refuse_held_back({t: man["codebases"][t] for t in [*hard, *easy]})
    arms = [*alive, *CONTROLS[stage]]
    hashes, words = arm_facts(arms)
    if any(before["arm_sha256"].get(a, h) != h for a, h in hashes.items()):
        raise SystemExit("refused: an arm's text changed since the stage before")
    rows = stage_rows(stage, hard, easy, arms, before["model"])
    return rows, {"stage": stage, "model": before["model"], "candidates": alive, "controls": CONTROLS[stage],
                  "arms": arms, "arm_sha256": hashes, "words": words, "easy": easy, **man,
                  "deviations": [f"stage {stage - 1} was stopped early: {stopped}"] if stopped else []}


def build_final(folder: Path, data, tasks: dict, frozen: dict, secondary_n: int, *, stopped=None) -> tuple[list[dict], dict]:
    """The caller has passed check_frozen(). Also checks that the frozen winner is the one stage 3 chose."""
    d = S.decide(folder, 3, data, stopped)
    if d["pick"] != frozen["winner"]:
        raise SystemExit(f"refused: stage 3 chose {d['pick']}, but {frozen['winner']} is frozen")
    model = d["_stage"]["model"]
    if model != frozen.get("model") or model not in (M.PRIMARY_MODEL, FALLBACK_MODEL):
        raise SystemExit(f"refused: the search used {model}, but {frozen.get('model')} is frozen")
    wrong = [t for t, repo in tasks.items() if C.split_of(repo) != "held_back"]
    if wrong or not tasks:
        raise SystemExit(f"refused: the final needs held-back bugs only, got {wrong[:5] or 'none'}")
    used = M.held_back_sample(tasks)                # the main trial's rule when more bugs are usable than it was sized for
    beyond, tasks = sorted(set(tasks) - set(used)), {t: tasks[t] for t in sorted(used)}
    winner = frozen["winner"]
    hashes, words = arm_facts(["off", "on", winner])
    rows = final_rows(tasks, winner, secondary_n) if model == M.PRIMARY_MODEL else fallback_final_rows(tasks, winner, model)
    return rows, {
        "stage": "final", "model": model, "candidates": [winner], "controls": ["on", "off"], "arms": ["off", "on", winner],
        "arm_sha256": hashes, "words": words, "codebases": tasks, "frozen": frozen, "beyond_the_held_back_sample": beyond,
        "deviations": [f"stage 3 was stopped early: {stopped}"] if stopped else []}


def save(folder: Path, stage, rows: list[dict], man: dict, *, data=None, replace=False) -> Path:
    path, text = S.queue_path(folder, stage), "".join(json.dumps(r) + "\n" for r in rows)
    if path.exists() and path.read_text() != text:
        later = [s for s in ("0", "1", "2", "3", "final") if s > str(stage) and S.queue_path(folder, s).exists()]
        started = stage == "final" or (data is not None and stage != 0 and any(S.key(r) in data.cells for r in A.read_jsonl(path)))
        if later or started or not replace:
            raise SystemExit(f"refused: {path} exists and differs" + (
                "; it may already have been run, or a later stage was built on it" if later or started else "; --replace overwrites it"))
    man = {**man, "queue_sha256": hashlib.sha256(text.encode()).hexdigest(), "runs": len(rows),
           "runs_per_arm": dict(Counter(f"{r['arm']} / {r['model']}" for r in rows)),
           "bugs_in_queue": len({r["task"] for r in rows}), "order_rule": f'sha256("{SALT}<tag>:<id>"); see make_stage.py'}
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.with_name(f"stage{stage}.manifest.json").write_text(json.dumps(man, indent=1) + "\n")
    return path


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stage", choices=["0", "1", "2", "3", "freeze", "final"])
    ap.add_argument("--results", type=Path, nargs="+", default=[])
    ap.add_argument("--dir", type=Path, default=S.STAGES_DIR)
    ap.add_argument("--model", default=M.PRIMARY_MODEL, choices=[M.PRIMARY_MODEL, FALLBACK_MODEL],
                    help="stage 0 only: the worker model of the whole search")
    ap.add_argument("--stopped", metavar="REASON", help="decide on an incomplete stage; recorded as a deviation")
    ap.add_argument("--replace", action="store_true", help="overwrite a queue that differs, if none of its runs exist (never the final)")
    o = ap.parse_args(argv)
    if o.stage != "0" and not o.results:
        ap.error("--results is needed for every stage but 0")
    frozen = check_frozen(C.WINNER_FILE) if o.stage == "final" else None         # before anything held back is looked at
    data = S.load_results(o.results, leaked=A.load_leaked(C.TASKS / "leak_audit.jsonl")) if o.results else None

    if o.stage == "freeze":
        d = S.decide(o.dir, 3, data, o.stopped)
        facts = winner_files(d["pick"]) if d["pick"] else {"winner": None}
        text = json.dumps({**facts, "model": d["_stage"]["model"], "why": d["why"], "stage3_queue_sha256": d["_stage"]["queue_sha256"],
                           "results_sha256": {p.name: sha256(p) for p in o.results}, "stopped_early": o.stopped}, indent=1) + "\n"
        if C.WINNER_FILE.exists() and C.WINNER_FILE.read_text() != text:
            raise SystemExit(f"refused: {C.WINNER_FILE} already exists and says something else")
        C.WINNER_FILE.write_text(text)
        print(f"{C.WINNER_FILE}: {text}Commit it now.")
        return 0

    if o.stage == "0":
        tasks, left_out = eligible("development")
        refuse_held_back(tasks)
        hashes, _ = arm_facts(["off", "on"])
        rows = stage0_rows(tasks, o.model)
        man = {"stage": 0, "model": o.model, "arms": ["off", "on"], "arm_sha256": hashes, "codebases": dict(sorted(tasks.items())),
               "left_out": sorted(map(list, left_out)), "left_out_without_a_fair_report_per_codebase": M.reports_missing(left_out)}
    elif o.stage == "final":
        used = held_back_already_run(frozen)
        if used:
            raise SystemExit(f"refused: held-back runs already exist in {', '.join(used)}; the three arms are run once, together")
        tasks, left_out = eligible("held_back")
        rows, man = build_final(o.dir, data, tasks, frozen, M.SECONDARY_N["held_back"], stopped=o.stopped)
        man["left_out"] = sorted(map(list, left_out))
        man["left_out_without_a_fair_report_per_codebase"] = M.reports_missing(left_out)
    else:
        rows, man = build(int(o.stage), o.dir, data, stopped=o.stopped)
    if not rows:
        raise SystemExit("refused: no usable bug (validated, with a usable bug report). Left out: "
                         f"{dict(Counter(why for _, why in man.get('left_out', [])))}")
    path = save(o.dir, int(o.stage) if o.stage != "final" else "final", rows, man, data=data, replace=o.replace)
    print(f"{len(rows)} runs on {len({r['task'] for r in rows})} bugs -> {path}")
    for arm, n in Counter(f"{r['arm']} / {r['model']}" for r in rows).items():
        print(f"  {arm}: {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
