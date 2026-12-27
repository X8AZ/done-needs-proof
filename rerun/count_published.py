"""How many packages on the list publish an example with a stated output.

    python3 rerun/count_published.py                         # re-count from published_examples.jsonl
    python3 rerun/count_published.py --get no_stated_output
    python3 rerun/count_published.py --from RUN_DIR          # rebuild that file from a 'rig.py run --extract-only' folder

One row per package: how many stated outputs the extractor found, in how many files, where the documentation
came from, and what the page holds that the extractor does not read.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

FILE = Path(__file__).resolve().parent / "published_examples.jsonl"


def rebuild(run: Path) -> None:
    with FILE.open("w", encoding="utf-8") as f:
        for ln in (run / "packages_run.jsonl").read_text(encoding="utf-8").split("\n"):
            if ln.strip():
                p = json.loads(ln)
                n = p.get("sources_note", {})
                f.write(json.dumps({
                    "package": p["package"], "version": p["version"], "state": p["state"], "stated_outputs": p.get("stated_outputs", 0),
                    "files": len(p.get("sources", [])), "docs_origin": n.get("docs_origin", "none").split("@")[0],
                    "readme_code_blocks_without_prompts": n.get("readme_unread", {}).get("python_code_blocks_without_prompts", 0),
                    "notebooks_not_read": n.get("notebooks_in_docs_not_read", 0),
                    "docs_note": (n.get("repo") or {}).get("note", "")}, ensure_ascii=False) + "\n")


def count() -> dict:
    p = [json.loads(ln) for ln in FILE.read_text(encoding="utf-8").split("\n") if ln.strip()]
    none = [x for x in p if x["state"] == "no_stated_output"]
    return {"packages": len(p), "with_stated_output": sum(x["stated_outputs"] > 0 for x in p), "no_stated_output": len(none),
            "stated_outputs": sum(x["stated_outputs"] for x in p),
            "none_but_readme_has_plain_code_blocks": sum(x["readme_code_blocks_without_prompts"] > 0 for x in none),
            "none_but_docs_hold_notebooks": sum(x["notebooks_not_read"] > 0 for x in none),
            "none_and_no_documentation_folder_found": sum(x["docs_origin"] == "none" for x in none)}


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--get")
    ap.add_argument("--from", dest="run", type=Path)
    a = ap.parse_args()
    if a.run:
        rebuild(a.run)
    c = count()
    print(f"{a.get} = {c[a.get]}" if a.get else json.dumps(c, indent=1))
