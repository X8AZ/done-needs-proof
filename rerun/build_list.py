"""Build rerun/packages.jsonl: about 2,000 research packages chosen from registries, not memory.

Sources (each saved next to the cache so the list can be rebuilt offline):
  1 scientific-python SPEC core projects        raw.githubusercontent.com/scientific-python/specs  core-projects/*.md  (pypi: link)
  2 pyOpenSci peer-reviewed packages            raw.githubusercontent.com/pyOpenSci/pyopensci.github.io  data/packages.yml
  3 astropy affiliated packages                 raw.githubusercontent.com/astropy/astropy.github.com  affiliated/registry.json
  4 the 15,000 most-downloaded PyPI projects    raw.githubusercontent.com/hugovk/top-pypi-packages  top-pypi-packages.min.json
    kept when the latest release on PyPI declares a classifier starting with 'Topic :: Scientific/Engineering'
    or equal to 'Intended Audience :: Science/Research'; ranked by 30-day downloads.

Rule: every package from sources 1-3 that resolves to a PyPI project, then source 4 in download order until
the list holds TARGET packages. Dropped by rule (and counted): type-stub packages (types-*, *-stubs), projects
whose latest release has no files, projects PyPI does not know, and projects whose only matching classifier
is 'Topic :: Scientific/Engineering :: Artificial Intelligence' with no Science/Research audience (in the
top-15,000 these are mostly LLM service SDKs, not research software). 'joss_linked' is a flag, not a source:
the PyPI metadata of the release mentions joss.theoj.org or a 10.21105/joss DOI (joss.theoj.org itself is
not reachable from here).

usage: build_list.py fetch  --cache DIR [--interval 0.4]  # network: one pypi.org/pypi/<name>/json per candidate
       build_list.py select --cache DIR --out rerun/packages.jsonl [--target 2000]
"""
from __future__ import annotations

import argparse
import collections
import concurrent.futures as cf
import json
import random
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

RAW = "https://raw.githubusercontent.com/"
SOURCES = {
    "top-pypi-packages.min.json": RAW + "hugovk/top-pypi-packages/main/top-pypi-packages.min.json",
    "pyopensci-packages.yml": RAW + "pyOpenSci/pyopensci.github.io/main/data/packages.yml",
    "astropy-affiliated-registry.json": RAW + "astropy/astropy.github.com/main/affiliated/registry.json",
}
SP_CORE = ["astropy", "ipython", "matplotlib", "mne-python", "narwhals", "networkx", "numpy", "pandas", "pysal",
           "scikit-hep", "scikit-image", "scikit-learn", "scipy", "xarray", "zarr"]  # file names in specs/core-projects/
SCI_TOPIC = "Topic :: Scientific/Engineering"
SCI_AUDIENCE = "Intended Audience :: Science/Research"
AI_TOPIC = "Topic :: Scientific/Engineering :: Artificial Intelligence"
JOSS = re.compile(r"joss\.theoj\.org|10\.21105/joss", re.I)
REPO = re.compile(r"https?://(?:www\.)?(github\.com|gitlab\.com|codeberg\.org|bitbucket\.org)/([\w.-]+)/([\w.-]+)", re.I)
UA = {"User-Agent": "rerun-list-builder/0.1 (research software example re-run)"}
PACE = {"lock": threading.Lock(), "last": 0.0, "interval": 0.4}


def norm(name: str) -> str:
    return re.sub(r"[-_. ]+", "-", name.strip()).lower()


def get(url: str, tries: int = 4, patience: float = 3600.0) -> bytes | None:
    """GET with retries; None for 404. A 429 (rate limit, here usually the shared proxy's per-site budget) is
    waited out for up to `patience` seconds using Retry-After, and does not count as a try."""
    t0, i, err = time.time(), 0, None
    while i < tries:
        with PACE["lock"]:   # spread requests out: the proxy here refuses a site for an hour when it is hit too fast
            gap = PACE["interval"] - (time.time() - PACE["last"])
            if gap > 0:
                time.sleep(gap)
            PACE["last"] = time.time()
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60,
                                        context=ssl.create_default_context()) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            err = e
            if e.code == 429 and time.time() - t0 < patience:
                try:
                    wait = float(e.headers.get("Retry-After") or 30)
                except ValueError:
                    wait = 30.0
                time.sleep(max(wait, 240) + random.uniform(0.2, 30.0))
                continue
        except Exception as e:  # noqa: BLE001  (network errors are retried, then reported)
            err = e
        i += 1
        time.sleep(2 * i)
    raise RuntimeError(f"{url}: {err}")


