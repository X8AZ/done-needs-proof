# done-needs-proof

A small, open tool and agent skill that make an AI coding agent's "done" mean something: every claim of done comes
with a command anyone can re-run, and work that can change results is reviewed by someone other than its author.

It is a working start on **Edinburgh pilot 4A, "Verification and validation skills for LLM coding agents in research
software"** (Edinburgh workshop report, [doi:10.5281/zenodo.20320884](https://doi.org/10.5281/zenodo.20320884)).

## Why

When the same AI writes the code and the tests, validation becomes circular. On the system this tool comes from,
four AI agents share one task board, and higher-risk work is re-checked by a different AI from the author. Over
four days (2026-11-24 to 2026-11-27) that reviewer rejected **50 of 83 hand-ins**. Agents also reported writing
9 files, 20 times in all, that are on neither disk nor in any git history. The fix is not a better agent; it is a
check the agent cannot grade itself.

Do not take those numbers on trust - that would be the same mistake. `examples/board_review_log.json` is the
board's review log, stripped to ticket ids and verdicts, so you can re-count them yourself:

```
python -c "import json;d=json.load(open('examples/board_review_log.json'));w=[r for r in d['rows'] if r['in_window']];print(len(w), sum(1 for r in w if r['verdict']!='approved'))"
```

Expected: `83 50`. The same file gives the ticket-level figure (47 tickets handed in; 27 of them were not approved at least once):

```
python -c "import json;d=json.load(open('examples/board_review_log.json'));w=[r for r in d['rows'] if r['in_window']];t={};[t.setdefault(r['ticket'],[]).append(r['verdict']) for r in w];print(len(t), sum(1 for v in t.values() if any(x!='approved' for x in v)))"
```

Expected: `47 27`. The file also carries all 96 decisions the board has ever recorded (59 not approved), labelled,
so a wider count gives a different number for a reason you can see rather than a discrepancy you have to guess at.

## What is here

| File | What it is |
|---|---|
| `AGENTS_SKILL.md` | The skill: rules to paste into AGENTS.md / CLAUDE.md / SKILL.md |
| `done_check.py` | The checker: re-runs every claim in `claims.json`; no dependencies beyond Python 3.9+ |
| `claims.json` | This repository's own claims about itself, checked the same way |
| `.github/workflows/done-check.yml` | Runs the checker on every pull request |
| `tests/` | Tests for the checker |
| `examples/lmfit_1072/` | Worked example: the method run once on a public research codebase, with its limits |
| `audit/` | An audit of 137,777 public repositories: what their agent instruction files say about proof ([results](audit/RESULTS.md)), with the tools and data |
| `examples/board_review_log.json` | The review log behind the numbers above, stripped to ticket ids and verdicts |

## Try it (2 minutes)

```
python done_check.py
```

Expected: `PASS 9   FAIL 0   UNVERIFIED 0   SKIPPED 0   TOTAL 9` and exit code 0 (about two minutes; needs `pytest`). Break something, for example
change an `expect` value in `claims.json`, and it fails with the reason. Two of those nine claims re-count the headline
numbers above, and three re-count the audit's figures, so the figure this project argues from is itself re-checked on every run.

A claim looks like this:

```json
{"id": "C-012", "claim": "Regridding keeps total mass within 0.1%",
 "cmd": "python -m pytest -q tests/test_regrid_mass.py", "expect_regex": "\\d+ passed",
 "reject_regex": "\\d+ (failed|error)", "author": "agent-claude", "reviewer": "agent-codex"}
```

## Status

Version 0.1, extracted from a working private system. Done: [an audit of public agent instruction files](audit/RESULTS.md) for what
they say about proof. Planned: a measured trial on three public research codebases (agents work real open issues with the skill off and on, graded by each repository's own held-out test suite), and published before/after results.

## Licence

Code: Apache-2.0 (`LICENSE`). Skill text and documentation: CC BY 4.0.
