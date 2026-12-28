#!/usr/bin/env python3
"""Count every figure of RESULTS.md again from the committed data (audit/data/ and audit/validation/).

    python3 audit/recount.py headline      # the raw counts behind the headline, one line each (seconds)
    python3 audit/recount.py corrected     # headline rates corrected for the sorting's measured errors
    python3 audit/recount.py tables        # every table of RESULTS.md, as Markdown
    python3 audit/recount.py check         # compare those tables with the ones in RESULTS.md; exit 1 on any difference
    python3 audit/recount.py quotes        # needs the network: fetch each file quoted in RESULTS.md at its commit, check its git hash
                                           # against files.tsv and look for the quote in it

The raw counts are made here from the tables, not taken from report.py. The correction and its intervals are report.py's
(class Correction); `publish.py unpack` followed by report.py gives the long report.
"""
import argparse, collections, json, math, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [HERE, os.path.join(HERE, "validation")]
import publish  # noqa: E402
from report import Correction, wilson  # noqa: E402

RULES = publish.RULES
STRONG = ["b", "c", "d", "e", "f"]
NAMES = {"a": "A. Mentions tests", "a_cmd": "A_CMD. Gives a test command", "b": "B. Run the tests before calling it done",
         "c": "C. Show what was run, or claim no pass without running", "d": "D. Do not weaken or skip tests",
         "e": "E. A reviewer other than the author", "f": "F. Check against known or independent values",
         "any": "At least one of B to F"}
GROUPS = ["research", "general"]


def pct(k, n):
    lo, hi = wilson(k, n)
    return f"{100 * k / n:.1f}% ({100 * lo:.1f}-{100 * hi:.1f})"


def table(head, rows):
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(map(str, r)) + " |" for r in rows])


class Data:
    def __init__(self):
        self.repos, self.texts = publish.load()
        for t in self.texts:
            for k in ("final", "kw"):
                t[k]["any"] = int(any(t[k][x] for x in STRONG))
            t["final_from"]["any"] = "model" if t["model"] else "kw"
        self.exist, self.have = [], []
        for r in self.repos:
            if r["status"] in ("files", "no_files") and not r["same_commit_as"]:
                self.exist.append(r)
                r["counted"] = [f for f in r["files"] if f["kind"] in publish.COUNTED]
                if r["counted"]:
                    self.have.append(r)
                    r["texts"] = list({f["text"]["text_sha"]: f["text"] for f in r["counted"]}.values())
                    r["yes"] = {x: any(t["final"][x] for t in r["texts"]) for x in RULES + ["any"]}
        with open(os.path.join(HERE, "data", "shared_template.tsv"), encoding="utf-8") as fh:
            self.template = {l.split("\t")[0].lower() for l in list(fh)[1:]}
        self._corr = {}

    def without_template(self, rows):
        return [r for r in rows if r["repo"].lower() not in self.template]

    def group(self, rows, g):
        return [r for r in rows if g in (r["group"], "all")]

    def distinct(self, g):
        return list({t["text_sha"]: t for r in self.group(self.have, g) for t in r["texts"]}.values())

    def correction(self, weights="weight_to_full_lists"):
        if weights not in self._corr:
            with open(os.path.join(HERE, "validation", "second_read", "accuracy.json"), encoding="utf-8") as fh:
                acc = json.load(fh)
            C = Correction(acc, weights)
            # One more question, scored the same way: at least one of B to F. It gets its own random draws, so that the draws for the
            # seven rules, and with them the intervals, stay exactly those of report.py.
            for c in acc["classifiers"].values():
                c["rules"] = {}
            for name in acc["classifiers"]:
                acc["classifiers"][name]["rules"]["any"] = {"cells": {w: cells_any(name, w) for w in ("weight", "weight_to_full_lists")}}
            extra = Correction(acc, weights, seed=2)
            C.shares.update(extra.shares); C.draws.update(extra.draws)
            self._corr[weights] = C
        return self._corr[weights]

    def corrected_repos(self, rows, rule, weights="weight_to_full_lists"):
        c = self.correction(weights)
        return c.repositories([[c.cell(t, rule) for t in r["texts"]] for r in rows])


