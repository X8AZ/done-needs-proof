"""What the tool misses: draw, blind sheet, join and count for the packages without a 'result' mark.

    python3 rerun/unflagged.py draw  --run /path/to/scratch/full         # full/unflagged/sample.jsonl (holds the verdicts)
    python3 rerun/unflagged.py sheet --run /path/to/scratch/full --pages DIR --out sheet.txt    # no verdicts
    python3 rerun/unflagged.py join  --run /path/to/scratch/full         # sample + judgements -> full/unflagged/joined.jsonl
    python3 rerun/unflagged.py count [--get KEY]                          # every figure of the report
    python3 rerun/unflagged.py write | check                              # put the table into RESULTS.md, or compare it
    python3 rerun/unflagged.py person --sheet sheet.txt                   # 60 rows for a person to label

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


FITS = {"same": {"exact", "tolerance"}, "cosmetic": {"cosmetic", "small_drift", "tolerance"}, "omitted_import": {"cosmetic", "incomplete"},
        "page_gap": {"incomplete"}, "random": {"nondeterministic"}, "author_machine": {"environment", "nondeterministic"}, "rig": set()}


def outcome(label: str, grp: str) -> str:
    kind = grp.split("/")[-1]
    if label == "changed":
        return "miss"
    if label == "unsure":
        return "unsure"
    if kind == "unclassified":
        return "no_label_given"
    return "label_fits" if kind in FITS[label] else "wrong_label_no_harm"


def join(run: Path) -> dict:
    judged = {j["n"]: j for j in lines(OUT / "judgements.jsonl")}
    pop = population(lines(run / "results.jsonl"))
    rule = {r["id"]: r["rule"] for r in pop}
    dump(OUT / "joined.jsonl", [{**s, "rule": rule[s["id"]], **{k: v for k, v in judged[s["n"]].items() if k != "n"},
                                 "outcome": outcome(judged[s["n"]]["label"], s["group"])} for s in lines(OUT / "sample.jsonl")])
    exact = [r for r in pop if r["status"] == "exact"]
    strip = lambda t: [x.rstrip() for x in t.strip().split("\n")]  # noqa: E731
    same = sum(strip(r["expected"]) == strip(r["actual"]) for r in exact)
    by_rule = collections.Counter(r["rule"] for r in exact if strip(r["expected"]) != strip(r["actual"]))
    check = {"exact_rows": len(exact), "same_text": same, "other_by_rule": dict(by_rule)}
    (OUT / "exact_check.json").write_text(json.dumps(check, indent=1) + "\n", encoding="utf-8")
    return check


def effective(ws: list[float]) -> float:
    return sum(ws) ** 2 / sum(w * w for w in ws)


def interval(parts: list[tuple[float, float, float]], draws: int = 200_000) -> tuple[float, float]:
    """parts: (share, rate, effective rows) per group. Jeffreys per group, combined by random draws. In percent."""
    rng = random.Random(SEED)
    beta = rng.betavariate
    ab = [(s, n * p + 0.5, n * (1 - p) + 0.5) for s, p, n in parts]
    v = sorted(sum(s * beta(a, b) for s, a, b in ab) for _ in range(draws))
    return round(100 * v[int(draws * 0.025)], 1), round(100 * v[int(draws * 0.975)], 1)


def figures(only: str | None = None) -> dict[str, tuple[str, object]]:
    rows = lines(OUT / "joined.jsonl")
    size = {r["group"]: r["group_outputs"] for r in rows}
    F: dict = {}

    def add(key: str, text: str, make) -> None:
        if only in (None, key):
            F[key] = (text, make() if callable(make) else make)

    def parts(test, groups, chance: bool = True):
        total, out = sum(size[g] for g in groups), []
        for g in sorted(groups):
            rs = [r for r in rows if r["group"] == g]
            ws = [1 / r["chance"] if chance else 1.0 for r in rs]
            out.append((size[g] / total, sum(w for w, r in zip(ws, rs) if test(r)) / sum(ws), effective(ws)))
        return out

    def rate(ps) -> float:
        return round(100 * sum(s * p for s, p, _ in ps), 1)

    def ci(ps) -> str:
        return "{} to {}".format(*interval(ps))

    miss = lambda r: r["outcome"] == "miss"  # noqa: E731
    high = lambda r: miss(r) and r["weight_to_user"] == "high"  # noqa: E731
    own = lambda r: miss(r) and not r["inherited"]  # noqa: E731
    wrong = lambda r: r["outcome"] == "wrong_label_no_harm"  # noqa: E731
    allg, off = set(size), {g for g in size if g not in ("exact", "tolerance")}
    size_off = sum(size[g] for g in off)
    pk = collections.defaultdict(list)
    for r in rows:
        pk[r["package"]].append(r)

    def packages(test):
        ws = {p: 1 / rs[0]["package_chance"] for p, rs in pk.items()}
        return [(1.0, sum(w for p, w in ws.items() if any(map(test, pk[p]))) / sum(ws.values()), effective(list(ws.values())))]

    add("population", "Outputs that ran in the unmarked packages", sum(size.values()))
    add("read", "Outputs read", len(rows))
    add("packages_read", "Packages they come from", len(pk))
    add("misses", "Misses among the outputs read", sum(map(miss, rows)))
    add("misses_high", "- a wrong or missing result for somebody following the page", sum(map(high, rows)))
    add("misses_low", "- the answer changed, but little follows from it", sum(map(miss, rows)) - sum(map(high, rows)))
    add("misses_inherited", "- of all misses: the cause is an earlier step on the page", sum(map(miss, rows)) - sum(map(own, rows)))
    add("miss_pct", "Misses per output, weighted, %", lambda: rate(parts(miss, allg)))
    add("miss_ci", "- 95% interval", lambda: ci(parts(miss, allg)))
    add("miss_high_pct", "- only those of consequence, %", lambda: rate(parts(high, allg)))
    add("miss_own_pct", "- without the inherited ones, %", lambda: rate(parts(own, allg)))
    add("miss_group_pct", "- weighted by group size only, ignoring the limit of 3 per package, %", lambda: rate(parts(miss, allg, False)))
    add("miss_group_ci", "- 95% interval of that", lambda: ci(parts(miss, allg, False)))
    add("off_population", "Outputs of the unmarked packages that did not match", sum(size[g] for g in off))
    add("off_read", "- read", sum(r["group"] in off for r in rows))
    add("off_misses", "- misses among them", sum(miss(r) for r in rows if r["group"] in off))
    add("off_miss_pct", "- misses, weighted, %", lambda: rate(parts(miss, off)))
    add("off_miss_ci", "- 95% interval", lambda: ci(parts(miss, off)))
    add("off_miss_count", "- that is, outputs", lambda: round(size_off * rate(parts(miss, off)) / 100))
    add("off_miss_count_ci", "- 95% interval of that", lambda: "{} to {}".format(*(round(size_off * x / 100) for x in interval(parts(miss, off)))))
    add("off_miss_high_pct", "- only those of consequence, %", lambda: rate(parts(high, off)))
    add("off_miss_high_ci", "- 95% interval of that", lambda: ci(parts(high, off)))
    add("off_miss_group_pct", "- weighted by group size only, %", lambda: rate(parts(miss, off, False)))
    add("off_miss_group_ci", "- 95% interval of that", lambda: ci(parts(miss, off, False)))
    add("match_misses", "Misses among the outputs read that the tool called a match", sum(miss(r) for r in rows if r["group"] not in off))
    add("match_read", "- read", sum(r["group"] not in off for r in rows))
    add("package_misses", "Packages read in which one of the at most 3 outputs is a miss", sum(any(map(miss, rs)) for rs in pk.values()))
    add("package_pct", "- weighted, % of the unmarked packages (a lower bound)", lambda: rate(packages(miss)))
    add("package_ci", "- 95% interval", lambda: ci(packages(miss)))
    add("package_high", "- packages with a miss of consequence", sum(any(map(high, rs)) for rs in pk.values()))
    add("package_high_pct", "- weighted, %", lambda: rate(packages(high)))
    add("package_high_ci", "- 95% interval of that", lambda: ci(packages(high)))
    add("wrong_label", "Wrong label, no harm, among the outputs read", sum(map(wrong, rows)))
    add("wrong_label_pct", "- weighted, %", lambda: rate(parts(wrong, allg)))
    add("wrong_label_ci", "- 95% interval", lambda: ci(parts(wrong, allg)))
    add("no_label", "'Unclassified' and harmless, among the outputs read", sum(r["outcome"] == "no_label_given" for r in rows))
    add("unsure", "Outputs the reader could not settle", sum(r["outcome"] == "unsure" for r in rows))
    ex = json.loads((OUT / "exact_check.json").read_text(encoding="utf-8"))
    add("exact_same_text", f"Of the {ex['exact_rows']:,} outputs called exact, those a second program finds to be the same text", ex["same_text"])
    return F


def by_group_table() -> str:
    rows = lines(OUT / "joined.jsonl")
    out = ["| What the tool said | Outputs | Read | Misses | Wrong label, no harm |", "|---|---:|---:|---:|---:|"]
    for g, n in sorted({(r["group"], r["group_outputs"]) for r in rows}, key=lambda x: -x[1]):
        c = collections.Counter(r["outcome"] for r in rows if r["group"] == g)
        out.append(f"| {g.replace('/', ', ')} | {n:,} | {sum(c.values())} | {c['miss']} | {c['wrong_label_no_harm']} |")
    return "\n".join(out)


MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def for_a_person(sheet_text: str, n: int = 60) -> tuple[str, str]:
    """Rows of the blind sheet for a person: the rows as Markdown, and an empty answer list."""
    blocks = {int(b.split(" ", 1)[0]): b.split("\n", 1) for b in re.split(r"(?m)^##### (?=\d+  )", sheet_text) if b.strip()}
    take = sorted(random.Random(SEED).sample(sorted(blocks), n))
    out = []
    for k, i in enumerate(take, 1):
        head, body = blocks[i]
        body = "\n".join(clip(x, 260) for x in body.rstrip().split("\n")[:75])
        title = "  ".join(head.split("  ")[1:]).strip()
        out.append(f"## {k} of {n} (row {i}): {title}\n\n~~~~text\n{MAIL.sub('<e-mail>', body)}\n~~~~\n")
    return "\n".join(out), "row,label,note\n" + "".join(f"{i},,\n" for i in take)


def figure_table() -> str:
    def text(t: str) -> str:
        return "&nbsp;&nbsp;" + t[2:] if t.startswith("- ") else t
    body = [f"| {text(t)} | {f'{v:,}' if isinstance(v, int) else v} |" for t, v in figures().values()]
    return "\n".join(["| Figure | Value |", "|---|---:|", *body, "", by_group_table()])


def fill(text: str) -> str:
    a, b = "<!-- unflagged:start -->", "<!-- unflagged:end -->"
    head, rest = text.split(a)
    return f"{head}{a}\n{figure_table()}\n{b}{rest.split(b)[1]}"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("what", choices=["draw", "sheet", "join", "count", "person", "write", "check"])
    ap.add_argument("--sheet", type=Path)
    ap.add_argument("--get")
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
    elif a.what == "join":
        print(join(a.run))
    elif a.what == "person":
        rows, answers = for_a_person(a.sheet.read_text(encoding="utf-8"))
        d = OUT / "for_a_person"
        d.mkdir(exist_ok=True)
        (d / "rows.md").write_text(rows, encoding="utf-8")
        (d / "labels.csv").write_text(answers, encoding="utf-8")
    elif a.what in ("write", "check"):
        res = HERE / "RESULTS.md"
        old = res.read_text(encoding="utf-8")
        new = fill(old)
        if a.what == "write":
            res.write_text(new, encoding="utf-8")
        print("unflagged table written" if a.what == "write" else
              "RESULTS.md agrees with full/unflagged" if new == old else "RESULTS.md differs from full/unflagged")
    elif a.get:
        print(f"{a.get} = {figures(a.get)[a.get][1]}")
    else:
        for k, (t, v) in figures().items():
            print(f"{k:<20}{v!s:>14}  {t}")
        print(by_group_table())


if __name__ == "__main__":
    main()
