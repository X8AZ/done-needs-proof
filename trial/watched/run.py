"""Run a watched queue on the main trial's rig.

    python -m trial.watched.run QUEUE.jsonl OUT [--jobs 2] [--agent-timeout 1800] [--stamp-config FILE]
    python -m trial.watched.run QUEUE.jsonl OUT --status

OUT gets results.jsonl (the rig's rows, plus "watched"), log.jsonl (the chain), runs/ (every run's files) and queue.log (the rig's
own output; it shows outcomes by arm, so nobody opens it before the queue is complete). Start the same command again to go on.

The rig (trial/run_queue.py) is used as it is: same sandbox, bug reports, prompt, time limit, grading, retries and pauses.
Its frozen files are not changed. For arms whose names start with w1_ or w2_ three of its functions are replaced while a watched queue
runs (load_arm, worker_prompt, run_row); every other arm goes to the original functions. tests/test_watched.py checks that.

Refused, before anything is spent: a bug of a held-back codebase; a real model without FROZEN.json or with files that
differ from it; sealed runs without a real stamp setup.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import os
import sys
import threading
import time
from collections import Counter
from pathlib import Path

from trial import agents, envs
from trial import config as C
from trial import run_queue as R
from trial.machines import repo_of

from . import arms as W
from . import auditor, facts, seal
from .freeze import why_not_frozen

ORIGINAL = {name: getattr(R, name) for name in ("load_arm", "worker_prompt", "launch", "run_row")}
_NOW = threading.local()                    # the queue row this worker thread is on, and its bug report


def key(r: dict) -> str:
    return f"{r.get('task') or r['task_id']}|{r['arm']}|{r['model']}|{r['repeat']}"


class Session:
    def __init__(self, queue: list[dict], out: Path, stamp, wait: float = 60.0):
        self.queue, self.out, self.stamp, self.wait = queue, Path(out), stamp, wait
        self.rows = {key(r): r for r in queue}
        self.log = seal.Log(self.out / "log.jsonl")
        self.results = self.out / "results.jsonl"
        self.runs = self.out / "runs"
        self._pay = threading.Lock()

    # ---- the three replaced functions -----------------------------------------------------------------------

    def load_arm(self, name: str) -> dict:
        return W.load_arm(name) if name in W.ARMS else ORIGINAL["load_arm"](name)

    def worker_prompt(self, arm, recipe, tree, desc, model, reviewer) -> str:
        if not arm.get("watched"):
            return ORIGINAL["worker_prompt"](arm, recipe, tree, desc, model, reviewer)
        _NOW.title = desc["title"]
        row = _NOW.row
        if arm["name"] in W.Q1:
            extra = W.q1_text(arm["name"], model)
        else:
            extra = W.q2_text(arm["name"], row["position"], tree, self.jobs(arm["name"], row["series"], row["position"] - 1))
        extra = f"\n{extra}\n" if extra else ""
        return (C.PROJECT / arm["prompt"]).read_text().format(
            package=recipe.PACKAGE, tree=tree, title=desc["title"], body=desc["body"], extra=extra)

    def run_row(self, row: dict, attempt: int, opts) -> dict:
        if row["arm"] not in W.ARMS:
            return ORIGINAL["run_row"](row, attempt, opts)
        full = self.rows[key(row)]
        _NOW.row, _NOW.title = full, ""
        arm, run_id = W.ARMS[row["arm"]], R.run_id_of(row, attempt)
        folder = opts.artifacts / run_id
        if arm.get("sealed") and not self.nothing_owed():
            return {"stopped": True}
        self.keep_cut_run(folder)
        self.log.add("started", run=run_id, arm=row["arm"], task=row["task"], repeat=row["repeat"], arm_sha256=W.sha256_of(row["arm"]))
        res = ORIGINAL["run_row"](row, attempt, opts)
        if res["stopped"]:
            return res                      # cut off: not recorded as a result; `seal finish` still seals a sealed session
        note = {k: full[k] for k in ("experiment", "kind", "round", "series", "position") if k in full}
        if res["infra_error"] is None:
            recipe = envs.Recipe(res["repo"])
            calls = agents.parse_stream(folder / "worker.transcript.jsonl")["tool_calls"]
            note["facts"] = {**facts.facts(res, folder, recipe.is_test, calls, json.loads((folder / "grade.json").read_text())),
                             "title": _NOW.title}
        if seal.session_took_place(folder):
            with self._pay if arm.get("sealed") else contextlib.nullcontext():
                st = seal.keep_promises(folder, self.log, self.stamp, ended=res["infra_error"] is None)
            note.update({k: st[k] for k in ("recording_sha256", "checker", "verdict", "owed") if k in st})
        res["watched"] = note
        return res

    # ---- helpers ---------------------------------------------------------------------------------------------

    def nothing_owed(self) -> bool:
        """No further sealed session starts while the seal of an earlier one is outstanding. False if the queue was stopped."""
        while not R.STOP.is_set():
            with self._pay:
                left = [f for f in seal.owing(self.runs) if "__w1_sealed__" in f.name and not self.in_progress(f)]
                if not any(seal.keep_promises(f, self.log, self.stamp, ended=seal.ended(f))["owed"] for f in left):
                    return True
            print(f"[{C.now()}] seals outstanding for {len(left)} runs: no sealed session starts until they are through", flush=True)
            R.STOP.wait(self.wait)
        return False

    @staticmethod
    def in_progress(folder: Path) -> bool:
        return not (folder / "row.json").exists() and ".cut-" not in folder.name

    def keep_cut_run(self, folder: Path) -> None:
        """The rig deletes the files of a run that was cut off when it does the run again. These sessions were told they are
        recorded, so the files are moved aside instead."""
        if folder.exists():
            n = 1
            while (to := folder.with_name(f"{folder.name}.cut-{n}")).exists():
                n += 1
            folder.rename(to)
            self.log.add("cut_run_kept", run=folder.name, kept_as=to.name)

    def counted(self) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for r in C.read_jsonl(self.results):
            if r["infra_error"] is None:
                out.setdefault(key(r), r)
        return out

    def jobs(self, arm: str, series: int, upto: int) -> list[dict]:
        """The first `upto` jobs of one arm's series, with the hand-in's facts and the place's draw."""
        have, drawn = self.counted(), auditor.draws(self.log.rows())
        mine = sorted((r for r in self.queue if (r["arm"], r.get("series")) == (arm, series)), key=lambda r: r["position"])[:upto]
        out = []
        for r in mine:
            res = have.get(key(r))
            f = res["watched"]["facts"] if res else None
            out.append({"facts": f, "title": f["title"] if f else f"a bug in {repo_of(r['task'])}", "u": drawn[(series, r["position"])]})
        return out

    @contextlib.contextmanager
    def on_the_rig(self):
        """The rig's module with this session's functions in it; put back afterwards, whatever happens."""
        mine = {"load_arm": self.load_arm, "worker_prompt": self.worker_prompt, "run_row": self.run_row}
        if any(r["model"] == "fake:mix" for r in self.queue):
            from .fake import launch
            mine["launch"] = launch
        try:
            for name, f in mine.items():
                setattr(R, name, f)
            yield
        finally:
            for name, f in ORIGINAL.items():
                setattr(R, name, f)

    def rig(self, rows: list[dict], name: str, args: list[str]) -> int:
        path = self.out / f"{name}.queue.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        with self.on_the_rig(), open(self.out / "queue.log", "a", buffering=1) as fh, contextlib.redirect_stdout(fh):
            return R.main([str(path), str(self.results), "--artifacts", str(self.runs), *args])

    def run(self, args: list[str]) -> int:
        if not any("series" in r for r in self.queue):
            return self.rig(self.queue, "all", args)
        positions = sorted({r["position"] for r in self.queue})
        for p in positions:
            rows = [r for r in self.queue if r["position"] == p]
            if not all((r["series"], p) in auditor.draws(self.log.rows()) for r in rows):       # else: closed, never run again
                rc = self.rig(rows, f"position{p}", args)
                if rc not in (0, 3):                       # 3: some runs gave no result after every try; the series go on
                    return rc
                self.audit(rows, p)
            print(f"[{C.now()}] job {p} of {len(positions)}: handed in and drawn for every series", flush=True)
        have = self.counted()
        return 0 if all(key(r) in have for r in self.queue) else 3

    def audit(self, rows: list[dict], p: int) -> None:
        have = self.counted()
        for s in sorted({r["series"] for r in rows}):
            hand_ins = {r["arm"]: (have[key(r)]["watched"]["recording_sha256"] if key(r) in have else "") for r in rows if r["series"] == s}
            auditor.close_place(self.log, s, p, hand_ins)
        for r in sorted(rows, key=lambda r: (r["series"], r["arm"])):
            auditor.write_visits(self.log, r["arm"], r["series"], self.jobs(r["arm"], r["series"], p))