def second_read():
    """The 319 files both scored and settled: sample row, settled labels, keyword answer, Haiku's answer."""
    import classifier_accuracy as ca
    truth = {r["id"]: r["labels"] for r in ca.load("settled.jsonl")}
    ans = {n: {r["id"]: r["labels"] for r in ca.load(f"answers_{n}.jsonl")} for n in ("keywords", "haiku", "sonnet")}
    return [(s, truth[s["id"]], {n: ans[n][s["id"]] for n in ans}) for s in ca.load("sample.jsonl") if s["id"] not in ca.LEFT_OUT]


def cells_any(name, w):
    from classifier_accuracy import cell_table
    has = lambda L: int(any(L[x] for x in STRONG))
    return cell_table([{"truth": {"any": has(t)}, "said": {"any": has(a[name])}, "kw": {"any": has(a["keywords"])}, w: s[w]}
                       for s, t, a in second_read()], "any", w)


def both(c):
    return f"{c['pct_lo_model']:.1f} / {c['pct_hi_model']:.1f} ({c['lo']:.1f}-{c['hi']:.1f})"


def headline(D):
    print("repositories listed", len(D.repos), " exist, counted once", len(D.exist), " with an instruction file", len(D.have))
    for g in GROUPS:
        h, e = D.group(D.have, g), D.group(D.exist, g)
        print(f"{g}: {len(h)} of {len(e)} have a file ({100 * len(h) / len(e):.1f}%)")
        for x in RULES + ["any"]:
            k = sum(r["yes"][x] for r in h)
            print(f"{g} {x}: {k} of {len(h)} ({100 * k / len(h):.1f}%)")
        k = sum(all(r["yes"][x] for x in STRONG) for r in h)
        print(f"{g} all of b to f: {k} of {len(h)} ({100 * k / len(h):.1f}%)")
    print("distinct texts", len(D.distinct("all")))
    S = [s for s, _, _ in second_read()]
    per = collections.Counter(s["repo"].lower() for s in S)
    print(f"second read: {len(S)} texts scored, {sum(v for v in per.values() if v > 1)} of them share a repository with another; "
          f"{sum('ai-native' in s['groups'] for s in S)} are from repositories on the list of agent tools, as are "
          f"{sum('l' in r['flags'] for r in D.have)} of the {len(D.have)} repositories with a file")


def corrected(D):
    for g in GROUPS:
        h = D.group(D.have, g)
        for x in RULES + ["any"]:
            c = D.corrected_repos(h, x)
            print(f"{g} {x}: together {c['pct_lo_model']:.1f} independent {c['pct_hi_model']:.1f} interval {c['lo']:.1f} to {c['hi']:.1f}")


