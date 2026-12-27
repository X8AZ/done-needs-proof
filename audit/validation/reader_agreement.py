#!/usr/bin/env python3
"""Agreement between the two independent readers of the 320-text second read, per rule.

    python3 audit/validation/reader_agreement.py [--disagreements OUT.jsonl]

Reads second_read/readers.jsonl (one row per text: both readers' labels, quotes and doubts). Prints, per rule,
the four cells, raw agreement, Cohen's kappa with a bootstrap interval that resamples repositories, and the
agreement on yes (2*both / (yes_A + yes_B)), which is the figure to look at when yes is rare.
"""
import argparse, json, os, random

HERE = os.path.dirname(os.path.abspath(__file__))
RULES = ["a", "a_cmd", "b", "c", "d", "e", "f"]


def cells(rows, rule):
    c = [0, 0, 0, 0]                                  # both yes, only A, only B, both no
    for r in rows:
        x, y = r["reader_a"]["labels"][rule], r["reader_b"]["labels"][rule]
        c[0 if x and y else 1 if x else 2 if y else 3] += 1
    return c


def kappa(c):
    n = sum(c)
    po = (c[0] + c[3]) / n
    pa, pb = (c[0] + c[1]) / n, (c[0] + c[2]) / n
    pe = pa * pb + (1 - pa) * (1 - pb)
    return None if pe == 1 else (po - pe) / (1 - pe)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--readers", default=os.path.join(HERE, "second_read", "readers.jsonl"))
    ap.add_argument("--disagreements")
    a = ap.parse_args()
    rows = [json.loads(l) for l in open(a.readers, encoding="utf-8")]
    by = {}
    for r in rows:
        by.setdefault(r["repo"].lower(), []).append(r)
    keys, rng = sorted(by), random.Random(1)
    boots = [[r for k in rng.choices(keys, k=len(keys)) for r in by[k]] for _ in range(1000)]
    print(f"{len(rows)} texts, {len(keys)} repositories")
    print("rule    both  A only  B only  neither  agree   kappa (95% bootstrap)   agreement on yes")
    for rule in RULES:
        c = cells(rows, rule)
        ks = sorted(k for k in (kappa(cells(b, rule)) for b in boots) if k is not None)
        print(f"{rule:6s} {c[0]:5d} {c[1]:7d} {c[2]:7d} {c[3]:8d}  {100 * (c[0] + c[3]) / sum(c):5.1f}%  "
              f"{kappa(c):.2f} ({ks[int(.025 * len(ks))]:.2f} to {ks[int(.975 * len(ks))]:.2f})     "
              f"{200 * c[0] / (2 * c[0] + c[1] + c[2]):.0f}%")
    if a.disagreements:
        with open(a.disagreements, "w", encoding="utf-8") as fh:
            for r in rows:
                for rule in RULES:
                    x, y = r["reader_a"]["labels"][rule], r["reader_b"]["labels"][rule]
                    if x != y:
                        yes = r["reader_a"] if x else r["reader_b"]
                        fh.write(json.dumps({"id": r["id"], "rule": rule, "yes": "A" if x else "B",
                                             "quote": yes["quotes"].get(rule, "")}, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
