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
`python examples/recount.py` prints all three counts and checks that this README states the same numbers.

## What is here

| File | What it is |
|---|---|
| `AGENTS_SKILL.md` | The skill: rules to paste into AGENTS.md / CLAUDE.md / SKILL.md |
| `done_check.py` | The checker: re-runs every claim in `claims.json`; one file, no dependencies beyond Python 3.9+ |
| `THREAT_MODEL.md` | Who the checker defends, what a PASS promises, and what it cannot promise |
| `claims.json` | This repository's own claims about itself, checked the same way |
| `.github/workflows/done-check.yml` | Runs the base branch's checker on every pull request (not yet run on GitHub) |
| `tests/test_done_check.py` | Tests for the checker |
| `tests/attacks/` | Every cheat found so far, as a regression suite, plus the ones known to still work |
| `CHECKER_RESULTS.md`, `MIGRATION.md` | Before and after the 0.2 rebuild and four rounds of attacks, with commands; how to move a 0.1 claims file over |
| `examples/lmfit_1072/` | Worked example: the method run once on a public research codebase, with its limits |
| `examples/board_review_log.json` | The review log behind the numbers above, stripped to ticket ids and verdicts |

## Try it (about 5 minutes)

```
python done_check.py --fast
```

Expected: seven lines that say `PASS` and which file turned the claim red, then
`PASS 7   FAIL 0   UNVERIFIED 0   SKIPPED 2   TOTAL 9` and exit code 2, because `--fast` skips the two slow claims and
a skipped claim is not a pass. Without `--fast` all nine run and the exit code is 0; the slow two are the attack
suites, and each claim runs at least three times, so allow most of a day on a small machine. Break something, for example change a number in the
README's headline, and the claim about it fails with the reason. Three of those claims re-count the
headline numbers above, so the figure this project argues from is itself re-checked on every run.

A claim looks like this:

```json
{"id": "C-012", "claim": "Regridding keeps total mass within 0.1%",
 "cmd": "python -m pytest -q tests/test_regrid_mass.py",
 "expect_tests": {"passed": 4},
 "control": {"file": "regrid.py", "find": "* weights", "replace": ""},
 "author": "agent-claude", "reviewer": "agent-codex"}
```

It passes only if all of this holds:

1. The command, run as one program with no shell, exits 0 and its summary says at least 4 tests passed and none
   failed, were skipped or were deselected.
2. **It has been seen red.** The checker applies the control (here: removes `* weights` from `regrid.py`), runs the
   command again, requires a test to fail, puts the text back with one comment added, and requires the claim to pass
   once more; then the file is put back exactly. A check that cannot fail does not pass, and neither does one that only
   notices that somebody touched the file.
3. The reviewer is confirmed by whoever runs the checker (`--approved-by agent-codex`), not by the claims file.

Other evidence keys: `expect` (one whole line of standard output), `expect_all` (several), `expect_regex` (a pattern
for one whole line), `expect_empty`. Whatever the evidence, a test summary in the output is read, and a skipped or failed
test in it has to be admitted in `expect_tests`; known failures are listed there by name. A control without
`find`/`replace` lets the checker choose the break: functions that do nothing, other numbers, or an empty file.

## If you are the reviewer

The author controls everything in the change, including its copy of `done_check.py`. So:

```
python /your/own/done_check.py --claims their_checkout/claims.json --list          # read what would run
python /your/own/done_check.py --claims their_checkout/claims.json \
       --baseline previous_checkout --author their-name --approved-by your-name    # run it
```

`--baseline` makes the checker list every claim that was removed or changed, and every test, or helper or data file a
test uses, that was edited since the previous version; those need your `--approved-by`. A PASS says which file turned
the check red ("red when regrid.py is edited"): look whether that file is what the sentence is about, because the
checker cannot. Exit code 0 means every claim passed; 1 means a claim
failed; 2 means something could not be checked. The commands are the author's code and run with your rights: see
`THREAT_MODEL.md` (N2) before running a stranger's claims, and for everything else a PASS does not tell you. The
short version: the checker shows that a check reproduces, can fail, and was not quietly weakened. It cannot show
that the check is a good test of the sentence. That part is still review.

## Status

Version 0.5.0. The checker was rebuilt after a red-team run found 39 ways to get a wrong verdict out of 0.1. Fresh
attackers then reported 16 attacks on the rebuilt version, and 60, 56 and 66 on the three versions after it; all of
them worked when they were reported. One is a limit of what a checker can know, the other 197 are closed. All of these
are regression tests, and the eight cheats known to still work are listed with the reason in
`tests/attacks/test_open.py` (see `CHECKER_RESULTS.md`). Nobody has attacked 0.5.0 yet: four rounds have each found more, so expect a fifth to. Not yet done: a real GitHub Actions run of the
workflow, and a run on Windows or macOS. Planned: an audit of public agent instruction files for what
they say about testing, a measured trial on three public research codebases (agents work real open issues with the skill off and on, graded by each repository's own held-out test suite), and published before/after results.

## Licence

Code: Apache-2.0 (`LICENSE`). Skill text and documentation: CC BY 4.0.
