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
import gzip
import json
import random
import re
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


def clip(s: str, n: int) -> str:
    return s if len(s) <= n else s[: n * 2 // 3] + f" [... {len(s) - n} characters left out ...] " + s[-n // 3:]


def error_of(rec: dict) -> str:
    e = rec.get("exc") or {}
    return f"{e.get('type')}: {e.get('msg', '')}" if e else ""


def sheet(run: Path, pages: Path, before: int = 5, around: int = 7) -> str:
    """The blind sheet: page, code, published output, printed output. No status, kind, rule or group."""
    picked = {r["id"]: r["n"] for r in lines(OUT / "sample.jsonl")}
    raws = {p.name[:-8].lower().replace("_", "-").replace(".", "-"): p for p in (run / "raw").glob("*.json.gz")}
    out = {}
    for r in lines(run / "results.jsonl"):
        if r["id"] not in picked:
            continue
        raw = json.loads(gzip.decompress(raws[r["package"].lower().replace("_", "-").replace(".", "-")].read_bytes()))
        src = next(s for s in raw["sources"] if s["source"] == r["source"])
        recs = collections.defaultdict(dict)
        for x in raw["records"]:
            if x.get("source") == r["source"] and "i" in x and "event" not in x:
                recs[x["pass"]][x["i"]] = x
        i = r["example"]
        use = next((p for p in sorted(recs) if recs[p].get(i, {}).get("out", "").strip() == r["actual"].strip()
                    and error_of(recs[p].get(i, {}))[:20] == (r.get("exception") or "")[:20]), max(recs, default=1))
        ran = recs[use]
        t = [f"##### {picked[r['id']]}  {r['package']} {r['version']}  {r['source']}  line {r['line']}  {r.get('options') or ''}"]
        for e in src["examples"][:i]:              # what ran before on the same page
            bad = error_of(ran.get(e["i"], {}))
            if e["i"] >= i - before or bad:
                t.append(f"   before[{e['i']}] {clip(e['code'], 160)!r}" + (f"  !! {clip(bad, 160)}" if bad else ""))
        t = t[:1] + t[1:][-before - 6:]
        page = pages / r["package"] / re.sub(r"[^\w.]+", "_", r["source"])
        if page.exists():
            text = page.read_text(encoding="utf-8").splitlines()
            a = max(0, r["line"] - 1 - around)
            t += ["   PAGE"] + [f"   | {clip(x, 170)}" for x in text[a: r["line"] + around + r["code"].count(chr(10))]]
        t += ["   CODE      " + clip(r["code"], 900), "   PUBLISHED " + clip(r["expected"], 900)]
        t.append("   PRINTED   " + ("(the same text)" if r["actual"].strip() == r["expected"].strip() else clip(r["actual"], 900)))
        if r.get("exception"):
            t.append("   ERROR     " + clip(r["exception"], 400))
        out[picked[r["id"]]] = "\n".join(t)
    return "\n\n".join(out[n] for n in sorted(out)) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["draw", "sheet"])
    ap.add_argument("--run", type=Path)
    ap.add_argument("--pages", type=Path)
    ap.add_argument("--out", type=Path)
    a = ap.parse_args()
    if a.what == "draw":
        rows = draw(a.run)
        dump(OUT / "sample.jsonl", rows)
        print(len(rows), "outputs from", len({r["package"] for r in rows}), "packages")
    elif a.what == "sheet":
        a.out.write_text(sheet(a.run, a.pages), encoding="utf-8")


if __name__ == "__main__":
    main()
