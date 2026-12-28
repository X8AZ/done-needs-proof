"""Write rerun/fixes/PACKAGE.md for every package on which both readers agree that something needs a change.

    python3 rerun/make_fixes.py

Reads full/checked.jsonl (origin and fix, as the readers left them) and full/notes.json (the plain summary).
Nothing is sent anywhere: the files are drafts for a person to read, check and offer.
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
KIND = {"real": "the release does something other than its page promises",
        "docs_only": "the release is fine; the page is out of date or has a slip"}
# Wording that only made sense between the two readers, replaced for an outside reader. checked.jsonl keeps the original.
ORIGIN = {
    "geomet": "this package: 0.3.0 and 1.0.0 already write today's bytes and the integer SRID, for GeoPackage too",
    "pyteomics": "this package: the count of the main isotope is N * abundance rounded to nearest, because the parenthesis in "
                 "int(math.ceil(N)) * abundance closes too early. Already corrected on the master branch (CHANGELOG, 5.1a28: "
                 "\"return more correct counts\"), but not in any release on PyPI at the time of checking.",
    "python-mecab-ko": "not known: python-mecab-ko 1.2.6 to 1.3.7 give the split with python-mecab-ko-dic 2.1.1.post2; 1.2.5 and older were "
                       "not run. The sentence and its output are word for word those in KoNLPy's documentation "
                       "(konlpy/tag/_mecab.py), so they may never have been this package's own output.",
    "PyVISA-sim": "this package: 16 resources in 0.6.0, 20 in 0.7.1",
    "tables": "the page: written for Python 2 and only partly updated. 3.12.0 (28 December 2026) rewrote filenode.rst; the "
              "places in tutorials.rst are unchanged there. The table VERSION 2.7 is in 3.7.0 already.",
}
FIX = {
    "pyteomics": "No change to the code is proposed: master already has one, and it waits for a release.\n\n"
                 "doc/source/mass.rst, still so on master: the abundances should be 1.3225000000000001e-08 and 0.00022997355 (twice), "
                 "and the output now shown for 'PEPTIDE'*100 is that of the old code; the right one is\n"
                 "H[1] 5102, C[12] 3364, C[13] 36, O[16] 1399, O[18] 2, N[14] 698, N[15] 2, abundance 0.0012897609809812988",
}


def main() -> None:
    notes = json.loads((HERE / "full" / "notes.json").read_text(encoding="utf-8"))
    out = HERE / "fixes"
    out.mkdir(exist_ok=True)
    for old in out.glob("*.md"):
        old.unlink()
    n = 0
    for ln in (HERE / "full" / "checked.jsonl").read_text(encoding="utf-8").split("\n"):
        c = json.loads(ln) if ln.strip() else {}
        if not c.get("package") or c["second"] != c["first"] or c["second"] == "false_alarm":
            continue
        name = c["package"]
        fence = "````"
        sure = "" if c["sure"] == "high" else "The readers are not certain of this one: treat it as a question, not a report.\n\n"
        (out / f"{name}.md").write_text(
            f"# {name} {c['version']}\n\n"
            "**Nothing has been sent to the project.** This is a draft. Before offering it, look for an existing issue or pull "
            "request (that was not possible here) and check that the page still reads this way on the default branch.\n\n"
            f"Kind: {KIND[c['second']]}.\n\n{sure}"
            f"## What a reader sees\n\n{notes[name][0]}\n\n"
            f"## Where it comes from\n\n{ORIGIN.get(name, c['whose'])}\n\n"
            f"## Proposed change\n\n{fence}text\n{FIX.get(name, c['fix'])}\n{fence}\n\n"
            f"## How it was checked\n\nThe examples were run with {name} {c['version']} and the dependencies a fresh install brought in on "
            "28 December 2026; two readers then looked at the page and the output. What each of them ran or only read "
            f"is in the row for {name} in `rerun/full/checked.jsonl`.\n", encoding="utf-8")
        n += 1
    print(n, "files written to", out)


if __name__ == "__main__":
    main()
