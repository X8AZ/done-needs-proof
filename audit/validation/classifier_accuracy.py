#!/usr/bin/env python3
"""How right each classifier is, per rule, against the settled labels of the 320-text second read.

    python3 audit/validation/classifier_accuracy.py [--weights weight_to_full_lists] [--markdown OUT.md]

Reads second_read/sample.jsonl (what was drawn, with weights), settled.jsonl (the reference labels) and
answers_<classifier>.jsonl (what each classifier said). Writes second_read/accuracy.json, which report.py uses
to correct the published rates. T001, a 1.5-million-character list of known gaps, is left out: Sonnet was not run on it
and its labels rest on a keyword search, not on a full reading.

Two kinds of figure, and they answer different questions:
  counts     found / true cases, and wrong / yes answers, as they fell in the 319 files (half of them picked
             because they contain rule-like words), with 95% Wilson intervals
  weighted   the same shares with each file weighted by the inverse of its chance of being drawn, so they speak
             for all texts fetched; 95% intervals resample repositories. A true case that a classifier missed in the
             random half stands for about 54 texts, so these intervals are wide and that is the honest answer.
"""
import argparse, json, math, os, random, sys

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "second_read")
sys.path.insert(0, os.path.join(HERE, ".."))
from report import wilson  # noqa: E402

RULES = ["a", "a_cmd", "b", "c", "d", "e", "f"]
MODEL_RULES = ["b", "c", "d", "e", "f"]
LEFT_OUT = {"T001"}


def load(name):
    with open(os.path.join(D, name), encoding="utf-8") as fh:
        return [json.loads(l) for l in fh]


def confusion(rows, rule, w=None):
    """[found, missed, wrong yes, right no], counted or weighted."""
    c = [0, 0, 0, 0]
    for r in rows:
        t, p = r["truth"][rule], r["said"][rule]
        c[0 if t and p else 1 if t else 2 if p else 3] += r[w] if w else 1
    return c


def shares(c):
    tp, fn, fp, tn = c
    return {"recall": tp / (tp + fn) if tp + fn else None, "precision": tp / (tp + fp) if tp + fp else None,
            "wrong_yes_rate": fp / (fp + tn) if fp + tn else None, "missed_among_no": fn / (fn + tn) if fn + tn else None,
            "true_rate": (tp + fn) / (tp + fn + fp + tn), "said_rate": (tp + fp) / (tp + fn + fp + tn)}


def cell_table(rows, rule, w):
    """For report.py: share of true cases by (classifier answer, keyword hit), weighted, with the effective number of files."""
    out = {}
    for said in (1, 0):
        for kw in (1, 0):
            sel = [r for r in rows if r["said"][rule] == said and r["kw"][rule] == kw]
            if not sel:
                continue
            s1, s2 = sum(r[w] for r in sel), sum(r[w] ** 2 for r in sel)
            out[f"{said}{kw}"] = {"n": len(sel), "true": sum(r["truth"][rule] for r in sel),
                                  "share_true": round(sum(r[w] * r["truth"][rule] for r in sel) / s1, 6), "n_eff": round(s1 * s1 / s2, 2)}
    return out


