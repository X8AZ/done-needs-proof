#!/usr/bin/env python3
"""What each way of classifying the full set would cost, and how narrow the corrected rates would be.

    python3 audit/validation/compare_plans.py [--texts 30000] [--weights weight_to_full_lists]

A projection, not a measurement of the full set: it supposes that the full set has the make-up of the weighted 319-file sample, and
applies report.py's own correction to that many texts. Plans: keywords, Haiku, Sonnet, and Haiku with Sonnet reading again each
text for which Haiku or the keywords said yes to some rule from B to F.
"""
import argparse, json, os

import classifier_accuracy as ca
from report import Correction


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--texts", type=int, default=30000)
    ap.add_argument("--weights", default="weight", choices=["weight", "weight_to_full_lists"])
    a = ap.parse_args()
    by = lambda name: {r["id"]: r for r in ca.load(name)}
    S, T, K, H, O = (by(n) for n in ("sample.jsonl", "settled.jsonl", "answers_keywords.jsonl", "answers_haiku.jsonl", "answers_sonnet.jsonl"))
    ids = [i for i in S if i not in ca.LEFT_OUT]
    total = sum(S[i][a.weights] for i in ids)
    again = {i for i in ids if any(H[i]["labels"][k] or K[i]["labels"][k] for k in ca.MODEL_RULES)}
    usd = lambda i, plan: {"keywords": 0, "haiku": H[i]["cost_usd"], "sonnet": O[i]["cost_usd"],
                           "both": H[i]["cost_usd"] + (O[i]["cost_usd"] if i in again else 0)}[plan]
    said = {"keywords": K, "haiku": H, "both": {i: (O if i in again else H)[i] for i in ids}, "sonnet": O}
    print(f"{a.texts} texts, weights: {a.weights}; Sonnet reads again {len(again)} of {len(ids)} files, "
          f"{100 * sum(S[i][a.weights] for i in again) / total:.0f}% weighted\n")
    print("| Plan | US dollars | " + " | ".join(r.upper() for r in ca.MODEL_RULES) + " |\n|---|---|" + "---|" * len(ca.MODEL_RULES))
    for plan, ans in said.items():
        rows = [{"truth": T[i]["labels"], "said": ans[i]["labels"], "kw": K[i]["labels"], "w": S[i][a.weights]} for i in ids]
        tables = {r: {"cells": {a.weights: ca.cell_table(rows, r, "w")}} for r in ca.MODEL_RULES}
        corr = Correction({"classifiers": {plan: {"rules": tables}}}, a.weights)
        out = []
        for r in ca.MODEL_RULES:
            cells = [(plan, r, f"{x['said'][r]}{x['kw'][r]}") for x in rows for _ in range(round(a.texts * x["w"] / total))]
            q = corr.texts(cells)
            c = ca.confusion(rows, r)
            out.append(f"{q['pct_lo_model']:.1f} ({q['lo']:.1f}-{q['hi']:.1f}); {c[0]}/{c[0] + c[1]}, {c[2]} wrong")
        print(f"| {plan} | {a.texts * sum(S[i][a.weights] * usd(i, plan) for i in ids) / total:.0f} | " + " | ".join(out) + " |")


if __name__ == "__main__":
    main()
