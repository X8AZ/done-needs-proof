"""Re-count every headline number from the results file.

    python3 rerun/report.py --run rerun/sample                 # the table
    python3 rerun/report.py --run rerun/sample --get outputs.status.exact     # one number (for claims)
    python3 rerun/report.py --run rerun/sample --json

--run is a folder holding results.jsonl (one row per stated output) and packages_run.jsonl (one row per
package). Nothing is cached: every figure is counted from those two files each time.
"""
from __future__ import annotations

import argparse
import collections
import json
import sys
from pathlib import Path


def load(run: Path) -> tuple[list[dict], list[dict]]:
    rows = [json.loads(ln) for ln in (run / "results.jsonl").read_text(encoding="utf-8").split("\n") if ln.strip()]
    pkgs = [json.loads(ln) for ln in (run / "packages_run.jsonl").read_text(encoding="utf-8").split("\n") if ln.strip()]
    return rows, pkgs


def count(rows: list[dict], pkgs: list[dict]) -> dict:
    by_pkg: dict = collections.defaultdict(collections.Counter)
    for r in rows:
        by_pkg[r["package"]][r["status"]] += 1
    status = collections.Counter(r["status"] for r in rows)
    ran = sum(status[s] for s in ("exact", "tolerance", "differs", "errors"))
    kinds = collections.Counter(f"{r['status']}.{r['kind'] or 'none'}" for r in rows if r["status"] in ("differs", "errors"))
    real = [r for r in rows if r["status"] in ("differs", "errors") and r["kind"] == "result"]
    return {
        "packages": {
            "attempted": len(pkgs),
            "state": dict(collections.Counter(p["state"] for p in pkgs)),
            "with_stated_output": sum(1 for p in pkgs if p.get("stated_outputs", 0) > 0),
            "no_stated_output": sum(1 for p in pkgs if p["state"] == "no_stated_output"),
            "no_stated_output_but_plain_code_blocks_in_readme": sum(
                1 for p in pkgs if p["state"] == "no_stated_output"
                and p.get("sources_note", {}).get("readme_unread", {}).get("python_code_blocks_without_prompts", 0) > 0),
            "no_stated_output_but_notebooks_in_docs": sum(
                1 for p in pkgs if p["state"] == "no_stated_output" and p.get("sources_note", {}).get("notebooks_in_docs_not_read", 0) > 0),
            "ran": sum(1 for p in pkgs if p["state"] == "ran"),
            "ran_and_every_output_reproduces": sum(
                1 for p in pkgs if p["state"] == "ran" and by_pkg[p["package"]]
                and set(by_pkg[p["package"]]) <= {"exact", "tolerance"}),
            "ran_with_a_result_change": len({r["package"] for r in real}),
            "with_a_number_changed": len({r["package"] for r in real if r["rule"].endswith("number_changed")}),
            "extras_added": sum(1 for p in pkgs if p.get("install", {}).get("extras_added")),
            "docs_origin": dict(collections.Counter(
                (p.get("sources_note", {}).get("docs_origin") or "none").split("@")[0] for p in pkgs)),
            "python": dict(collections.Counter(p.get("python") or "not installed" for p in pkgs)),
        },
        "outputs": {
            "stated": len(rows),
            "ran": ran,
            "status": {s: status.get(s, 0) for s in ("exact", "tolerance", "differs", "errors", "not_run")},
            "kind": dict(sorted(kinds.items())),
            "reproduce": status["exact"] + status["tolerance"],
            "reproduce_or_cosmetic": status["exact"] + status["tolerance"] + kinds["differs.cosmetic"] + kinds["errors.cosmetic"],
            "number_changed_by_relative_size": {
                k: sum(1 for r in real if r["rule"].endswith("number_changed") and lo <= r.get("max_rel_diff", -1) < hi)
                for k, lo, hi in (("under_1e-4", 0, 1e-4), ("1e-4_to_1e-2", 1e-4, 1e-2), ("over_1e-2", 1e-2, float("inf")), ("size_not_measured", -1, 0))},
            "needed_the_pages_own_code_blocks": sum(1 for r in rows if r.get("page_code_blocks_used")),
            "by_origin": dict(collections.Counter(r["origin"].split("@")[0] for r in rows)),
            "by_style": dict(collections.Counter(r["style"] for r in rows)),
            "rule": {s: dict(collections.Counter(r["rule"].split(":")[0] for r in rows if r["status"] == s).most_common())
                     for s in ("exact", "tolerance", "differs", "errors", "not_run")},
        },
        "machine": {
            "total_secs": round(sum(p.get("total_secs", 0) for p in pkgs)),
            "mean_secs_per_package": round(sum(p.get("total_secs", 0) for p in pkgs) / max(len(pkgs), 1), 1),
            "max_secs": max((p.get("total_secs", 0) for p in pkgs), default=0),
        },
    }


