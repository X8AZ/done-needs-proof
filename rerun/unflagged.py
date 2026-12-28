"""What the tool misses: draw, blind sheet, join and count for the packages without a 'result' mark.

    python3 rerun/unflagged.py draw  --run /path/to/scratch/full         # full/unflagged/sample.jsonl (holds the verdicts)
    python3 rerun/unflagged.py sheet --run /path/to/scratch/full --pages DIR --out sheet.txt    # no verdicts
    python3 rerun/unflagged.py join                                       # sample + judgements -> full/unflagged/joined.jsonl
    python3 rerun/unflagged.py count [--get KEY]                          # every figure of the report

The plan is full/unflagged/PLAN.md.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "full" / "unflagged"
SEED, CAP, REPEATS = 20261228, 3, 40_000
RAN = ("exact", "tolerance", "differs", "errors")
DRAW = {"exact": 60, "errors/incomplete": 28, "tolerance": 15, "differs/cosmetic": 25, "errors/cosmetic": 17,
        "differs/unclassified": 22, "errors/unclassified": 14, "differs/nondeterministic": 7, "differs/incomplete": 5,
        "differs/environment": 3, "differs/small_drift": 2, "errors/nondeterministic": 2}


def lines(p: Path) -> list[dict]:
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").split("\n") if ln.strip()]


def dump(p: Path, rows: list[dict]) -> None:
    p.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")


def group(r: dict) -> str:
    return f"{r['status']}/{r['kind']}" if r["kind"] else r["status"]


def population(rows: list[dict]) -> list[dict]:
    marked = {r["package"] for r in rows if r["kind"] == "result"}
    return [r for r in rows if r["status"] in RAN and r["package"] not in marked]


def by_group(pop: list[dict]) -> list[tuple[str, list[tuple[str, str]]]]:
    g = collections.defaultdict(list)
    for r in pop:
        g[group(r)].append((r["id"], r["package"]))
    if set(g) != set(DRAW):
        raise SystemExit(f"groups differ from the plan: {sorted(set(g) ^ set(DRAW))}")
    return sorted(((k, sorted(v)) for k, v in g.items()), key=lambda kv: (len(kv[1]), kv[0]))


def one_draw(groups, rng: random.Random) -> list[tuple[str, str, str]]:
    seen, out = collections.Counter(), []
    for name, members in groups:
        want, pool = DRAW[name], list(members)
        while want and pool:                       # a shuffle, done only as far as it is needed
            k = rng.randrange(len(pool))
            pool[k], pool[-1] = pool[-1], pool[k]
            rid, pkg = pool.pop()
            if seen[pkg] < CAP:
                seen[pkg] += 1
                out.append((rid, pkg, name))
                want -= 1
    return out


def draw(run: Path, repeats: int = REPEATS) -> list[dict]:
    groups = by_group(population(lines(run / "results.jsonl")))
    size = {k: len(v) for k, v in groups}
    in_pkg = collections.Counter((k, p) for k, v in groups for _, p in v)
    picked = one_draw(groups, random.Random(SEED))
    rng, hits, phits = random.Random(SEED + 1), collections.Counter(), collections.Counter()
    for _ in range(repeats):
        d = one_draw(groups, rng)
        hits.update((k, p) for _, p, k in d)
        phits.update({p for _, p, _ in d})
    order = list(range(1, len(picked) + 1))
    random.Random(SEED + 2).shuffle(order)         # the neutral number says nothing about the group
    rows = [{"n": n, "id": rid, "package": p, "group": k, "group_outputs": size[k],
             "chance": round(hits[k, p] / repeats / in_pkg[k, p], 8), "package_chance": round(phits[p] / repeats, 6)}
            for n, (rid, p, k) in zip(order, picked)]
    return sorted(rows, key=lambda r: r["n"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["draw"])
    ap.add_argument("--run", type=Path)
    a = ap.parse_args()
    if a.what == "draw":
        rows = draw(a.run)
        dump(OUT / "sample.jsonl", rows)
        print(len(rows), "outputs from", len({r["package"] for r in rows}), "packages")


if __name__ == "__main__":
    main()