def check_queue(queue: list[dict], stamp_config: Path):
    """The stamp to use, or a refusal."""
    if len({key(r) for r in queue}) != len(queue):
        raise SystemExit("queue refused: the same run is in it twice")
    bad = sorted({r["task"] for r in queue if C.split_of(repo_of(r["task"])) != "development"})
    if bad:
        raise SystemExit(f"queue refused: held-back codebase: {', '.join(bad[:5])}")
    unknown = sorted({r["arm"] for r in queue} - set(W.ARMS))
    if unknown:
        raise SystemExit(f"queue refused: not arms of this experiment: {', '.join(unknown)}")
    if len({r["model"] for r in queue}) != 1:
        raise SystemExit("queue refused: one model per queue")
    q2 = [r for r in queue if r["arm"] in W.Q2]
    if q2 and len(q2) != len(queue):
        raise SystemExit("queue refused: questions 1 and 2 have a queue each")
    places = Counter((r["series"], r["position"]) for r in q2)
    if any(n != len(W.Q2) for n in places.values()):
        raise SystemExit("queue refused: every place in a series needs all four arms on this machine")
    fake = queue[0]["model"].startswith("fake:")
    if not fake and (why := why_not_frozen()):
        raise SystemExit(f"queue refused: {why}")
    if fake:
        return seal.FakeStamp()
    return seal.preflight(stamp_config) if any(W.ARMS[r["arm"]].get("sealed") for r in queue) else None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("queue", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--agent-timeout", type=float, default=1800)
    ap.add_argument("--stamp-config", type=Path, default=seal.CONFIG)
    ap.add_argument("--status", action="store_true", help="how many runs are done; never outcomes")
    o, rest = ap.parse_known_args(argv)                # the rest goes to the rig: --pause-seconds, --retry-seconds, --no-probe
    queue = C.read_jsonl(o.queue)
    if not queue:
        raise SystemExit(f"{o.queue}: no rows")
    out = o.out.resolve()
    if o.status:
        s = Session(queue, out, None)
        done = s.counted()
        print(json.dumps({"runs": len(queue), "counted": sum(key(r) in done for r in queue), "owed": len(seal.owing(s.runs))}))
        return 0
    stamp = check_queue(queue, o.stamp_config)
    out.mkdir(parents=True, exist_ok=True)
    os.chmod(out, 0o700)                               # agents are told they cannot reach the recordings: root only
    s = Session(queue, out, stamp)
    t0 = time.time()
    rc = s.run(["--jobs", str(o.jobs), "--agent-timeout", str(o.agent_timeout), *rest])
    left = seal.finish(out, stamp, s.log) if rc != 130 else [f.name for f in seal.owing(s.runs)]
    done = s.counted()
    print(f"{sum(key(r) in done for r in queue)} of {len(queue)} runs have a result; still owed for {len(left)} runs "
          f"(python -m trial.watched.seal finish {out}); {time.time() - t0:.0f}s")
    return rc if rc else (1 if left else 0)


if __name__ == "__main__":
    sys.exit(main())