def dig(d, path: str):
    if isinstance(d, dict) and path in d:      # some keys hold a dot themselves: 'differs.cosmetic'
        return d[path]
    k, _, rest = path.partition(".")
    d = d[k]
    return dig(d, rest) if rest else d


def table(c: dict, rows: list[dict], pkgs: list[dict]) -> str:
    p, o = c["packages"], c["outputs"]
    s = o["status"]
    def kinds(st: str) -> str:
        return "  ".join(f"{k.split('.')[1]} {v}" for k, v in o["kind"].items() if k.startswith(st + "."))
    out = [
        f"packages attempted            {p['attempted']}",
        f"  no stated output at all     {p['no_stated_output']}  (of those, README has plain python blocks: "
        f"{p['no_stated_output_but_plain_code_blocks_in_readme']}; docs hold notebooks: {p['no_stated_output_but_notebooks_in_docs']})",
        f"  with a stated output        {p['with_stated_output']}",
        f"  ran                         {p['ran']}  (states: {p['state']})",
        f"  every output reproduces     {p['ran_and_every_output_reproduces']}",
        f"  at least one result change  {p['ran_with_a_result_change']}",
        f"stated outputs                {o['stated']}",
        f"  reproduces exactly          {s['exact']}",
        f"  reproduces within tolerance {s['tolerance']}",
        f"  differs                     {s['differs']}   {kinds('differs')}",
        f"  errors                      {s['errors']}   {kinds('errors')}",
        f"  not run                     {s['not_run']}   " + "  ".join(f"{k} {v}" for k, v in list(o['rule']['not_run'].items())[:6]),
        f"machine time                  {c['machine']['total_secs']} s in all, {c['machine']['mean_secs_per_package']} s per package, longest {c['machine']['max_secs']} s",
        "",
        "| package | version | stated | exact | tolerance | differs (cosmetic/result/other) | errors (cosmetic/result/other) | not run | secs |",
        "|---|---|---:|---:|---:|---|---|---:|---:|",
    ]
    per: dict = collections.defaultdict(collections.Counter)
    for r in rows:
        per[r["package"]][r["status"]] += 1
        if r["status"] in ("differs", "errors"):
            per[r["package"]][r["status"] + "." + (r["kind"] if r["kind"] in ("cosmetic", "result") else "other")] += 1
    for pk in sorted(pkgs, key=lambda x: x["package"].lower()):
        c_ = per[pk["package"]]
        if pk["state"] == "no_stated_output":
            continue
        out.append(f"| {pk['package']} | {pk['version']} | {pk.get('stated_outputs', 0)} | {c_['exact']} | {c_['tolerance']} | "
                   f"{c_['differs']} ({c_['differs.cosmetic']}/{c_['differs.result']}/{c_['differs.other']}) | "
                   f"{c_['errors']} ({c_['errors.cosmetic']}/{c_['errors.result']}/{c_['errors.other']}) | {c_['not_run']} | {pk.get('total_secs', '')} |")
    return "\n".join(out)


def recheck(rows: list[dict]) -> tuple[int, int, int, list[str]]:
    """Recompute the verdict of every row that ran without raising from the expected and actual text kept
    in the row, with the rules as they are in classify.py now. Returns (recomputed, agree, skipped, ids that
    disagree). Skipped: rows whose text was cut for length, and rows decided by an exception or by a reason
    for not running (those depend on the run, not on the two texts)."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import classify
    done = agree = skipped = 0
    bad = []
    for r in rows:
        if r["status"] not in ("exact", "tolerance", "differs") or "exception" in r or r["rule"].startswith("expected_exception"):
            continue
        if "more characters, sha256" in r["expected"] or "more characters, sha256" in r["actual"]:
            skipped += 1
            continue
        v = classify.compare_output(r["expected"], r["actual"], r.get("options"))
        done += 1
        same = v["status"] == r["status"] and v["rule"] in (r["rule"], r.get("was_rule"))
        if not same and r["rule"] == "version_string" and v["status"] == "differs":
            same = True
        if same:
            agree += 1
        else:
            bad.append(r["id"])
    return done, agree, skipped, bad


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", type=Path, required=True)
    ap.add_argument("--get", help="dotted path of one number, e.g. outputs.status.exact")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--recheck", action="store_true", help="recompute text verdicts from the rows and compare")
    a = ap.parse_args()
    rows, pkgs = load(a.run)
    if a.recheck:
        done, agree, skipped, bad = recheck(rows)
        print(f"recheck: {done} rows recomputed, {agree} agree, {done - agree} disagree, {skipped} skipped (text cut for length)")
        for b in bad[:20]:
            print("  disagrees:", b)
        return 0 if done == agree else 1
    c = count(rows, pkgs)
    if a.get:
        print(f"{a.get} = {dig(c, a.get)}")
    elif a.json:
        print(json.dumps(c, indent=1))
    else:
        print(table(c, rows, pkgs))
    return 0


if __name__ == "__main__":
    sys.exit(main())
