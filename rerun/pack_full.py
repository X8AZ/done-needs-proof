"""Pack a finished full run and its hand-check into rerun/full/, small enough to commit.

    python3 rerun/pack_full.py --run /path/to/scratch/full --check /path/to/scratch/check

rows.jsonl.gz      one row per stated output: everything the counts need. The texts (code, stated and actual
                   output) are kept, cut to 300 characters, only where the output did not match; e-mail
                   addresses in them are masked. Matching rows carry no text.
packages.jsonl.gz  one row per package.
checked.jsonl      one row per package read by hand: the first reader's label, the second reader's, and for the
                   packages on which both agree the cause, origin, fix and row ids. The others have no name.
"""
from __future__ import annotations

import argparse
import gzip
import json
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
CUT = 300
MAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def lines(p: Path) -> list[dict]:
    return [json.loads(ln) for ln in p.read_text(encoding="utf-8").split("\n") if ln.strip()]


def cut(s) -> str:
    s = MAIL.sub("<e-mail>", str(s))
    return s if len(s) <= CUT else s[:CUT] + " [cut]"


def write_gz(p: Path, rows: list[dict]) -> None:
    with open(p, "wb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", compresslevel=9, mtime=0) as f:
        for r in rows:
            f.write((json.dumps(r, ensure_ascii=False, separators=(",", ":")) + "\n").encode())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--check", type=Path, required=True)
    a = ap.parse_args()
    out = HERE / "full"
    out.mkdir(exist_ok=True)
    rows = []
    for r in lines(a.run / "results.jsonl"):
        k = {x: r[x] for x in ("id", "package", "origin", "line", "style", "status", "kind", "rule", "root_rule", "was_rule",
                               "max_rel_diff", "same_in_a_second_run", "page_code_blocks_used") if r.get(x) is not None}
        k.setdefault("kind", None)
        if r["status"] in ("differs", "errors"):
            k.update({x: cut(r[x]) for x in ("code", "expected", "actual", "exception") if r.get(x)})
        rows.append(k)
    write_gz(out / "rows.jsonl.gz", rows)
    pk = []
    for p in lines(a.run / "packages_run.jsonl"):
        n = p.get("sources_note", {})
        pk.append({"package": p["package"], "version": p["version"], "state": p["state"], "stated_outputs": p.get("stated_outputs", 0),
                   "python": p.get("python"), "total_secs": p.get("total_secs", 0),
                   "sources_note": {"docs_origin": n.get("docs_origin"), "notebooks_in_docs_not_read": n.get("notebooks_in_docs_not_read", 0),
                                    "readme_unread": n.get("readme_unread", {})},
                   "install": {"extras_added": p.get("install", {}).get("extras_added")}})
    write_gz(out / "packages.jsonl.gz", pk)
    # packages whose finding rests on something the tool did not flag as a result of its own (from the verdicts)
    missed = set(json.loads((a.check / "missed.json").read_text()))
    flagged: dict = {}
    first: dict = {}
    second = []
    for i in range(1, 9):
        for r in lines(a.check / f"part{i}.jsonl"):
            flagged[r["package"]] = flagged.get(r["package"], 0) + 1
        first.update({v["package"]: v["verdict"] for v in lines(a.check / f"verdicts{i}.jsonl")})
        second += lines(a.check / f"checked{i}.jsonl")
    named, withheld = [], []
    for c in second:
        read_twice = not c["second"].startswith("not checked")
        row = {"first": first[c["package"]], "second": c["verdict"] if read_twice else None,
               "flagged_rows": flagged[c["package"]], "missed_by_the_tool": c["package"] in missed}
        if read_twice and row["first"] == row["second"]:
            named.append({"package": c["package"], "version": c["version"], **row,
                          **{x: c[x] for x in ("cause", "whose", "fix", "sure", "rows")}, "second_note": c["second"]})
        else:
            withheld.append({"package": None, **row,
                             "withheld": "readers disagree" if read_twice else "read by one reader only"})
    named.sort(key=lambda x: x["package"].lower())
    withheld.sort(key=lambda x: json.dumps(x, sort_keys=True))
    with open(out / "checked.jsonl", "w", encoding="utf-8") as f:
        for r in named + withheld:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(len(rows), "rows,", len(pk), "packages,", len(named), "named,", len(withheld), "withheld")


if __name__ == "__main__":
    main()