def tables(D):
    T = {}
    n = lambda rows, f: sum(1 for r in rows if f(r))
    cols = {g: D.group(D.repos, g) for g in GROUPS + ["all"]}
    rows = [["Listed"] + [f"{len(v):,}" for v in cols.values()]]
    for name, f in [("Gone or private", lambda r: r["status"] == "not_found"), ("Empty, or not readable", lambda r: r["status"] in ("empty", "error")),
                    ("Second name of one already counted", lambda r: r["same_commit_as"] and r["status"] in ("files", "no_files"))]:
        rows.append([name] + [f"{n(v, f):,}" for v in cols.values()])
    rows.append(["**Read, each counted once**"] + [f"{len(D.group(D.exist, g)):,}" for g in cols])
    rows.append(["Only skill or command files (not counted below)"] + [f"{n(D.group(D.exist, g), lambda r: r['files'] and not r['counted']):,}" for g in cols])
    rows.append(["**With at least one instruction file**"] + [f"{len(D.group(D.have, g)):,}" for g in cols])
    rows.append(["Share with a file"] + [pct(len(D.group(D.have, g)), len(D.group(D.exist, g))) for g in cols])
    H3 = [D.group(D.have, g) for g in cols]
    rows.append(["Repositories with exactly one distinct text"] + [f"{sum(len(r['texts']) == 1 for r in h):,}" for h in H3])
    rows.append(["Instruction files counted"] + [f"{sum(len(r['counted']) for r in h):,}" for h in H3])
    rows.append(["Distinct texts (one can be in both groups)"] + [f"{len(D.distinct(g)):,}" for g in cols])
    T["coverage"] = table(["", "Research", "General", "Both"], rows)

    H = {g: D.group(D.have, g) for g in GROUPS}
    rows = []
    for x in RULES + ["any"]:
        r = [NAMES[x]]
        for g in GROUPS:
            r += [pct(sum(q["yes"][x] for q in H[g]), len(H[g])), both(D.corrected_repos(H[g], x))]
        rows.append(r)
    T["main"] = table(["Percent of repositories with a file", f"Research, as sorted (n={len(H['research']):,})", "Research, corrected",
                       f"General, as sorted (n={len(H['general']):,})", "General, corrected"], rows)

    rows = []
    for name, f in [("one", lambda k: k == 1), ("2 to 9", lambda k: 2 <= k <= 9), ("10 or more", lambda k: k >= 10)]:
        h = [r for r in D.have if f(len(r["texts"]))]
        c = D.corrected_repos(h, "b")
        rows.append([name, f"{len(h):,}", f"{100 * sum(r['yes']['b'] for r in h) / len(h):.1f}", f"{c['pct_lo_model']:.1f}", f"{c['pct_hi_model']:.1f}"])
    T["two_values"] = table(["Distinct texts in the repository", "Repositories", "B, as sorted", "B, misses together", "B, misses independent"], rows)

    rows, C = [], D.correction()
    X = {g: D.distinct(g) for g in GROUPS}
    for x in RULES + ["any"]:
        r = [NAMES[x]]
        for g in GROUPS:
            c = C.texts([C.cell(t, x) for t in X[g]])
            r += [pct(sum(t["final"][x] for t in X[g]), len(X[g])), f"{c['pct_lo_model']:.1f} ({c['lo']:.1f}-{c['hi']:.1f})"]
        rows.append(r)
    T["texts"] = table(["Percent of distinct texts", f"Research, as sorted (n={len(X['research']):,})", "Research, corrected",
                        f"General, as sorted (n={len(X['general']):,})", "General, corrected"], rows)

    rows = []
    for x in RULES + ["any"]:
        rows.append([NAMES[x]] + [both(D.corrected_repos(H[g], x, w)) for g in GROUPS for w in ("weight_to_full_lists", "weight")])
    T["weights"] = table(["Corrected percent of repositories", "Research, weights used", "Research, other weights", "General, weights used", "General, other weights"], rows)

    # who is in each group: adoption and as-sorted rates by registry
    fam = lambda *f: lambda r: set(f) & set(r["registries"])
    cuts = [("All research", "research", lambda r: True),
            ("Research without PyPI packages filed under artificial intelligence only", "research", lambda r: "a" not in r["flags"]),
            ("PyPI packages filed under artificial intelligence only", "research", lambda r: "a" in r["flags"]),
            ("JOSS (published), rOpenSci, pyOpenSci", "research", fam("joss", "ropensci", "pyopensci")),
            ("Bioconductor, Bioconda", "research", fam("bioconductor", "bioconda")),
            ("Research on CRAN or R-universe", "research", fam("cran", "cran-archived", "r-universe")),
            ("Research in the Julia registry", "research", fam("julia")),
            ("All general", "general", lambda r: True),
            ("General: popular projects (stars, downloads)", "general", fam("stars", "npm", "pypi-top", "crates", "packagist", "hex", "pub", "rubygems")),
            ("General: other conda-forge, R and Julia packages", "general",
             lambda r: not set(r["registries"]) & {"stars", "npm", "pypi-top", "crates", "packagist", "hex", "pub", "rubygems"}),
            ("Research, also on the list of agent-tool repositories", "research", lambda r: "l" in r["flags"]),
            ("General, also on the list of agent-tool repositories", "general", lambda r: "l" in r["flags"])]
    rows = []
    for name, g, f in cuts:
        e, h = [r for r in D.group(D.exist, g) if f(r)], [r for r in H[g] if f(r)]
        rows.append([name, f"{len(e):,}", f"{len(h):,} ({100 * len(h) / len(e):.1f}%)"] + [f"{100 * sum(q['yes'][x] for q in h) / len(h):.1f}" for x in STRONG + ["any"]])
    T["parts"] = table(["Part (a repository can be in several)", "Read", "With a file", "B", "C", "D", "E", "F", "Any of B to F"], rows)

    rows = []                                              # one owner with many repositories counts as much as an owner with one
    for g in GROUPS:
        own = collections.defaultdict(list)
        for r in H[g]:
            own[r["repo"].split("/")[0].lower()].append(r)
        rows.append([g.capitalize() + ", each repository once", f"{len(H[g]):,}"] + [f"{100 * sum(r['yes'][x] for r in H[g]) / len(H[g]):.1f}" for x in STRONG + ["any"]])
        rows.append([g.capitalize() + ", each owner once", f"{len(own):,}"]
                    + [f"{100 * sum(sum(r['yes'][x] for r in v) / len(v) for v in own.values()) / len(own):.1f}" for x in STRONG + ["any"]])
    T["owners"] = table(["As sorted", "Counted", "B", "C", "D", "E", "F", "Any of B to F"], rows)

    rows = []                                              # one template carried by many repositories of one community
    julia = [r for r in H["research"] if "julia" in r["registries"]]
    for name, h in [("Research", H["research"]), ("Research, without the shared template", D.without_template(H["research"])),
                    ("Research in the Julia registry", julia), ("The same, without the shared template", D.without_template(julia)),
                    ("General (none has the template)", D.without_template(H["general"]))]:
        rows.append([name, f"{len(h):,}"] + [f"{100 * sum(r['yes'][x] for r in h) / len(h):.1f}" for x in STRONG + ["any"]]
                    + [sum(all(r["yes"][x] for x in STRONG) for r in h)])
    T["template"] = table(["As sorted", "With a file", "B", "C", "D", "E", "F", "Any of B to F", "All five (count)"], rows)

    with open(os.path.join(HERE, "data", "group_label_check.tsv"), encoding="utf-8") as fh:
        c = collections.Counter(tuple(l.rstrip("\n").split("\t")[i] for i in (0, 1, 3)) for l in list(fh)[1:])
    T["groups"] = table(["List", "Put in group", "Checked", "Right", "Unclear", "Wrong"],
                        [[a, b, sum(c[a, b, v] for v in ("right", "unclear", "wrong"))] + [c[a, b, v] for v in ("right", "unclear", "wrong")]
                         for a, b in sorted({k[:2] for k in c})])

    # how right the sorting is, on the second read
    S = second_read()
    by = {"a": "keywords", "a_cmd": "keywords"}
    has = lambda L, x: any(L[y] for y in STRONG) if x == "any" else L[x]
    rows = []
    for x in RULES + ["any"]:
        w = by.get(x, "haiku")
        c = collections.Counter((int(has(t, x)), int(has(a[w], x))) for _, t, a in S)
        W = collections.Counter()
        for s, t, a in S:
            W[int(has(t, x)), int(has(a[w], x))] += s["weight_to_full_lists"]
        rows.append([NAMES[x], "keywords" if w == "keywords" else "model", f"{c[1, 1]} of {c[1, 1] + c[1, 0]}", f"{c[0, 1]} of {c[1, 1] + c[0, 1]}",
                     f"{100 * W[1, 1] / (W[1, 1] + W[1, 0]):.0f}%", f"{100 * W[1, 1] / (W[1, 1] + W[0, 1]):.0f}%"])
    T["sorting"] = table(["Question", "Sorted by", "True cases found", "Wrong among its yes answers", "Found, weighted", "Right among yes, weighted"], rows)
    rows = []
    for x in STRONG:
        r = [NAMES[x]]
        for g in GROUPS:
            c = collections.Counter((t[x], a["haiku"][x]) for s, t, a in S if publish.group_of(s["groups"]) == g)
            r += [f"{c[1, 1]} of {c[1, 1] + c[1, 0]}", f"{c[0, 1]} of {c[1, 1] + c[0, 1]}"]
        rows.append(r)
    T["sorting_by_group"] = table(["Question", "Research: found", "Research: wrong yes", "General: found", "General: wrong yes"], rows)

    import reader_agreement as ra
    with open(os.path.join(HERE, "validation", "second_read", "readers.jsonl"), encoding="utf-8") as fh:
        R = [json.loads(l) for l in fh]
    rows = []
    for x in RULES:
        c = ra.cells(R, x)
        rows.append([NAMES[x], c[0], c[1] + c[2], c[3], f"{100 * (c[0] + c[3]) / sum(c):.1f}%", f"{ra.kappa(c):.2f}"])
    T["readers"] = table(["Question", "Both yes", "Only one yes", "Both no", "Agree", "Cohen's kappa"], rows)
    return T


