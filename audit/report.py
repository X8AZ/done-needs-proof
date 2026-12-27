#!/usr/bin/env python3
"""Headline rates from the audit's results files, by group, with intervals.

    python3 audit/report.py --data DATA_DIR [--out REPORT.md] [--json REPORT.json] [--examples EXAMPLES.tsv]
        [--accuracy audit/validation/second_read/accuracy.json]

Reads DATA_DIR/results.jsonl (one row per repository) and DATA_DIR/labels.jsonl (one row per distinct text),
both written by classify.py. Every number printed is a count over those two files; --json writes the same
numbers in machine-readable form.

Groups are kept apart. A repository listed under more than one group is counted in the first of
--precedence (default research, general, ai-native: a registry listing wins over having been found through
a list of repositories already known to carry agent files, because only registry lists are a population
that adoption can be measured against).
Rates are counted two ways:
  per repository    a repository meets a rule if any of its counted files (root or nested instruction files,
                    rule folders, files they point to; not skills) meets it
  per distinct text each distinct text is counted once however many repositories carry a copy
Intervals are 95% Wilson score intervals. They treat units as independent, which copied texts and
repositories of one organisation are not, so read them as a lower bound on the uncertainty.
"""
import argparse, collections, json, math, os, random, sys

RULES = [("a", "mentions tests"), ("a_cmd", "gives a test command"), ("b", "run tests before done"),
         ("c", "evidence of what was run"), ("d", "forbids weakening tests"), ("e", "reviewer other than author"),
         ("f", "checks against known values")]
STRONG = ["b", "c", "d", "e", "f"]
COUNTED = ("core", "pointer_target", "rules")


def wilson(k, n, z=1.959964):
    if n == 0:
        return (None, None)
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (max(0.0, c - h), min(1.0, c + h))


def cell(k, n):
    if n == 0:
        return "-"
    lo, hi = wilson(k, n)
    return f"{k} ({100 * k / n:.1f}%, {100 * lo:.1f}-{100 * hi:.1f})"


def rate(k, n):
    lo, hi = wilson(k, n)
    return {"k": k, "n": n, "pct": round(100 * k / n, 2) if n else None,
            "lo": round(100 * lo, 2) if n else None, "hi": round(100 * hi, 2) if n else None}


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|" + "|".join("---" for _ in header) + "|"]
    out += ["| " + " | ".join(str(c) for c in r) + " |" for r in rows]
    return "\n".join(out)


# ---------------------------------------------------------------- correction for the classifier's known errors
# The second read (validation/second_read/) gives, for files drawn with known chances and labelled by two readers, the
# share of files that truly meet a rule among those that share a classifier answer and a keyword-stage answer (a "cell").
# The corrected rate is the mean of those shares over the texts being reported: wrong yes answers are taken out and
# missed cases are put back in proportion. It assumes that a cell's share is the same in the reported texts as in
# the texts the sample was drawn from.
DRAWS = 2000
MIN_CHARS = 40                                       # shorter texts are never sent to a model and hold no rule


