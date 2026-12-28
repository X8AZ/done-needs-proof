"""Measurements behind the numbers in README.md. Nothing is sent anywhere.

    python3 -m vault.measure secrets SET...      a planted set: a folder with session.jsonl, session.txt, answers.json, or a .json.gz of one
    python3 -m vault.measure pack FOLDER OUT.json.gz
    python3 -m vault.measure logs FILE...        time and size on real logs; prints totals only, never their content
    python3 -m vault.measure memory              size of the memory index beside the logs it replaces
"""

from __future__ import annotations

import gzip
import json
import sys
from collections import Counter
from pathlib import Path

from vault.redact import Cleaner

FILES = ("session.jsonl", "session.txt")


def load_set(where: str) -> dict:
    path = Path(where)
    if path.is_dir():
        return {name: (path / name).read_text() for name in FILES} | {"answers": json.loads((path / "answers.json").read_text())}
    return json.loads(gzip.decompress(path.read_bytes()))


def plain(name: str, text: str) -> str:
    """The text as a reader sees it: for JSON lines, every string decoded."""
    if not name.endswith(".jsonl"):
        return text
    out = []

    def walk(thing):
        if isinstance(thing, dict):
            for k, v in thing.items():
                out.append(k)
                walk(v)
        elif isinstance(thing, list):
            for v in thing:
                walk(v)
        else:
            out.append(str(thing))
    for line in text.splitlines():
        if line.strip():
            walk(json.loads(line))
    return "\n".join(out)


def score(data: dict) -> dict:
    """A secret counts as found only if no part of it that matters is left: for one of several lines, every line must be gone."""
    after, before, removed = {}, {}, []
    for name in FILES:
        lines, gone = Cleaner("jsonl" if name.endswith("l") else "text").feed(data[name].splitlines(keepends=True))
        before[name], after[name] = plain(name, data[name]), plain(name, "".join(lines))
        removed += gone
    rows, broken = [], []
    for s in data["answers"]["secrets"]:
        values = s["value"] if isinstance(s["value"], list) else [s["value"]]
        if not all(v in before[s["file"]] for v in values):
            broken.append(s["kind"])
            continue
        rows.append({**{k: s[k] for k in ("file", "kind", "where", "difficulty")}, "found": not any(v in after[s["file"]] for v in values)})
    kept = []
    for h in data["answers"]["harmless"]:
        if h["value"] in before[h["file"]]:
            kept.append({"file": h["file"], "kind": h["kind"], "kept": after[h["file"]].count(h["value"]) == before[h["file"]].count(h["value"])})
    return {"secrets": rows, "harmless": kept, "not in the file": broken, "removals": len(removed)}


def secrets(where: list[str], show: bool) -> dict:
    out = {}
    for w in where:
        s = score(load_set(w))
        by = Counter((r["difficulty"], r["found"]) for r in s["secrets"])
        levels = {d: f"{by[d, True]} of {by[d, True] + by[d, False]}" for d in ("plain", "awkward", "very hard")}
        out[w] = {"found": sum(r["found"] for r in s["secrets"]), "secrets": len(s["secrets"]), "by difficulty": levels,
                  "harmless kept": sum(r["kept"] for r in s["harmless"]), "harmless": len(s["harmless"]), "removals": s["removals"],
                  "not in the file": len(s["not in the file"])}
        if show:
            out[w]["missed"] = [r for r in s["secrets"] if not r["found"]]
            out[w]["wrongly removed"] = [r for r in s["harmless"] if not r["kept"]]
    return out


def main(argv: list[str]) -> int:
    what, rest = argv[0] if argv else "", argv[1:]
    if what == "secrets" and rest:
        show = "--missed" in rest
        print(json.dumps(secrets([r for r in rest if r != "--missed"], show), indent=1))
    elif what == "pack" and len(rest) == 2:
        Path(rest[1]).write_bytes(gzip.compress(json.dumps(load_set(rest[0])).encode(), mtime=0))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