def pct(x):
    return "-" if x is None else f"{100 * x:.0f}"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--weights", default="weight", choices=["weight", "weight_to_full_lists"], help="weights used in the printed tables")
    ap.add_argument("--boot", type=int, default=2000)
    ap.add_argument("--markdown")
    ap.add_argument("--before-recheck", action="store_true", help="score against the labels as they stood before recheck.jsonl (accuracy.json is not written)")
    ap.add_argument("--without-reworded", action="store_true",
                    help="leave out every text that led to a change of wording in RULES.md or was re-checked because of one (accuracy.json is not written)")
    a = ap.parse_args()
    sample = {s["id"]: s for s in load("sample.jsonl") if s["id"] not in LEFT_OUT}
    truth = {r["id"]: {**r["labels"], **(r.get("before_recheck", {}) if a.before_recheck else {})} for r in load("settled.jsonl")}
    if a.without_reworded:
        drop = {r["id"] for r in load("rulings.jsonl") if r["wording_caused_it"]} | {r["id"] for r in load("recheck.jsonl")}
        sample = {i: s for i, s in sample.items() if i not in drop}
    names = ["keywords", "haiku", "sonnet"]
    meta = json.load(open(os.path.join(D, "answers_meta.json"), encoding="utf-8"))
    kw = {r["id"]: r["labels"] for r in load("answers_keywords.jsonl")}
    J = {"files": len(sample), "left_out": sorted(LEFT_OUT), "classifiers": {}}
    md = ["| Rule | Classifier | True cases found | Wrong among its yes answers | Weighted: found % | Weighted: right among yes % | Weighted: true rate %, said % |",
          "|---|---|---|---|---|---|---|"]
    for name in names:
        ans = {r["id"]: r["labels"] for r in load(f"answers_{name}.jsonl")}
        rows = [{"repo": s["repo"].lower(), "truth": truth[i], "said": ans[i], "kw": kw[i], "weight": s["weight"],
                 "weight_to_full_lists": s["weight_to_full_lists"]} for i, s in sample.items()]
        by = {}
        for r in rows:
            by.setdefault(r["repo"], []).append(r)
        keys, rng = sorted(by), random.Random(20261227)
        boots = [[r for k in rng.choices(keys, k=len(keys)) for r in by[k]] for _ in range(a.boot)]
        J["classifiers"][name] = {**meta[name], "rules": {}}
        for rule in (RULES if name == "keywords" else MODEL_RULES):
            c = confusion(rows, rule)
            res = {"counts": dict(zip(("found", "missed", "wrong_yes", "right_no"), c)),
                   "found_wilson": wilson(c[0], c[0] + c[1]), "wrong_wilson": wilson(c[2], c[0] + c[2]), "weighted": {}, "cells": {}}
            for w in ("weight", "weight_to_full_lists"):
                res["cells"][w] = cell_table(rows, rule, w)
                p = shares(confusion(rows, rule, w))
                bs = [shares(confusion(b, rule, w)) for b in boots] if w == a.weights else []
                ci = {}
                for k in p:
                    v = sorted(x[k] for x in bs if x[k] is not None)
                    if v:
                        ci[k] = [v[int(.025 * len(v))], v[min(len(v) - 1, int(.975 * len(v)))]]
                res["weighted"][w] = {"point": p, **({"interval": ci} if ci else {})}
            J["classifiers"][name]["rules"][rule] = res
            f, x, W = res["found_wilson"], res["wrong_wilson"], res["weighted"][a.weights]
            iv = lambda k: f"{pct(W['point'][k])} ({pct(W['interval'][k][0])}-{pct(W['interval'][k][1])})"
            md.append(f"| {rule.upper()} | {name} | {c[0]} of {c[0] + c[1]} ({pct(f[0])}-{pct(f[1])}%) | {c[2]} of {c[0] + c[2]} ({pct(x[0])}-{pct(x[1])}%) | "
                      f"{iv('recall')} | {iv('precision')} | {100 * W['point']['true_rate']:.1f}, {100 * W['point']['said_rate']:.1f} |")
    md[2:] = sorted(md[2:], key=lambda l: RULES.index(l.split("|")[1].strip().lower()))
    if not (a.before_recheck or a.without_reworded):
        with open(os.path.join(D, "accuracy.json"), "w", encoding="utf-8") as fh:
            json.dump(J, fh, indent=1)
    print(f"{len(sample)} files")
    print("\n".join(md))
    if a.markdown:
        with open(a.markdown, "w", encoding="utf-8") as fh:
            fh.write("\n".join(md) + "\n")


if __name__ == "__main__":
    main()
