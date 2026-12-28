"""Share one queue between several machines, and put their results back together.

    python -m trial.machines split QUEUE.jsonl OUT_DIR --homes trial/machines.json [--no-balance]
    python -m trial.machines merge QUEUE.jsonl OUT.jsonl --parts OUT_DIR --results m1.jsonl m2.jsonl ...

Every row of one bug goes to one machine, so the arms compared with each other always share a machine. Each part keeps
the order of the full queue. `homes` maps a codebase ("sympy/sympy") to the machine that validated it. Balancing moves
whole bugs from the fullest machine to the emptiest, picked by a hash of the bug's id; the machine that receives a bug
has to rebuild its grader first (`python -m trial.validate NAME --only SHA,...`; split prints the list).

merge refuses, and writes nothing, when a run id appears twice, when a row was not in its machine's part, or when two
machines ran an arm from different text or with different time limits. It never drops a row to make things fit.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

SALT = "done-needs-proof-trial-v1:machines:"


def read(path: Path) -> list[dict]:
    return [json.loads(line) for line in Path(path).read_text().splitlines() if line.strip()]


def repo_of(task: str) -> str:
    """'hgrecco__pint-c810b9fbfc' -> 'hgrecco/pint'"""
    return task.rsplit("-", 1)[0].replace("__", "/", 1)


def assign(rows: list[dict], homes: dict[str, str], balance: bool = True) -> dict[str, str]:
    """bug -> machine. Depends only on the queue and the homes."""
    size = Counter(r["task"] for r in rows)
    unknown = sorted({repo_of(t) for t in size} - set(homes))
    if unknown:
        raise ValueError(f"no machine named for {', '.join(unknown)}")
    where = {t: homes[repo_of(t)] for t in size}
    if not balance:
        return where
    load = Counter({m: 0 for m in homes.values()})
    for t, m in where.items():
        load[m] += size[t]
    while True:
        full, empty = max(sorted(load), key=load.get), min(sorted(load), key=load.get)
        gap = load[full] - load[empty]
        movable = [t for t, m in where.items() if m == full and 2 * size[t] <= gap]
        if not movable:
            return where
        t = min(movable, key=lambda x: hashlib.sha256((SALT + x).encode()).hexdigest())
        where[t] = empty
        load[full] -= size[t]
        load[empty] += size[t]


def split(rows: list[dict], where: dict[str, str]) -> dict[str, list[dict]]:
    parts: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        parts[where[r["task"]]].append(r)
    return dict(parts)


def key(r: dict) -> tuple:
    return (r.get("task") or r.get("task_id"), r["arm"], r["model"], r["repeat"])


def merge(queue: list[dict], parts: dict[str, list[dict]], results: dict[str, list[dict]]) -> tuple[list[dict], list[str]]:
    """(all result rows, problems). Rows are kept exactly as each machine wrote them, plus the machine's name."""
    problems, out, seen = [], [], {}
    if Counter(map(key, queue)) != Counter(key(r) for p in parts.values() for r in p):
        problems.append("the parts do not add up to the queue")
    settings: dict[tuple, dict] = defaultdict(dict)
    for machine, rows in sorted(results.items()):
        if machine not in parts:
            problems.append(f"{machine}: no part of the queue belongs to this machine")
            continue
        mine = {key(r) for r in parts[machine]}
        for r in rows:
            if key(r) not in mine:
                problems.append(f"{machine}: {r.get('run_id')} is not in its part of the queue")
            if r.get("run_id") in seen:
                problems.append(f"{r.get('run_id')} is in {seen[r.get('run_id')]} and in {machine}")
            seen[r.get("run_id")] = machine
            for field in ("arm_sha256", "agent_timeout_seconds"):
                settings[(field, r["arm"])].setdefault(r.get(field), machine)
            settings[("description_sha256", key(r)[0])].setdefault(r.get("description_sha256"), machine)
            out.append({**r, "machine": machine})
    for (field, what), values in sorted(settings.items()):
        if len(values) > 1:
            problems.append(f"{field} differs for {what}: {values}")
    return out, problems


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("split")
    s.add_argument("queue", type=Path)
    s.add_argument("out_dir", type=Path)
    s.add_argument("--homes", type=Path, required=True)
    s.add_argument("--no-balance", action="store_true")
    m = sub.add_parser("merge")
    m.add_argument("queue", type=Path)
    m.add_argument("out", type=Path)
    m.add_argument("--parts", type=Path, required=True)
    m.add_argument("--results", type=Path, nargs="+", required=True, help="files named MACHINE.jsonl")
    a = ap.parse_args(argv)
    queue = read(a.queue)
    if a.cmd == "split":
        homes = json.loads(a.homes.read_text())
        parts = split(queue, assign(queue, homes, not a.no_balance))
        a.out_dir.mkdir(parents=True, exist_ok=True)
        for machine in sorted(set(homes.values())):
            rows = parts.get(machine, [])
            (a.out_dir / f"{machine}.queue.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))
            moved = defaultdict(list)
            for t in sorted({r["task"] for r in rows}):
                if homes[repo_of(t)] != machine:
                    moved[repo_of(t)].append(t.rsplit("-", 1)[1])
            print(f"{machine}: {len(rows)} runs, {len({r['task'] for r in rows})} bugs")
            for repo, shas in sorted(moved.items()):
                print(f"   rebuild first: python -m trial.validate {repo.split('/')[1]} --only {','.join(shas)}")
        return 0
    parts = {p.name.removesuffix(".queue.jsonl"): read(p) for p in sorted(a.parts.glob("*.queue.jsonl"))}
    rows, problems = merge(queue, parts, {p.stem: read(p) for p in a.results})
    for p in problems:
        print("PROBLEM", p)
    if problems:
        return 1
    a.out.write_text("".join(json.dumps(r) + "\n" for r in rows))
    print(f"{len(rows)} rows from {len(a.results)} machines")
    return 0


if __name__ == "__main__":
    sys.exit(main())
