#!/usr/bin/env python3
"""Agreement between hand labels and the classifier, per rule.

    python3 audit/agreement.py audit/validation/sample.json audit/validation/hand_labels.json LABELS.jsonl [...]

LABELS.jsonl is the labels file classify.py writes (or the extract kept in audit/validation/). For each rule
it prints, for the keyword stage, the model stage and the final label: how many of the files agree with the
hand label, and the four cells (hand yes / classifier yes, ...), so precision and recall can be read off.
"""
import json, sys

RULES = ["a", "a_cmd", "b", "c", "d", "e", "f"]


def load_labels(path):
    out = {}
    with open(path, encoding="utf-8") as fh:
        for line in fh:
            r = json.loads(line)
            out[r["text_sha"]] = r
    return out


def stage_value(L, stage, rule):
    if stage == "kw":
        return L["kw"][rule]
    if stage == "model":
        if not L.get("model"):
            return 0 if L["chars"] < 40 else None         # files under 40 characters are never sent to the model
        m = L["model"][rule]
        return int(bool(m["v"] and m["ok"]))
    return L["final"][rule]


def main():
    sample = json.load(open(sys.argv[1]))["sample"]
    hand = json.load(open(sys.argv[2]))["labels"]
    for path in sys.argv[3:]:
        labels = load_labels(path)
        print(f"== {path}  (n = {len(sample)} files)")
        print("rule   stage   agree      hand+cls+  hand+cls-  hand-cls+  hand-cls-   disagreements")
        for rule in RULES:
            for stage in ("kw", "model", "final"):
                tp = fn = fp = tn = miss = 0
                dis = []
                for s in sample:
                    L = labels.get(s["text_sha"])
                    v = stage_value(L, stage, rule) if L else None
                    if v is None:
                        miss += 1
                        continue
                    h = hand[s["id"]][rule]
                    if h and v: tp += 1
                    elif h and not v: fn += 1; dis.append(s["id"] + ":miss")
                    elif v: fp += 1; dis.append(s["id"] + ":extra")
                    else: tn += 1
                n = tp + fn + fp + tn
                print(f"{rule:6s} {stage:6s} {tp + tn:2d}/{n:2d}" + (f" (+{miss} not run)" if miss else "") +
                      f"   {tp:9d}  {fn:9d}  {fp:9d}  {tn:9d}   {' '.join(dis)}")
        print()


if __name__ == "__main__":
    main()