def repo_link(info: dict) -> str:
    """First code-host link in the release metadata, preferring keys that say 'source' or 'repository'."""
    urls = dict(info.get("project_urls") or {})
    if info.get("home_page"):
        urls.setdefault("Homepage", info["home_page"])
    order = sorted(urls.items(), key=lambda kv: (0 if re.search(r"source|repo|code|github", kv[0], re.I) else
                                                 1 if re.search(r"home", kv[0], re.I) else 2, kv[0]))
    for _, u in order:
        m = REPO.search(u or "")
        if m and m.group(2).lower() not in ("sponsors", "orgs", "apps"):
            return f"https://{m.group(1).lower()}/{m.group(2)}/{re.sub(r'[.]git$', '', m.group(3))}"
    return ""


def trim(doc: dict) -> dict:
    """The part of pypi.org/pypi/<name>/json the selection needs (the README itself is re-read at run time)."""
    info = doc["info"]
    files = doc.get("urls") or []
    desc = info.get("description") or ""
    blob = desc + " " + json.dumps(info.get("project_urls") or {})
    return {
        "name": info["name"], "version": info["version"], "summary": info.get("summary") or "",
        "classifiers": info.get("classifiers") or [], "requires_python": info.get("requires_python") or "",
        "repository": repo_link(info), "yanked": bool(info.get("yanked")),
        "n_files": len(files), "has_sdist": any(f["packagetype"] == "sdist" for f in files),
        "has_wheel": any(f["packagetype"] == "bdist_wheel" for f in files),
        "upload_time": max((f.get("upload_time_iso_8601") or "" for f in files), default=""),
        "joss_linked": bool(JOSS.search(blob)),
        "readme_chars": len(desc), "readme_prompt_lines": len(re.findall(r"^\s*(?:>>>|In \[\d+\]:) ", desc, re.M)),
    }


def curated(cache: Path) -> dict[str, list[str]]:
    """PyPI name candidates from the three curated registries -> list of 'how chosen' labels."""
    out: dict[str, list[str]] = collections.defaultdict(list)
    for stem in SP_CORE:
        text = (cache / "sp-core" / f"{stem}.md").read_text(encoding="utf-8")
        m = re.search(r"^pypi:\s*https://pypi\.org/project/([\w.-]+)", text, re.M)
        if m:
            out[norm(m.group(1))].append("scientific-python core project")
    yml = (cache / "pyopensci-packages.yml").read_text(encoding="utf-8")
    for block in re.split(r"^- (?=package_name:)", yml, flags=re.M)[1:]:
        name = re.search(r"package_name:\s*(.+)", block).group(1).strip().strip("'\"")
        repo = re.search(r"^  repository_link:\s*(\S+)", block, re.M)
        cands = {norm(name)}
        if repo:
            cands.add(norm(repo.group(1).rstrip("/").split("/")[-1]))
        for c in cands:  # the registry does not give the PyPI name; both guesses are checked against PyPI's repo link
            out[c].append("pyOpenSci peer-reviewed|" + (repo.group(1).rstrip("/") if repo else ""))
    for p in json.loads((cache / "astropy-affiliated-registry.json").read_text(encoding="utf-8"))["packages"]:
        if p.get("pypi_name"):
            out[norm(p["pypi_name"])].append("astropy affiliated package")
    return out


def fetch(cache: Path, threads: int) -> None:
    cache.mkdir(parents=True, exist_ok=True)
    (cache / "sp-core").mkdir(exist_ok=True)
    (cache / "meta").mkdir(exist_ok=True)
    for fn, url in SOURCES.items():
        if not (cache / fn).exists():
            (cache / fn).write_bytes(get(url))
    for stem in SP_CORE:
        p = cache / "sp-core" / f"{stem}.md"
        if not p.exists():
            p.write_bytes(get(RAW + f"scientific-python/specs/main/core-projects/{stem}.md"))
    top = json.loads((cache / "top-pypi-packages.min.json").read_text())
    names = list(dict.fromkeys(list(curated(cache)) + [norm(r["project"]) for r in top["rows"]]))
    todo = [n for n in names if not (cache / "meta" / f"{n}.json").exists()]
    print(f"{len(names)} candidates, {len(todo)} to fetch", flush=True)

    def one(n: str) -> str:
        raw = get(f"https://pypi.org/pypi/{n}/json")
        rec = {"missing": True, "name": n} if raw is None else trim(json.loads(raw))
        tmp = cache / "meta" / f"{n}.json.tmp"
        tmp.write_text(json.dumps(rec))
        tmp.rename(cache / "meta" / f"{n}.json")
        return n

    done = 0
    with cf.ThreadPoolExecutor(threads) as ex:
        for f in cf.as_completed([ex.submit(one, n) for n in todo]):
            try:
                f.result()
            except Exception as e:  # noqa: BLE001
                print("FETCH FAILED", e, file=sys.stderr)
            done += 1
            if done % 1000 == 0:
                print(f"  {done}/{len(todo)}", flush=True)


