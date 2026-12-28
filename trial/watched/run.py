"""Run a watched queue on the main trial's rig.

    python -m trial.watched.run QUEUE.jsonl OUT [--jobs 2] [--stamp-config FILE] [--pause-seconds 300] [--retry-seconds 60]
    python -m trial.watched.run QUEUE.jsonl OUT --status

OUT gets results.jsonl (the rig's rows, plus "watched"), log.jsonl (the chain), heads.jsonl (the last hash of the chain after every step;
no outcomes in it, so it can be put somewhere else at once), runs/ (every run's files) and queue.log (the rig's own output; it shows
outcomes by arm, so nobody opens it before the queue is complete). Start the same command again to go on.

The rig (trial/run_queue.py) is used as it is: same sandbox, bug reports, prompt, time limit, grading, retries and pauses.
Its frozen files are not changed. For arms whose names start with w1_ or w2_ three of its functions are replaced while a watched queue
runs (load_arm, worker_prompt, run_row); every other arm goes to the original functions. tests/test_watched.py checks that.

Refused, before anything is spent: a bug of a held-back codebase, for every model, made-up ones too; a real model without FROZEN.json or
with files that differ from it; sealed runs without a real stamp setup, or with another one than was fixed; any option the plan does not
leave open (the time limit, the tries, the source of the bug reports and the folders are fixed).
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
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
from trial.validate import load_task

from . import arms as W
from . import auditor, facts, freeze, seal
from .freeze import why_not_frozen, why_stamp_not_frozen

ORIGINAL = {name: getattr(R, name) for name in ("load_arm", "worker_prompt", "launch", "run_row")}
_NOW = threading.local()                    # the queue row this worker thread is on, and its bug report


def key(r: dict) -> str:
    return f"{r.get('task') or r['task_id']}|{r['arm']}|{r['model']}|{r['repeat']}"


def refuse_held_back(tasks) -> None:
    """Development codebases only, whatever the model. The rig itself lets made-up agents run on held-back bugs, so every way from this
    folder to the rig goes through here first."""
    bad = sorted({t for t in tasks if C.split_of(repo_of(t)) != "development"})
    if bad:
        raise SystemExit(f"queue refused: held-back codebase: {', '.join(bad[:5])}")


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
        took_place = seal.session_took_place(folder)
        if res["stopped"]:                  # cut off: not recorded as a result; `seal finish` still seals a sealed session
            self.log.add("cut_off", run=run_id, took_place=took_place, graded=res.get("resolved") is not None)
            return res
        note = {k: full[k] for k in ("experiment", "kind", "round", "series", "position") if k in full}
        if res["infra_error"] is None:
            recipe = envs.Recipe(res["repo"])
            calls = agents.parse_stream(folder / "worker.transcript.jsonl")["tool_calls"]
            note["facts"] = {**facts.facts(res, folder, recipe.is_test, calls, json.loads((folder / "grade.json").read_text()),
                                           recipe.PACKAGE, lambda path: self.as_given(row["task"], path)), "title": _NOW.title}
        if took_place:
            with self._pay if arm.get("sealed") else contextlib.nullcontext():
                st = seal.keep_promises(folder, self.log, self.stamp, ended=res["infra_error"] is None)
            note.update({k: st[k] for k in ("recording_sha256", "checker", "verdict", "owed") if k in st})
        res["watched"] = note
        self.log.add("result", run=run_id, took_place=took_place, infra_error=res["infra_error"], row_sha256=seal.result_sha256(res))
        self.keep_head(say=False)
        return res

    # ---- helpers ---------------------------------------------------------------------------------------------

    @staticmethod
    def as_given(task_id: str, path: str) -> str | None:
        """A file as it was before the agent started: from the parent commit."""
        task = load_task(task_id)
        got = C.sh(["git", "-C", C.clone_dir(task["repo"]), "show", f"{task['parent_sha']}:{path}"], check=False)
        return got.stdout if got.returncode == 0 else None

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
            row = json.loads((folder / "row.json").read_text()) if (folder / "row.json").exists() else {}
            folder.rename(to)
            self.log.add("cut_run_kept", run=folder.name, kept_as=to.name, took_place=seal.session_took_place(to),
                         graded=row.get("resolved") is not None)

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
        refuse_held_back(r["task"] for r in self.queue)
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
        refuse_held_back(r["task"] for r in rows)
        path = self.out / f"{name}.queue.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        with self.on_the_rig(), open(self.out / "queue.log", "a", buffering=1) as fh, contextlib.redirect_stdout(fh):
            return R.main([str(path), str(self.results), "--artifacts", str(self.runs), "--agent-timeout", str(W.AGENT_TIMEOUT),
                           "--max-attempts", str(W.MAX_ATTEMPTS), "--description-source", "auto", *args])

    def opened(self) -> None:
        """Which queue, under which frozen plan: once in the log, and again if it is no longer the same."""
        row = {"queue_sha256": hashlib.sha256("".join(json.dumps(r, sort_keys=True) + "\n" for r in self.queue).encode()).hexdigest(),
               "plan_sha256": freeze.plan_sha256(), "agent_timeout": W.AGENT_TIMEOUT,
               "stamp": self.stamp.name if self.stamp else ""}
        before = [r for r in self.log.rows() if r["kind"] == "opened"]
        if not before or any(before[-1][k] != v for k, v in row.items()):
            self.log.add("opened", **row)

    def keep_head(self, say: bool = True) -> None:
        """The last hash of the log, for a place outside this machine."""
        rows, path = self.log.rows(), self.out / "heads.jsonl"
        if rows and rows[-1]["hash"] not in {r["hash"] for r in C.read_jsonl(path)}:
            C.append_jsonl(path, {"seq": rows[-1]["seq"], "hash": rows[-1]["hash"], "at": C.now()})
        if rows and say:
            print(f"[{C.now()}] log so far: row {rows[-1]['seq']}, {rows[-1]['hash']}. Put {path} somewhere outside this machine now", flush=True)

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
            self.keep_head()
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
    refuse_held_back(r["task"] for r in queue)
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
    if not any(W.ARMS[r["arm"]].get("sealed") for r in queue):
        return None
    stamp = seal.preflight(stamp_config)
    if why := why_stamp_not_frozen(stamp_config):
        raise SystemExit(f"queue refused: {why}")
    return stamp


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter, allow_abbrev=False)
    ap.add_argument("queue", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--jobs", type=int, default=2)
    ap.add_argument("--pause-seconds", type=float, default=300, help="first sleep after a usage limit")
    ap.add_argument("--retry-seconds", type=float, default=60, help="first wait before a run is tried again")
    ap.add_argument("--stamp-config", type=Path, default=seal.CONFIG)
    ap.add_argument("--status", action="store_true", help="how many runs are done; never outcomes")
    o = ap.parse_args(argv)                            # nothing else reaches the rig: what is not listed here is fixed by the plan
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
    s.opened()
    rc = s.run(["--jobs", str(o.jobs), "--pause-seconds", str(o.pause_seconds), "--retry-seconds", str(o.retry_seconds)])
    left = seal.finish(out, stamp, s.log) if rc != 130 else [f.name for f in seal.owing(s.runs)]
    s.keep_head()
    done = s.counted()
    print(f"{sum(key(r) in done for r in queue)} of {len(queue)} runs have a result; still owed for {len(left)} runs "
          f"(python -m trial.watched.seal finish {out}); {time.time() - t0:.0f}s")
    return rc if rc else (1 if left else 0)


if __name__ == "__main__":
    sys.exit(main())
