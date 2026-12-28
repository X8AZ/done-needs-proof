#!/usr/bin/env python3
"""The committed data of the full audit: write it from a DATA folder, or turn it back into one.

    python3 audit/publish.py pack --data DATA_DIR --lists LISTS_DIR      # DATA_DIR/results.jsonl + labels.jsonl -> audit/data/
    python3 audit/publish.py unpack --out DIR                            # audit/data/ -> DIR/results.jsonl + labels.jsonl
    python3 audit/publish.py lists --out DIR                             # audit/data/ -> DIR/research.jsonl + general.jsonl for fetch.py (a re-run)

`unpack` gives report.py what it needs to print the full report again. The committed tables hold which repository, at
which commit, which file, its git hash, and the yes/no labels. They hold no file contents, no quotes and no model text:
to see a file, open https://github.com/<repo>/blob/<commit>/<path>.

Tables (tab-separated, xz-compressed; the first line names the columns):
  repositories_research.tsv.xz, repositories_general.tsv.xz
      repo; status (files, no_files, not_found, empty, error); commit; same_commit_as (another name for a repository already
      counted, else empty); registries (short names, see FAMILIES); flags (a = found on PyPI under the artificial-
      intelligence topic only and in no other research registry; l = also on the list of agent-tool repositories)
  files.tsv.xz
      repo; path; kind (core, rules, pointer_target, skills); git_hash (what `git hash-object` gives); text (row number, from 0, in texts.tsv.xz)
  texts.tsv.xz
      text_sha (first 24 hex digits of the SHA-256 of the text with line endings and outer white space evened out); chars; pointer (1 if the text
      only names another file); keywords and final (yes/no for A, A_CMD, B, C, D, E, F in that order); by (m: B to F were read by the
      model, k: keywords only); dropped (rules on which the model said yes but its quote was not in the file, counted as no)
  shared_template.tsv (plain text, not written by this script)
      repo; path; git_hash of the 146 counted files that hold the sentence "Never weaken a test to get a green run" (case, punctuation
      and line breaks ignored): one template, kept by one group of Julia packages. Found by searching the fetched files
"""
import argparse, json, lzma, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
DATA = os.path.join(HERE, "data")
RULES = ["a", "a_cmd", "b", "c", "d", "e", "f"]
COUNTED = ("core", "pointer_target", "rules")
MODEL, PROMPT = "claude-haiku-5-5", "5919f06334fb"
STATUS = {"ok_with_files": "files", "ok_no_files": "no_files"}
FAMILIES = [("joss", "joss-published"), ("joss-draft", "joss-draft"), ("ropensci", "ropensci"), ("pyopensci", "pyopensci"),
            ("bioconductor", "bioconductor"), ("bioconda", "bioconda"), ("conda-forge", "conda-forge"), ("cran-archived", "cran-archived"),
            ("cran", "cran"), ("r-universe", "r-universe"), ("julia-jll", "julia-general-jll"), ("julia", "julia-general"),
            ("pypi-science", "pypi-index"), ("pypi-science", "pypi-top15000"), ("numfocus-scipy", "numfocus"),
            ("numfocus-scipy", "scientific-python"), ("stars", "github-ranking"), ("npm", "npm-high-impact"),
            ("pypi-top", "pypi-top-downloads"), ("crates", "crates.io-top"), ("packagist", "packagist"), ("hex", "hex.pm"),
            ("pub", "pub.dev"), ("rubygems", "rubygems")]


def group_of(groups):
    return "research" if "research" in groups else "general"


def first_names(rows):
    """Commit -> the one name under which it is counted: a research name before a general one, then in alphabetical order."""
    first = {}
    for r in sorted(rows, key=lambda r: (group_of(r["groups"]) != "research", r["repo"].lower())):
        if r.get("head"):
            first.setdefault(r["head"], r["repo"])
    return first


def families(sources):
    out = set()
    for s in sources:
        for part in s.split("+"):
            hit = [code for code, start in FAMILIES if part.strip().startswith(start)]
            out |= set(hit[:1])                          # first match: cran-archived before cran, julia-general-jll before julia-general
    return ",".join(sorted(out))


def write(name, header, rows):
    raw = "\n".join("\t".join(r) for r in [header] + rows) + "\n"
    path = os.path.join(DATA, name)
    with open(path, "wb") as fh:
        fh.write(lzma.compress(raw.encode(), preset=9 | lzma.PRESET_EXTREME))
    print(f"{name}: {len(rows)} rows, {os.path.getsize(path)} bytes")


def read(name):
    with lzma.open(os.path.join(DATA, name), "rt", encoding="utf-8", newline="\n") as fh:
        head = next(fh).rstrip("\n").split("\t")
        for line in fh:
            yield dict(zip(head, line.rstrip("\n").split("\t")))