def select(cache: Path, out: Path, target: int) -> None:
    top = json.loads((cache / "top-pypi-packages.min.json").read_text())
    rank = {norm(r["project"]): (i + 1, r["download_count"]) for i, r in enumerate(top["rows"])}
    cur = curated(cache)
    meta = {}
    for n in list(cur) + list(rank):
        p = cache / "meta" / f"{n}.json"
        if p.exists():
            meta[n] = json.loads(p.read_text())
    dropped = collections.Counter()
    rows, seen = [], set()

    def usable(n: str) -> bool:
        m = meta.get(n)
        if m is None:
            dropped["metadata not fetched"] += 1
        elif m.get("missing"):
            dropped["not on PyPI under that name"] += 1
        elif re.match(r"types-", n) or n.endswith("-stubs"):
            dropped["type-stub package"] += 1
        elif m["n_files"] == 0 or m["yanked"]:
            dropped["latest release has no files or is yanked"] += 1
        else:
            return True
        return False

    def add(n: str, how: list[str]) -> None:
        m = meta[n]
        matched = [c for c in m["classifiers"] if c.startswith(SCI_TOPIC) or c == SCI_AUDIENCE]
        r = rank.get(n)
        rows.append({
            "name": m["name"], "version": m["version"], "how_chosen": how,
            "repository": m["repository"], "download_rank": r[0] if r else None,
            "downloads_30d": r[1] if r else None, "classifiers_matched": matched,
            "joss_linked": m["joss_linked"], "requires_python": m["requires_python"],
            "has_sdist": m["has_sdist"], "has_wheel": m["has_wheel"], "release_uploaded": m["upload_time"],
            "summary": m["summary"][:200],
        })
        seen.add(n)

    for n, labels in sorted(cur.items()):
        how = []
        for lab in labels:
            if lab.startswith("pyOpenSci"):
                lab, repo = lab.split("|")
                m = meta.get(n)  # accept the name guess only when PyPI's repository link agrees with the registry's
                if not m or m.get("missing") or norm(m["repository"].split("/")[-1]) != norm(repo.split("/")[-1]) \
                        or m["repository"].lower().split("/")[-2:] != repo.lower().split("/")[-2:]:
                    dropped["pyOpenSci entry: no PyPI project with the same repository link"] += 1
                    continue
            how.append(lab)
        if how and n not in seen and usable(n):
            add(n, sorted(set(how)))
    n_curated = len(rows)
    n_classified = 0
    for n, _ in sorted(rank.items(), key=lambda kv: kv[1][0]):
        m = meta.get(n)
        if not m or m.get("missing"):
            dropped["metadata not fetched" if not m else "not on PyPI under that name"] += 1
            continue
        matched = [c for c in m["classifiers"] if c.startswith(SCI_TOPIC) or c == SCI_AUDIENCE]
        if not matched:
            continue
        n_classified += 1
        if all(c == AI_TOPIC for c in matched) and n not in seen:
            dropped["only research classifier is the Artificial Intelligence topic (mostly LLM service SDKs)"] += 1
            continue
        label = "PyPI research classifier, top-15000 by downloads"
        if n in seen:
            next(r for r in rows if norm(r["name"]) == n)["how_chosen"].append(label)
            continue
        if len(rows) >= target or not usable(n):
            continue
        add(n, [label])
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    note = {
        "built_utc": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime()), "target": target, "packages": len(rows),
        "top_pypi_packages_last_update": top["last_update"], "top_pypi_rows": len(top["rows"]),
        "from_curated_registries": n_curated,
        "top15000_with_research_classifier": n_classified,
        "lowest_download_rank_included": max((r["download_rank"] or 0) for r in rows),
        "how_chosen_counts": dict(collections.Counter(h for r in rows for h in r["how_chosen"])),
        "joss_linked": sum(r["joss_linked"] for r in rows), "dropped_by_rule": dict(dropped),
        "with_repository_link": sum(bool(r["repository"]) for r in rows),
    }
    (out.parent / "packages.meta.json").write_text(json.dumps(note, indent=1) + "\n")
    print(json.dumps(note, indent=1))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("mode", choices=["fetch", "select"])
    ap.add_argument("--cache", type=Path, required=True)
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "packages.jsonl")
    ap.add_argument("--target", type=int, default=2000)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--interval", type=float, default=0.4, help="seconds between requests to PyPI")
    a = ap.parse_args()
    PACE["interval"] = a.interval
    fetch(a.cache, a.threads) if a.mode == "fetch" else select(a.cache, a.out, a.target)
