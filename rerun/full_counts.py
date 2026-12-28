"""Re-count every headline figure of RESULTS.md from the files in rerun/full/ and rerun/fixes/.

    python3 rerun/full_counts.py                    # all figures
    python3 rerun/full_counts.py --get flagged_and_read_packages
    python3 rerun/full_counts.py --write            # put the figures and the table of findings into RESULTS.md
    python3 rerun/full_counts.py --check            # RESULTS.md holds exactly these figures and this table
"""
from __future__ import annotations

import argparse
import collections
import gzip
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MATCH = ("exact", "tolerance")
RAN = MATCH + ("differs", "errors")


def load(name: str) -> list[dict]:
    p = HERE / "full" / name
    text = gzip.decompress(p.read_bytes()).decode("utf-8") if p.suffix == ".gz" else p.read_text(encoding="utf-8")
    return [json.loads(ln) for ln in text.split("\n") if ln.strip()]


def pct(a: int, b: int) -> float:
    return round(100 * a / b, 1)


def figures() -> dict[str, tuple[str, object]]:
    rows, pkgs, chk = load("rows.jsonl.gz"), load("packages.jsonl.gz"), load("checked.jsonl")
    st = collections.Counter(r["status"] for r in rows)
    kind = collections.Counter(r["kind"] for r in rows if r["status"] in ("differs", "errors"))
    per: dict = collections.defaultdict(collections.Counter)
    for r in rows:
        per[r["package"]][r["status"]] += 1
    ran_p = {p: c for p, c in per.items() if any(c[s] for s in RAN)}
    ran = sum(st[s] for s in RAN)
    match = sum(st[s] for s in MATCH)
    changed = [r for r in rows if r["status"] in ("differs", "errors") and r["kind"] == "result"]
    own = [r for r in changed if "cascade_from_earlier_failure" not in r["rule"]]
    both = [c for c in chk if c["second"] == c["first"]]
    real = [c for c in both if c["second"] == "real"]
    docs = [c for c in both if c["second"] == "docs_only"]
    final_false = [c for c in chk if (c["second"] or c["first"]) == "false_alarm"]
    split = [c for c in chk if c["second"] and c["second"] != c["first"]]
    F: dict = {}

    def add(key: str, text: str, v) -> None:
        F[key] = (text, v)

    add("listed", "Packages in the list", len(pkgs))
    add("checkable", "Packages that state an output the tool can read", sum(p["stated_outputs"] > 0 for p in pkgs))
    add("checkable_pct", "- as a share of the list, %", pct(sum(p["stated_outputs"] > 0 for p in pkgs), len(pkgs)))
    add("stated", "Outputs those packages state", len(rows))
    add("not_run", "Outputs that could not be run", st["not_run"])
    add("not_run_pct", "- as a share of the stated outputs, %", pct(st["not_run"], len(rows)))
    add("ran", "Outputs that ran (the base of the rates below)", ran)
    add("match", "Outputs that match, exactly or within the tolerance", match)
    add("match_pct", "- as a share of those that ran, %", pct(match, ran))
    add("match_or_cosmetic_pct", "- the same, counting the harmless differences (first line of the list below) as a match, %", pct(match + kind["cosmetic"], ran))
    add("no_match", "Outputs that ran and do not match", ran - match)
    for k, t in (("cosmetic", "harmless: print format, an import the page omits, a Python 2 print"), ("incomplete", "the page leaves out a name or a step"),
                 ("result", "marked by the tool as a changed result"), ("unclassified", "text changed, the tool cannot say how"),
                 ("nondeterministic", "changes from run to run"), ("environment", "shows the author's own machine"),
                 ("small_drift", "last decimals")):
        add(f"no_match_{k}", f"- {t}", kind[k])
    add("packages_ran", "Packages with at least one output that ran", len(ran_p))
    add("packages_all_match", "Packages where every output that ran matches", sum(not (c["differs"] or c["errors"]) for c in ran_p.values()))
    add("packages_all_stated_match", "- of these, packages where every stated output also ran", sum(set(c) <= set(MATCH) for c in ran_p.values()))
    add("median_match_pct", "Match rate of the middle package (median), %",
        round(statistics.median(100 * sum(c[s] for s in MATCH) / sum(c[s] for s in RAN) for c in ran_p.values()), 1))
    add("marked_packages", "Packages with an output the tool marked as a changed result", len({r["package"] for r in changed}))
    add("read_packages", "- read by hand: the mark is on an output of its own", len(chk))
    add("read_rows", "- outputs so marked in the packages read", sum(c["flagged_rows"] for c in chk))
    add("unread_packages", "- not read by hand: every mark follows from an earlier failed step",
        len({r["package"] for r in changed}) - len({r["package"] for r in own}))
    add("false_alarm", "False alarms among the packages read", len(final_false))
    add("false_alarm_pct", "- as a share of the packages read, %", pct(len(final_false), len(chk)))
    add("false_alarm_two", "- of these, confirmed by the second reader", sum(c["second"] == "false_alarm" for c in final_false))
    add("false_alarm_rows", "- marked outputs in those packages", sum(c["flagged_rows"] for c in final_false))
    add("read_twice", "Packages read by both readers", sum(c["second"] is not None for c in chk))
    add("confirmed", "Packages with a finding on which both readers agree", len(real) + len(docs))
    add("confirmed_real", "- real: the release does something other than its page promises", len(real))
    add("confirmed_docs", "- docs only: the release is fine, the page is out of date or has a slip", len(docs))
    add("disagree", "Packages on which the readers disagree (not named)", len(split))
    add("missed", "Packages read whose finding rests on something the tool had not marked", sum(c["missed_by_the_tool"] for c in chk))
    add("fixes", "Fixes written, one file per confirmed package", len([p for p in (HERE / "fixes").glob("*.md")]))
    if len(own) != sum(c["flagged_rows"] for c in chk) or len({r["package"] for r in own}) != len(chk):
        sys.exit("the packages read are not the packages the tool marked")
    return F


