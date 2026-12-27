#!/usr/bin/env python3
"""Mine SWE-bench-style task candidates from git history.

A candidate = non-merge commit in the last 24 months whose message looks like a
bug fix (fix/bug/closes #N/fixes #N/resolves #N) and that touches BOTH a
non-test Python source file and a test file, with <= 5 source files.

Usage: mine_tasks.py REPOS_DIR OUT_JSONL [SINCE]
"""
import json
import re
import subprocess
import sys
from pathlib import Path

MSG = re.compile(r"\b(fix(es|ed|ing)?|bug(s|fix)?|(close[sd]?|resolve[sd]?)\s+#\d+)\b", re.I)
TEST = re.compile(r"(^|/)(tests?|testing)/|(^|/)test_[^/]*\.py$|_test\.py$|(^|/)conftest\.py$")
SKIP = re.compile(r"(^|/)(docs?|doc|examples?|changelog|changes|whatsnew|release|\.github|benchmarks?|asv_bench)(/|$)", re.I)
MAX_SRC = 5


def mine(repo: Path, since: str):
    out = subprocess.run(
        ["git", "-C", str(repo), "log", "--no-merges", f"--since={since}",
         "--name-only", "--format=%x01%H%x02%P%x02%cI%x02%s%x02%b%x03"],
        capture_output=True, text=True, errors="replace", check=True).stdout
    n_commits = 0
    n_fixmsg = 0
    for chunk in out.split("\x01")[1:]:
        n_commits += 1
        head, _, files = chunk.partition("\x03")
        sha, parents, date, subject, body = (head.split("\x02") + [""] * 5)[:5]
        if not MSG.search(subject + "\n" + body):
            continue
        n_fixmsg += 1
        files = [f for f in files.strip().splitlines() if f.strip()]
        tests = [f for f in files if TEST.search(f) and f.endswith(".py")]
        src = [f for f in files if f.endswith(".py") and not TEST.search(f) and not SKIP.search(f)]
        if not tests or not src or len(src) > MAX_SRC:
            continue
        yield {"repo": repo.name.replace("_", "/", 1), "sha": sha, "parent": parents.split()[0] if parents else None,
               "date": date, "subject": subject, "body": body.strip()[:2000],
               "issue_refs": sorted(set(re.findall(r"#(\d+)", subject + " " + body))),
               "src_files": src, "test_files": tests, "files": files}
    mine.stats = (n_commits, n_fixmsg)


def main():
    repos_dir, out_path = Path(sys.argv[1]), Path(sys.argv[2])
    since = sys.argv[3] if len(sys.argv) > 3 else "24 months ago"
    summary = {}
    with out_path.open("w") as fh:
        for repo in sorted(p for p in repos_dir.iterdir() if (p / ".git").exists()):
            try:
                tasks = list(mine(repo, since))
            except subprocess.CalledProcessError as e:
                summary[repo.name] = {"error": e.stderr[-200:]}
                continue
            for t in tasks:
                fh.write(json.dumps(t) + "\n")
            n_commits, n_fix = mine.stats
            summary[repo.name] = {"commits_24mo": n_commits, "fix_message": n_fix, "tasks": len(tasks),
                                  "tasks_1_src_file": sum(len(t["src_files"]) == 1 for t in tasks)}
    total = sum(v.get("tasks", 0) for v in summary.values())
    summary["_total"] = total
    out_path.with_suffix(".summary.json").write_text(json.dumps(summary, indent=1))
    for k, v in summary.items():
        print(k, v)


if __name__ == "__main__":
    main()