class Correction:
    def __init__(self, accuracy, weights="weight", seed=1):
        self.shares, self.draws, self.by_model = {}, {}, {}
        rng = random.Random(seed)
        for name, c in accuracy["classifiers"].items():
            self.by_model[(c.get("model"), c.get("prompt_sha"))] = name
            for rule, r in c["rules"].items():
                for cell, v in r["cells"][weights].items():
                    k = (name, rule, cell)
                    self.shares[k] = v["share_true"]
                    # weighted share on n_eff files -> a beta distribution; the added halves keep a cell with no true case
                    # found from being treated as certainly empty
                    t = v["share_true"] * v["n_eff"]
                    self.draws[k] = [rng.betavariate(t + .5, v["n_eff"] - t + .5) for _ in range(DRAWS)]
        self.noise = [rng.gauss(0, 1) for _ in range(DRAWS)]

    def cell(self, L, rule):
        """Which cell of the accuracy table a labelled text falls in; None for a text too short to hold a rule."""
        if L["chars"] < MIN_CHARS:
            return None
        if L["final_from"][rule] == "model":
            name = self.by_model.get((L.get("model_name"), L.get("prompt_sha")))
            if name is None:
                raise SystemExit(f"no measured accuracy for model {L.get('model_name')} with prompt {L.get('prompt_sha')}: "
                                 "classify again with the measured prompt, or measure this one")
        else:
            name = "keywords"
        k = (name, rule, f"{int(L['final'][rule])}{int(L['kw'][rule])}")
        if k not in self.shares:
            raise SystemExit(f"the second read holds no file in cell {k}")
        return k

    def texts(self, cells):
        """Corrected share of texts that meet the rule. cells: one entry per text, as returned by cell()."""
        n, count = len(cells), collections.Counter(c for c in cells if c)
        if not n:
            return None
        f = lambda val: sum(m * val(k) for k, m in count.items()) / n
        point = f(lambda k: self.shares[k])
        ds = []
        for i in range(DRAWS):
            p = f(lambda k: self.draws[k][i])
            ds.append(p + self.noise[i] * math.sqrt(p * (1 - p) / n))
        return self._result(point, point, ds, ds, n)

    def repositories(self, repos):
        """Corrected share of repositories with at least one text that meets the rule. repos: a list of cells per repository.
        The sample cannot say how a classifier's errors go together within one repository, so two answers are given: 'lo_model' if they
        go together completely (the likeliest text decides) and 'hi_model' if they are independent (every text is
        one more chance). The truth lies between; the interval runs from the low end of the first to the high end of the second."""
        n = len(repos)
        if not n:
            return None
        sigs = collections.Counter(tuple(sorted(collections.Counter(c for c in r if c).items())) for r in repos)

        def both(val):
            v = {k: val(k) for sig in sigs for k, _ in sig}
            lo = sum(m * max((v[k] for k, _ in sig), default=0) for sig, m in sigs.items()) / n
            hi = sum(m * (1 - math.prod((1 - v[k]) ** j for k, j in sig)) for sig, m in sigs.items()) / n
            return lo, hi
        lo, hi = both(lambda k: self.shares[k])
        dl, dh = [], []
        for i in range(DRAWS):
            l, h = both(lambda k: self.draws[k][i])
            dl.append(l + self.noise[i] * math.sqrt(l * (1 - l) / n))
            dh.append(h + self.noise[i] * math.sqrt(h * (1 - h) / n))
        return self._result(lo, hi, dl, dh, n)

    @staticmethod
    def _result(lo_model, hi_model, dl, dh, n):
        dl, dh = sorted(dl), sorted(dh)
        r = lambda x: round(100 * min(1.0, max(0.0, x)), 2)
        return {"n": n, "pct_lo_model": r(lo_model), "pct_hi_model": r(hi_model),
                "lo": r(dl[int(.025 * len(dl))]), "hi": r(dh[int(.975 * len(dh))])}