def difference(D, x, keep=lambda rows: rows):
    """Corrected research rate minus corrected general rate, both ends, with a 95% interval: the sorting's error is shared by both
    groups (same draws), the chance error of each group is its own."""
    import random
    C, rng, out = D.correction(), random.Random(7), []
    sig = {}
    for g in GROUPS:
        sig[g] = collections.Counter(tuple(sorted(collections.Counter(c for c in (C.cell(t, x) for t in r["texts"]) if c).items())) for r in keep(D.group(D.have, g)))
    size = {g: sum(sig[g].values()) for g in GROUPS}
    lo = lambda v, s: max((v[k] for k, _ in s), default=0)
    hi = lambda v, s: 1 - math.prod((1 - v[k]) ** j for k, j in s)
    for model in (lo, hi):
        rate = lambda v, g: sum(m * model(v, s) for s, m in sig[g].items()) / size[g]
        point = rate(C.shares, "research") - rate(C.shares, "general")
        ds = []
        for i in range(len(C.noise)):
            v = {k: d[i] for k, d in C.draws.items()}
            p = {g: rate(v, g) for g in GROUPS}
            ds.append(sum(sgn * (p[g] + rng.gauss(0, 1) * math.sqrt(p[g] * (1 - p[g]) / size[g])) for g, sgn in (("research", 1), ("general", -1))))
        ds.sort()
        out.append((100 * point, 100 * ds[int(.025 * len(ds))], 100 * ds[int(.975 * len(ds))]))
    return out