def figure_table(F: dict) -> str:
    def cell(v) -> str:
        return f"{v:,}" if isinstance(v, int) else str(v)
    return "\n".join(["| Figure | Value |", "|---|---:|"] + [f"| {t.replace('- ', '&nbsp;&nbsp;', 1) if t.startswith('- ') else t} | {cell(v)} |" for t, v in F.values()])


def findings_table() -> str:
    notes = json.loads((HERE / "full" / "notes.json").read_text(encoding="utf-8"))
    chk = [c for c in load("checked.jsonl") if c["package"] and c["second"] == c["first"] != "false_alarm"]
    if {c["package"] for c in chk} != set(notes):
        sys.exit("full/notes.json does not hold exactly the confirmed packages")
    out = []
    for label, head in (("real", "### Real: the release does something other than its page promises"),
                        ("docs_only", "### Docs only: the release is fine, the page needs a small change")):
        out += [head, "", "| Package | What a reader of the page sees | Cause | Proposed change |", "|---|---|---|---|"]
        for c in chk:
            if c["second"] == label:
                what, why, fix = (x.replace("|", "\\|") for x in notes[c["package"]])
                out.append(f"| [{c['package']} {c['version']}](fixes/{c['package']}.md) | {what} | {why} | {fix} |")
        out.append("")
    return "\n".join(out).rstrip()


def fill(text: str, F: dict) -> str:
    for name, body in (("figures", figure_table(F)), ("findings", findings_table())):
        a, b = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
        head, rest = text.split(a)
        _, tail = rest.split(b)
        text = f"{head}{a}\n{body}\n{b}{tail}"
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--get")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    F = figures()
    res = HERE / "RESULTS.md"
    if a.get:
        print(f"{a.get} = {F[a.get][1]}")
    elif a.write:
        res.write_text(fill(res.read_text(encoding="utf-8"), F), encoding="utf-8")
        print("RESULTS.md written")
    elif a.check:
        text = res.read_text(encoding="utf-8")
        same = fill(text, F) == text
        print("RESULTS.md agrees with the counts" if same else "RESULTS.md differs from the counts")
        return 0 if same else 1
    else:
        for k, (t, v) in F.items():
            print(f"{k:<28}{v!s:>8}  {t}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
