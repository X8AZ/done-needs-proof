"""Recount the open-bug list: python examples/open_bugs/recount.py

candidates.jsonl           one open bug per line. What came of them: README.md and recount_results.py.
candidates_2.jsonl         82 more, screened on 28 December 2026 and listed in the order worth trying.
policies.jsonl             one codebase per line: its stance on AI-assisted patches, quoted, with file and commit.
checked_and_dropped.jsonl  issue pages that were opened and left out, with the reason.
archive_search.json        which hours of GH Archive were searched for the reporters' own words, and what was found.

How the policies were found: contribution guides, agent files, policy files and pull request templates were searched by
script for terms about AI, and the passages found were read. "silent" means the search found no rule on AI-assisted
patches, not that every guide was read in full. Rules kept only on a web site or wiki can be missed.

reproduction: ready = the report has a self-contained script (nobody here has run it); needs_extra = it needs data or
another package; none = words only.

report_source says whether the text is the reporter's own or a summary by a page-reading model. The issue pages could
not be read directly, so open state and linked pull requests come from such a summary, on 27 December 2026.
"""
import collections
import json
import pathlib
import sys

HERE = pathlib.Path(__file__).resolve().parent


def load(name):
    return [json.loads(line) for line in (HERE / name).read_text(encoding="utf-8").splitlines()]


bugs, policies, dropped = load("candidates.jsonl"), load("policies.jsonl"), load("checked_and_dropped.jsonl")
per_codebase = collections.Counter(b["codebase"] for b in bugs)
stance = {p["codebase"]: p["policy_class"] for p in policies}
refused = [p["codebase"] for p in policies if p["policy_class"] in ("forbids", "rejects_this_kind")]


def count(key):
    return dict(collections.Counter(b[key] for b in bugs).most_common())


print("codebases with a recorded policy:", len(policies), dict(collections.Counter(stance.values()).most_common()))
print("codebases dropped by policy:", len(refused))
print("candidates:", len(bugs), "in", len(per_codebase), "codebases")
print("codebases by number of candidates:", dict(sorted(collections.Counter(per_codebase.values()).items())))
for key in ("reproduction", "policy_class", "difficulty_guess", "someone_offered_a_fix", "report_says_ai_helped"):
    print(f"{key}:", count(key))
print("report text is the original:", sum(b["report_source"].startswith("original") for b in bugs))
print("issue pages opened and dropped:", len(dropped))

problems = []
if max(per_codebase.values()) > 3:
    problems.append("more than 3 candidates in one codebase")
if len(per_codebase) < 45:
    problems.append("fewer than 45 codebases")
if len({b["link"] for b in bugs}) != len(bugs):
    problems.append("a bug is listed twice")
if {b["link"].lower() for b in bugs} & {f"https://github.com/{d['codebase']}/issues/{d['issue']}".lower() for d in dropped}:
    problems.append("a bug is both listed and dropped")
for bug in bugs:
    if stance.get(bug["codebase"]) != bug["policy_class"] or bug["codebase"] in refused:
        problems.append(f"policy mismatch: {bug['link']}")
    if bug["reproduction"] != "none" and not bug["snippet"]:
        problems.append(f"no snippet: {bug['link']}")
for policy in policies:
    if policy["policy_class"] != "silent" and not (policy["quote"] and policy["quote_file"]):
        problems.append(f"no quoted rule: {policy['codebase']}")
second = load("candidates_2.jsonl")
links = [b["link"].lower() for b in second]
print("second list:", len(second), "in", len({b["codebase"] for b in second}), "codebases")
print("first list, skipped after screening:", sum(bool(b.get("skip_reason")) for b in bugs))
if len(set(links)) != len(links) or set(links) & {b["link"].lower() for b in bugs}:
    problems.append("second list: a bug is listed twice")
if set(links) & {f"https://github.com/{d['codebase']}/issues/{d['issue']}".lower() for d in dropped}:
    problems.append("second list: a bug is both listed and dropped")
for bug in second:
    if stance.get(bug["codebase"]) != bug["policy_class"] or bug["codebase"] in refused or not bug["snippet"]:
        problems.append(f"second list, policy or snippet: {bug['link']}")
print("problems:", problems or "none")
sys.exit(bool(problems))
