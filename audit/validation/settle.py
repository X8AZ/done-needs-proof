#!/usr/bin/env python3
"""Settled labels of the second read: the two readers' common answer, the referee's ruling where they differed, and
the few common answers that a line added to RULES.md afterwards turned round.

    python3 audit/validation/settle.py          # rewrites second_read/settled.jsonl and prints the counts

Needs a ruling for every disagreement and refuses a ruling where the readers agreed. A label both readers gave changes only
through recheck.jsonl, which lists the texts that a line added to the definitions after the reading now covers; the labels
before that step are kept beside the final ones ("before_recheck"), so that every figure can be worked out both ways.
"""
import json, os

HERE = os.path.dirname(os.path.abspath(__file__))
D = os.path.join(HERE, "second_read")
RULES = ["a", "a_cmd", "b", "c", "d", "e", "f"]


def load(name):
    with open(os.path.join(D, name), encoding="utf-8") as fh:
        return [json.loads(l) for l in fh]


def settle(readers, rulings):
    ruled = {(r["id"], r["rule"]): r["ruling"] for r in rulings}
    if len(ruled) != len(rulings):
        raise SystemExit("a disagreement has two rulings")
    out, used = {}, set()
    for r in readers:
        lab = {}
        for k in RULES:
            x, y = r["reader_a"]["labels"][k], r["reader_b"]["labels"][k]
            if x == y:
                lab[k] = x
            elif (r["id"], k) in ruled:
                lab[k] = ruled[(r["id"], k)]
                used.add((r["id"], k))
            else:
                raise SystemExit(f"no ruling for {r['id']} {k}")
        out[r["id"]] = lab
    if set(ruled) - used:
        raise SystemExit(f"ruling where the readers agreed: {sorted(set(ruled) - used)}")
    return out


def apply_recheck(settled, readers, recheck):
    """A copy of the settled labels with the re-checked ones changed; each must really be a common answer that changes."""
    by = {r["id"]: r for r in readers}
    out = {i: dict(lab) for i, lab in settled.items()}
    for c in recheck:
        x, y = (by[c["id"]][w]["labels"][c["rule"]] for w in ("reader_a", "reader_b"))
        if not x == y == c["both_readers_said"] != c["label"]:
            raise SystemExit(f"re-check of {c['id']} {c['rule']} does not change a common answer")
        out[c["id"]][c["rule"]] = c["label"]
    return out


def main():
    readers, rulings, recheck = load("readers.jsonl"), load("rulings.jsonl"), load("recheck.jsonl")
    before = settle(readers, rulings)
    s = apply_recheck(before, readers, recheck)
    with open(os.path.join(D, "settled.jsonl"), "w", encoding="utf-8") as fh:
        for i, lab in s.items():
            changed = {k: before[i][k] for k in RULES if before[i][k] != lab[k]}
            fh.write(json.dumps({"id": i, "labels": lab, **({"before_recheck": changed} if changed else {})}) + "\n")
    print(f"{len(s)} texts; {len(rulings)} disagreements settled: reader A right {sum(r['right'] == 'A' for r in rulings)}, "
          f"reader B right {sum(r['right'] == 'B' for r in rulings)}; wording at fault in {sum(r['wording_caused_it'] for r in rulings)}")
    print(f"common answers changed because of an added line: {len(recheck)}")
    print("settled yes: " + ", ".join(f"{k.upper()} {sum(l[k] for l in s.values())}" for k in RULES))


if __name__ == "__main__":
    main()