def pack(a):
    os.makedirs(DATA, exist_ok=True)
    jl = lambda p: (json.loads(l) for l in open(p, encoding="utf-8"))
    ai, other = set(), set()
    for name in ("conda-forge-bioconda", "general-popular", "joss-and-pyopensci", "julia-r", "pypi-science"):
        for r in jl(os.path.join(a.lists, name + ".jsonl")):
            if name == "pypi-science" and r["field"] == "Artificial Intelligence":
                ai.add(r["repo"].lower())
            elif r["group"] == "research":
                other.add(r["repo"].lower())
    ai -= other
    bits = lambda d: "".join(str(int(d[r])) for r in RULES)
    texts, index = [], {}
    for L in jl(os.path.join(a.data, "labels.jsonl")):
        if L["model"] and (L["model_name"], L["prompt_sha"]) != (MODEL, PROMPT):
            sys.exit("a text was labelled by another model or prompt")
        index[L["text_sha"]] = str(len(texts))
        texts.append([L["text_sha"], str(L["chars"]), str(int(L["pointer"])), bits(L["kw"]), bits(L["final"]),
                      "m" if L["model"] else "k", ",".join(L["unverified"])])
    rows = list(jl(os.path.join(a.data, "results.jsonl")))
    first = first_names(rows)
    repos, files = {"research": [], "general": []}, []
    for r in rows:
        k = r["repo"].lower()
        fam = families(r["sources"])
        if r["host"] != "github.com" or not fam:
            sys.exit(f"unexpected row {r['repo']}")
        repos[group_of(r["groups"])].append([r["repo"], STATUS.get(r["status"], r["status"]), r.get("head", ""),
                                             first[r["head"]] if r.get("head") and first[r["head"]] != r["repo"] else "", fam,
                                             ("a" if k in ai else "") + ("l" if "ai-native" in r["groups"] else "")])
        for f in r["files"]:
            if re.search(r"[\t\n\r]", f["path"]):
                sys.exit(f"path with a tab or line break in {r['repo']}")
            files.append([r["repo"], f["path"], f["kind"], f["blob"], index[f["text_sha"]]])
    for g, rows in repos.items():
        write(f"repositories_{g}.tsv.xz", ["repo", "status", "commit", "same_commit_as", "registries", "flags"], rows)
    write("files.tsv.xz", ["repo", "path", "kind", "git_hash", "text"], files)
    write("texts.tsv.xz", ["text_sha", "chars", "pointer", "keywords", "final", "by", "dropped"], texts)


def load():
    """(repositories, texts) from the committed tables; every repository row carries its files."""
    lab = lambda s: dict(zip(RULES, map(int, s)))
    texts = []
    for t in read("texts.tsv.xz"):
        src = {r: "model" if t["by"] == "m" and r not in ("a", "a_cmd") else "kw" for r in RULES}
        texts.append({"text_sha": t["text_sha"], "chars": int(t["chars"]), "pointer": t["pointer"] == "1", "kw": lab(t["keywords"]),
                      "final": lab(t["final"]), "final_from": src, "model": t["by"] == "m", "model_name": MODEL if t["by"] == "m" else None,
                      "prompt_sha": PROMPT if t["by"] == "m" else None, "unverified": [x for x in t["dropped"].split(",") if x]})
    repos = {}
    for g in ("research", "general"):
        for r in read(f"repositories_{g}.tsv.xz"):
            repos[r["repo"]] = {**r, "group": g, "registries": r["registries"].split(","), "files": []}
    for f in read("files.tsv.xz"):
        repos[f["repo"]]["files"].append({"path": f["path"], "kind": f["kind"], "blob": f["git_hash"], "text": texts[int(f["text"])]})
    return [repos[k] for k in sorted(repos, key=str.lower)], texts


def is_root(f):
    """A root-level instruction file (or one in the folder its tool prescribes), or a file such a file points to."""
    return f["kind"] == "pointer_target" or f["kind"] == "core" and "/" not in re.sub(
        r"^\.(?:github|claude|gemini|junie|openhands/microagents)/", "", f["path"])


def any_of(files):
    return {x: int(any(f["text"]["final"][x] for f in files)) for x in RULES}


def unpack(a):
    os.makedirs(a.out, exist_ok=True)
    repos, texts = load()
    back = {v: k for k, v in STATUS.items()}
    with open(os.path.join(a.out, "labels.jsonl"), "w", encoding="utf-8") as fh:
        for t in texts:
            fh.write(json.dumps(t) + "\n")
    with open(os.path.join(a.out, "results.jsonl"), "w", encoding="utf-8") as fh:
        for r in repos:
            counted = [f for f in r["files"] if f["kind"] in COUNTED]
            row = {"repo": r["repo"], "host": "github.com", "groups": [r["group"]], "sources": r["registries"], "status": back.get(r["status"], r["status"]),
                   "head": r["commit"], "files": [{"path": f["path"], "kind": f["kind"], "blob": f["blob"], "text_sha": f["text"]["text_sha"]} for f in r["files"]],
                   "n_counted_files": len(counted)}
            if r["same_commit_as"]:
                row["duplicate_of"] = r["same_commit_as"]
            if counted:
                row.update(labels=any_of(counted), labels_root_only=any_of([f for f in counted if is_root(f)]),
                           stage2_complete=all(f["text"]["model"] or f["text"]["chars"] < 40 for f in counted))
            fh.write(json.dumps(row) + "\n")
    print(f"{len(repos)} repositories and {len(texts)} texts written to {a.out}")


def lists(a):
    """The same repositories as input for fetch.py, so that a later run asks about the same population."""
    os.makedirs(a.out, exist_ok=True)
    for g in ("research", "general"):
        n = 0
        with open(os.path.join(a.out, g + ".jsonl"), "w", encoding="utf-8") as fh:
            for r in read(f"repositories_{g}.tsv.xz"):
                fh.write(json.dumps({"repo": r["repo"], "group": g, "source": ";".join(r["registries"].split(","))}) + "\n")
                n += 1
        print(f"{g}.jsonl: {n} repositories")


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack"); p.add_argument("--data", required=True); p.add_argument("--lists", required=True)
    u = sub.add_parser("unpack"); u.add_argument("--out", required=True)
    l = sub.add_parser("lists"); l.add_argument("--out", required=True)
    args = ap.parse_args()
    {"pack": pack, "unpack": unpack, "lists": lists}[args.cmd](args)
