"""Write rerun/claims.json: the headline numbers of the sample and of the full run as claims done_check.py can re-run.

    python3 rerun/make_claims.py --run rerun/sample        (then: python3 done_check.py --claims rerun/claims.json)

Each claim's command re-counts one number from the results file; the expected value is what the count is
now. A claim fails when the results file, the list or the counting code changes and the number moves.
"""
from __future__ import annotations

import argparse
import collections
import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import count_published  # noqa: E402
import full_counts  # noqa: E402
import report  # noqa: E402
import unflagged  # noqa: E402


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", type=Path, default=HERE / "sample")
    a = ap.parse_args()
    run = a.run.resolve().relative_to(HERE)
    rows, pkgs = report.load(a.run)
    c = report.count(rows, pkgs)
    claims = []

    def add(cid: str, text: str, cmd: str, value, **kw) -> None:
        claims.append({"id": cid, "claim": text, "cmd": cmd, "expect_regex": rf"= {value}$", **kw})

    def num(cid: str, path: str, text: str) -> None:
        v = report.dig(c, path)
        add(cid, text.format(v=v), f"python3 report.py --run {run} --get {path}", v)

    n_list = sum(1 for ln in (HERE / "packages.jsonl").read_text(encoding="utf-8").split("\n") if ln.strip())
    add("RR-L01", f"The package list holds {n_list} packages, each with how it was chosen",
        "python3 -c \"import json;r=[json.loads(l) for l in open('packages.jsonl') if l.strip()];"
        "print('list =', sum(1 for x in r if x['how_chosen'] and x['version']))\"", n_list)
    pub = count_published.count()
    for cid, key, text in (("RR-L02", "no_stated_output", "Of the listed packages, {v} publish no example with a stated output that the rig reads"),
                           ("RR-L03", "with_stated_output", "Of the listed packages, {v} publish at least one"),
                           ("RR-L04", "stated_outputs", "The listed packages publish {v} stated outputs in all")):
        add(cid, text.format(v=pub[key]), f"python3 count_published.py --get {key}", pub[key])
    num("RR-S01", "packages.attempted", "Sample: {v} packages were put through the rig")
    num("RR-S02", "packages.no_stated_output", "Sample: {v} packages publish no example with a stated output that the rig reads")
    num("RR-S03", "packages.ran", "Sample: {v} packages had their examples run")
    num("RR-S04", "outputs.stated", "Sample: {v} stated outputs, one row each")
    num("RR-S05", "outputs.status.exact", "Sample: {v} stated outputs reproduce exactly")
    num("RR-S06", "outputs.status.tolerance", "Sample: {v} reproduce within the stated numeric tolerance")
    num("RR-S07", "outputs.status.differs", "Sample: {v} differ")
    num("RR-S08", "outputs.status.errors", "Sample: {v} raise an error")
    num("RR-S09", "outputs.status.not_run", "Sample: {v} were not run, each with a reason")
    for k, v in c["outputs"]["kind"].items():
        add(f"RR-S10-{k.replace('.', '-')}", f"Sample: {v} rows are '{k.split('.')[0]}' of kind '{k.split('.')[1]}'",
            f"python3 report.py --run {run} --get outputs.kind.{k}", v)
    done, agree, skipped, _ = report.recheck(rows)
    claims.append({"id": "RR-S11", "claim": f"Every text verdict in the sample recomputes from the row itself: {done} recomputed, all agree",
                   "cmd": f"python3 report.py --run {run} --recheck", "expect": f"recheck: {done} rows recomputed, {agree} agree, 0 disagree"})
    hc = a.run / "handcheck.jsonl"
    if hc.exists():
        h = [json.loads(ln) for ln in hc.read_text(encoding="utf-8").split("\n") if ln.strip()]
        for rnd in sorted({x["round"] for x in h}):
            part = [x for x in h if x["round"] == rnd]
            text = " ".join(f"{k}={v}" for k, v in sorted(collections.Counter(x["hand_verdict"] for x in part).items()))
            claims.append({"id": f"RR-H0{rnd}", "claim": f"Hand-check round {rnd}, {len(part)} sample rows marked 'differs' or 'errors': {text}",
                           "cmd": "python3 -c \"import json,collections;h=[json.loads(l) for l in open('%s/handcheck.jsonl') if l.strip()];"
                                  "h=[x for x in h if x['round']==%d];c=collections.Counter(x['hand_verdict'] for x in h);"
                                  "print(len(h), ' '.join(f'{k}={v}' for k,v in sorted(c.items())))\"" % (run, rnd),
                           "expect": f"{len(part)} {text}"})
    sr = a.run / "second_reader.jsonl"
    if sr.exists():
        h = [json.loads(ln) for ln in sr.read_text(encoding="utf-8").split("\n") if ln.strip()]
        agree, wrong = sum(x["agree"] for x in h), sum(x.get("disagreement") == "rig" for x in h)
        claims.append({"id": "RR-H03", "claim": f"Second reader, {len(h)} sample rows judged before seeing the rig's verdict: {agree} agree, {wrong} are the rig's mistake",
                       "cmd": "python3 -c \"import json;h=[json.loads(l) for l in open('%s/second_reader.jsonl') if l.strip()];"
                              "print(len(h), 'agree', sum(x['agree'] for x in h), 'rig', sum(x.get('disagreement')=='rig' for x in h))\"" % run,
                       "expect": f"{len(h)} agree {agree} rig {wrong}"})
    for i, (key, (text, v)) in enumerate(full_counts.figures().items(), 1):
        add(f"RR-F{i:02d}", f"Full run: {text.removeprefix('- ')}: {v}", f"python3 full_counts.py --get {key}", re.escape(str(v)))
    claims.append({"id": "RR-F90", "claim": "The figures and the table of findings in RESULTS.md are exactly those counted from full/",
                   "cmd": "python3 full_counts.py --check", "expect": "RESULTS.md agrees with the counts"})
    for i, (key, (text, v)) in enumerate(unflagged.figures().items(), 1):
        add(f"RR-U{i:02d}", f"What the tool misses, one AI reader, no person: {text.removeprefix('- ')}: {v}",
            f"python3 unflagged.py count --get {key}", re.escape(str(v)))
    claims.append({"id": "RR-U90", "claim": "The table of misses in RESULTS.md is exactly the one counted from full/unflagged/",
                   "cmd": "python3 unflagged.py check", "expect": "RESULTS.md agrees with full/unflagged"})
    claims.append({"id": "RR-F91", "claim": "Every fix file says that nothing has been sent",
                   "cmd": "grep -L 'Nothing has been sent to the project' fixes/*.md; echo files=$(ls fixes/*.md | wc -l)",
                   "expect_regex": rf"\Afiles={full_counts.figures()['confirmed'][1]}\s*\Z"})
    claims.append({"id": "RR-T01", "claim": "The extractor, rule and grader tests pass",
                   "cmd": "python3 -m pytest -q tests", "expect_regex": r"\d+ passed", "reject_regex": r"\d+ (failed|error)"})
    claims.append({"id": "RR-T02", "claim": "The sandbox holds against hostile examples (needs root, about a minute)",
                   "cmd": "python3 tests/sandbox_selftest.py", "expect_regex": r"sandbox selftest: \d+ passed, 0 failed",
                   "tier": "slow"})
    (HERE / "claims.json").write_text(json.dumps({"claims": claims}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"{len(claims)} claims written to {HERE / 'claims.json'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
