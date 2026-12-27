"""Pick rows marked 'differs' or 'errors' for a hand-check, and show them.

    python3 rerun/handcheck.py --run rerun/sample --n 30 --seed 1 [--per-package 4]

Deterministic: rows are shuffled with the seed, then taken in order with at most --per-package rows from
one package, so a single long documentation set cannot fill the sample. Prints each row in full. The
verdicts are written by hand into RUN/handcheck.jsonl (id, hand_verdict, note); this script only picks.
"""
from __future__ import annotations

import argparse
import collections
import json
import random
from pathlib import Path


def pick(rows: list[dict], n: int, seed: int, per_package: int) -> list[dict]:
    d = sorted((r for r in rows if r["status"] in ("differs", "errors")), key=lambda r: r["id"])
    random.Random(seed).shuffle(d)
    out, seen = [], collections.Counter()
    for r in d:
        if seen[r["package"]] < per_package:
            out.append(r)
            seen[r["package"]] += 1
        if len(out) == n:
            break
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--n", type=int, default=30)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--per-package", type=int, default=4)
    a = ap.parse_args()
    rows = [json.loads(ln) for ln in (a.run / "results.jsonl").read_text(encoding="utf-8").split("\n") if ln.strip()]
    for k, r in enumerate(pick(rows, a.n, a.seed, a.per_package), 1):
        print(f"=== {k}. {r['id']}   rig: {r['status']} / {r['kind']} / {r['rule']}")
        print("code:    ", r["code"].replace("\n", "\n          "))
        print("expected:", r["expected"].replace("\n", "\n          "))
        print("actual:  ", r["actual"].replace("\n", "\n          "))