def differences_table(D):
    f = lambda t: f"{t[0]:+.1f} ({t[1]:+.1f} to {t[2]:+.1f})"
    return table(["Research minus general, points", "Misses go together", "Misses independent", "Together, without the template", "Independent, without the template"],
                 [[NAMES[x]] + [f(t) for t in difference(D, x) + difference(D, x, D.without_template)] for x in STRONG + ["any"]])


def quotes(D):
    """Each example in RESULTS.md is a block quote followed by a link to file and commit."""
    import hashlib, urllib.request
    with open(os.path.join(HERE, "RESULTS.md"), encoding="utf-8") as fh:
        found = re.findall(r"((?:^>.*\n)+)\n?\[[^\]]*\]\(https://github\.com/([^/]+/[^/]+)/blob/([0-9a-f]{40})/([^)#]+)#L\d+\)", fh.read(), re.M)
    known = {(r["repo"].lower(), r["commit"], f["path"]): f["blob"] for r in D.repos for f in r["files"]}
    flat, bad = lambda t: re.sub(r"\s+", " ", t).strip(), 0
    for q, repo, commit, path in found:
        with urllib.request.urlopen(f"https://raw.githubusercontent.com/{repo}/{commit}/{path}", timeout=60) as fh:
            raw = fh.read()
        same = hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() == known.get((repo.lower(), commit, path))
        there = flat(re.sub(r"^> ?", "", q, flags=re.M)) in flat(raw.decode("utf-8"))
        bad += not (same and there)
        print(f"{repo} {path}: file is the one counted: {'yes' if same else 'NO'}; quote is in it: {'yes' if there else 'NO'}")
    print(f"{len(found) - bad} of {len(found)} quotes check out")
    sys.exit(1 if bad or not found else 0)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("what", choices=["headline", "corrected", "tables", "check", "quotes"])
    a = ap.parse_args()
    D = Data()
    if a.what == "headline":
        return headline(D)
    if a.what == "corrected":
        return corrected(D)
    if a.what == "quotes":
        return quotes(D)
    T = tables(D)
    T["differences"] = differences_table(D)
    if a.what == "tables":
        for k, v in T.items():
            print(f"<!-- recount:{k} -->\n{v}\n<!-- /recount -->\n")
        return
    with open(os.path.join(HERE, "RESULTS.md"), encoding="utf-8") as fh:
        found = dict(re.findall(r"<!-- recount:(\w+) -->\n(.*?)\n<!-- /recount -->", fh.read(), re.S))
    bad = [k for k in T if found.get(k) != T[k]] + [k for k in found if k not in T]
    print(f"{len(T) - len([k for k in bad if k in T])} of {len(T)} tables in RESULTS.md match the data" + (f"; different: {', '.join(bad)}" if bad else ""))
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