def corrected_cell(k, n, c):
    if not n or c is None:
        return "-"
    mid = f"{c['pct_lo_model']:.1f}" if c["pct_lo_model"] == c["pct_hi_model"] else f"{c['pct_lo_model']:.1f} to {c['pct_hi_model']:.1f}"
    return f"{100 * k / n:.1f}% -> {mid}% ({c['lo']:.1f}-{c['hi']:.1f})"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out")
    ap.add_argument("--json")
    ap.add_argument("--examples", help="write every file that meets c, d, e or f, with its quote, as TSV")
    ap.add_argument("--precedence", default="research,general,ai-native")
    ap.add_argument("--max-list", type=int, default=40, help="rows shown per list in the report")
    ap.add_argument("--accuracy", help="validation/second_read/accuracy.json: also give every rate corrected for the classifier's measured errors")
    ap.add_argument("--accuracy-weights", default="weight", choices=["weight", "weight_to_full_lists"],
                    help="which sampling weights the correction uses (weight: the texts fetched when the sample was drawn)")
    a = ap.parse_args()
    prec = a.precedence.split(",")
    repos = [json.loads(l) for l in open(os.path.join(a.data, "results.jsonl"), encoding="utf-8")]
    labels = {}
    for l in open(os.path.join(a.data, "labels.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        labels[r["text_sha"]] = r

    def group_of(r):
        gs = r.get("groups") or []
        gs = [g for x in gs for g in (x if isinstance(x, list) else [x])]
        for g in prec:
            if g in gs:
                return g
        return gs[0] if gs else "ungrouped"

    groups = [g for g in prec if any(group_of(r) == g for r in repos)] + sorted({group_of(r) for r in repos} - set(prec))
    cols = groups + ["all"]
    J = {"groups": groups, "precedence": prec, "coverage": {}, "per_repository": {}, "per_repository_root_files_only": {},
         "per_distinct_text": {}, "notes": {}}
    md = ["# Audit of agent instruction files: counts", "",
          f"Source: `{os.path.abspath(a.data)}/results.jsonl` and `labels.jsonl`. Groups in precedence order: {', '.join(prec)}.",
          "Each cell: count (percent, 95% Wilson interval)."]

    # ---- coverage
    cov = {g: collections.Counter() for g in cols}
    multi = collections.Counter()
    for r in repos:
        gs = sorted({g for x in (r.get("groups") or []) for g in (x if isinstance(x, list) else [x])})
        if len(gs) > 1:
            multi["+".join(gs)] += 1
        for g in (group_of(r), "all"):
            c = cov[g]
            c["listed"] += 1
            st = r.get("status", "missing_status")
            c["status:" + st] += 1
            if st.startswith("ok"):
                if r.get("duplicate_of"):
                    c["duplicate_same_head"] += 1
                else:
                    c["exist"] += 1
                    if r.get("n_counted_files"):
                        c["with_file"] += 1
                    elif r.get("files"):
                        c["skills_only"] += 1
    rows = []
    for key, name in [("listed", "repositories listed"), ("status:not_found", "do not exist (or private)"), ("status:empty", "exist but empty"),
                      ("status:unsupported_host", "host not supported"), ("status:error", "fetch error (not resolved)"),
                      ("duplicate_same_head", "second name for a repository already counted"), ("exist", "exist, counted once"),
                      ("skills_only", "only skill/command files"), ("with_file", "with at least one instruction file")]:
        rows.append([name] + [cov[g][key] for g in cols])
    rows.append(["instruction file, of those that exist"] + [cell(cov[g]["with_file"], cov[g]["exist"]) for g in cols])
    for g in cols:
        J["coverage"][g] = dict(cov[g]); J["coverage"][g]["adoption"] = rate(cov[g]["with_file"], cov[g]["exist"])
    J["notes"]["listed_under_more_than_one_group"] = dict(multi)
    md += ["", "## Coverage", "", table([""] + cols, rows), ""]
    if multi:
        md.append("Repositories listed under more than one group (counted in the first by precedence): " +
                  ", ".join(f"{k} {v}" for k, v in sorted(multi.items())) + ".")
    if "ai-native" in groups:
        md.append("The ai-native group was built from lists of repositories already known to carry agent files, so its "
                  "share with a file says nothing about adoption.")

    # ---- per repository
    def repo_tables(field, title, key):
        base = {g: [r for r in repos if r.get("n_counted_files") and not r.get("duplicate_of") and r.get(field) and g in (group_of(r), "all")] for g in cols}
        rows = []
        for rule, name in RULES:
            rows.append([f"{rule.upper()} {name}"] + [cell(sum(r[field][rule] for r in base[g]), len(base[g])) for g in cols])
            for g in cols:
                J[key].setdefault(g, {})[rule] = rate(sum(r[field][rule] for r in base[g]), len(base[g]))
        for nm, fn in [("none of B, C, D, E, F", lambda L: sum(L[x] for x in STRONG) == 0),
                       ("three or more of B, C, D, E, F", lambda L: sum(L[x] for x in STRONG) >= 3),
                       ("all five of B, C, D, E, F", lambda L: sum(L[x] for x in STRONG) == 5)]:
            rows.append([nm] + [cell(sum(1 for r in base[g] if fn(r[field])), len(base[g])) for g in cols])
            for g in cols:
                J[key][g][nm] = rate(sum(1 for r in base[g] if fn(r[field])), len(base[g]))
        return ["", title, "", table(["rule"] + [f"{g} (n={len(base[g])})" for g in cols], rows)], base

    t, base = repo_tables("labels", "## Per repository (all counted files)", "per_repository")
    md += t
    inc = {g: sum(1 for r in base[g] if not r.get("stage2_complete")) for g in cols}
    J["notes"]["repositories_with_some_file_labelled_by_keywords_only"] = inc
    md += ["", "Repositories where at least one counted file has only keyword labels for B to F (stage 2 not run for it): " +
           ", ".join(f"{g} {inc[g]}" for g in cols) + "."]
    t, _ = repo_tables("labels_root_only", "## Per repository, root-level files only (and files they point to)", "per_repository_root_files_only")
    md += t

    # ---- per distinct text
    text_groups = collections.defaultdict(set)
    text_where = collections.defaultdict(list)
    for r in repos:
        if r.get("duplicate_of"):
            continue
        for f in r.get("files", []):
            if f["kind"] in COUNTED:
                text_groups[f["text_sha"]].add(group_of(r))
                text_where[f["text_sha"]].append((r["repo"], f["path"], group_of(r)))
    tb = {g: [labels[s] for s in text_groups if g == "all" or g in text_groups[s]] for g in cols}
    rows = []
    for rule, name in RULES:
        rows.append([f"{rule.upper()} {name}"] + [cell(sum(L["final"][rule] for L in tb[g]), len(tb[g])) for g in cols])
        for g in cols:
            J["per_distinct_text"].setdefault(g, {})[rule] = rate(sum(L["final"][rule] for L in tb[g]), len(tb[g]))
    rows.append(["none of B, C, D, E, F"] + [cell(sum(1 for L in tb[g] if not any(L["final"][x] for x in STRONG)), len(tb[g])) for g in cols])
    rows.append(["pointer-only texts (name another file)"] + [cell(sum(1 for L in tb[g] if L["pointer"]), len(tb[g])) for g in cols])
    rows.append(["texts found in more than one repository"] + [cell(sum(1 for L in tb[g] if len({w[0] for w in text_where[L['text_sha']]}) > 1), len(tb[g])) for g in cols])
    md += ["", "## Per distinct text", "",
           "A text carried by repositories of two groups is counted in both group columns and once under all.", "",
           table(["rule"] + [f"{g} (n={len(tb[g])})" for g in cols], rows)]

    # ---- the same rates, corrected for what the classifier gets wrong
    if a.accuracy:
        with open(a.accuracy, encoding="utf-8") as fh:
            corr = Correction(json.load(fh), a.accuracy_weights)
        J["corrected"] = {"weights": a.accuracy_weights, "per_distinct_text": {}, "per_repository": {}}
        rt, rr = [], []
        for rule, name in RULES:
            cell_of = {L["text_sha"]: corr.cell(L, rule) for L in tb["all"]}
            row_t, row_r = [f"{rule.upper()} {name}"], [f"{rule.upper()} {name}"]
            for g in cols:
                ct = corr.texts([cell_of[L["text_sha"]] for L in tb[g]])
                cr = corr.repositories([[cell_of[s] for s in {f["text_sha"] for f in r["files"] if f["kind"] in COUNTED}] for r in base[g]])
                J["corrected"]["per_distinct_text"].setdefault(g, {})[rule] = ct
                J["corrected"]["per_repository"].setdefault(g, {})[rule] = cr
                row_t.append(corrected_cell(sum(L["final"][rule] for L in tb[g]), len(tb[g]), ct))
                row_r.append(corrected_cell(sum(r["labels"][rule] for r in base[g]), len(base[g]), cr))
            rt.append(row_t); rr.append(row_r)
        md += ["", "## Rates corrected for the classifier's measured errors", "",
               "Each cell: rate as classified -> corrected rate (95% interval that includes the uncertainty of the second read). "
               "The correction uses the 319 files labelled independently by two readers (two runs of one language model) (`validation/second_read/`), weighted by "
               "their chance of being drawn. It assumes the classifier errs alike in every group.", "",
               "### Per distinct text", "", table(["rule"] + [f"{g} (n={len(tb[g])})" for g in cols], rt), "",
               "### Per repository", "",
               "Two corrected values: the first if errors within one repository go together, the second if they are independent. "
               "The sample cannot tell which, and the gap is large for rules that are easy to miss in repositories with many files.", "",
               table(["rule"] + [f"{g} (n={len(base[g])})" for g in cols], rr)]

    # ---- how the labels were made
    allt = tb["all"]
    st2 = [L for L in allt if L.get("model")]
    md += ["", "## How the labels were made", "",
           f"- Distinct counted texts: {len(allt)}; read by the model stage: {len(st2)}" +
           (f" ({', '.join(sorted({L.get('model_name', '?') for L in st2}))})" if st2 else "") +
           f"; keyword labels only: {len(allt) - len(st2)} (of which shorter than 40 characters: {sum(1 for L in allt if not L.get('model') and L['chars'] < 40)})."]
    J["notes"]["distinct_texts"] = len(allt); J["notes"]["texts_with_model_stage"] = len(st2)
    if st2:
        rows = []
        for rule in STRONG:
            ky = sum(1 for L in st2 if L["kw"][rule]); my = sum(1 for L in st2 if L["final"][rule])
            both = sum(1 for L in st2 if L["kw"][rule] and L["final"][rule])
            unv = sum(1 for L in st2 if rule in L.get("unverified", []))
            rows.append([rule.upper(), ky, my, both, ky - both, my - both, unv])
            J["notes"].setdefault("keyword_vs_model", {})[rule] = {"keyword_yes": ky, "model_yes": my, "both": both, "model_yes_quote_not_found": unv}
        md += ["- Keyword stage against model stage on the same texts:", "",
               table(["rule", "keyword yes", "model yes", "both", "keyword only", "model only", "model yes discarded (quote not in file)"], rows)]

    # ---- the strongest files
    ex = []
    for L in allt:
        met = [x for x in STRONG if L["final"][x]]
        if any(x in met for x in ("c", "d", "e", "f")):
            where = sorted(text_where[L["text_sha"]])
            ex.append({"text_sha": L["text_sha"], "met": met, "n_repos": len({w[0] for w in where}), "repo": where[0][0], "path": where[0][1],
                       "group": where[0][2], "quotes": {x: (L.get("final_q") or {}).get(x, "") for x in met}, "from": L["final_from"]["c"]})
    ex.sort(key=lambda e: (-len(e["met"]), e["repo"].lower(), e["path"]))
    J["strong_examples"] = len(ex)
    md += ["", "## Files that meet the strongest rules", "",
           f"{len(ex)} distinct texts meet at least one of C, D, E, F. Those that meet the most rules first" +
           (f" (first {a.max_list}; the full list is in the examples file)" if len(ex) > a.max_list else "") + ":", ""]
    rows = [[f"{e['repo']} `{e['path']}`" + (f" (+{e['n_repos'] - 1} more repositories)" if e["n_repos"] > 1 else ""), e["group"],
             " ".join(x.upper() for x in e["met"])] for e in ex[:a.max_list]]
    md += [table(["file", "group", "rules met"], rows)]
    for rule, name in [("f", "checks against known or independent values"), ("e", "a reviewer other than the author"),
                       ("d", "forbids weakening tests"), ("c", "evidence of what was run")]:
        sel = [e for e in ex if rule in e["met"]]
        md += ["", f"### {rule.upper()}: {name} ({len(sel)} distinct texts)", ""]
        for e in sel[:a.max_list]:
            q = " ".join((e["quotes"].get(rule) or "").split())[:300]
            md.append(f"- {e['repo']} `{e['path']}` ({e['group']}): \"{q}\"")
    if a.examples:
        with open(a.examples, "w", encoding="utf-8") as fh:
            fh.write("text_sha\trepo\tpath\tgroup\tn_repos\trules_met\tlabel_from\trule\tquote\n")
            for e in ex:
                for x in e["met"]:
                    fh.write("\t".join([e["text_sha"], e["repo"], e["path"], e["group"], str(e["n_repos"]), "".join(e["met"]), e["from"], x,
                                        " ".join((e["quotes"].get(x) or "").split())]) + "\n")
    text = "\n".join(md) + "\n"
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            fh.write(text)
    else:
        sys.stdout.write(text)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(J, fh, indent=1)


if __name__ == "__main__":
    main()
