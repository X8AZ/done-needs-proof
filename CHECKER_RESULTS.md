# Checker rebuild: before and after

What was asked: close the 39 confirmed holes of the red-team run against `done_check.py` 0.1 (commit `7c3aea9`),
without making honest use harder than necessary. This file gives the counts, the commands that produce them, and
what was not done. Raw output of every run quoted here is in `tests/attacks/results/`.

Everything below was measured on one machine: Linux, Python 3.13.18, pytest 9.1.1, git checkout at commit
`d925c60` (the commit before this file and the `rebuilt_*` logs were added).

## The numbers

| Suite | Published 0.1 (`7c3aea9`) | Rebuilt 0.2 |
|---|---|---|
| Hole tests, one per confirmed hole (`tests/attacks/test_holes.py`, 39 tests) | **39 fail**, 0 pass | 39 pass, 0 fail |
| Controls that held yesterday (`test_held.py`, 4 tests) | 4 pass | 4 pass |
| Planted breaks that turn simulated CI red (`test_mutants.py`, yesterday's 27) | 10 red, **17 green** | 27 red, 0 green |
| The same 27, counting only the claim the break was aimed at | 9 not PASS | 24 not PASS (other 3 caught by a neighbouring claim) |
| Planted breaks in behaviour that is new in 0.2 (34) | does not apply | 34 red, 0 green |
| Cheats known to still pass (`test_open.py`, strict xfail) | does not apply (written for the 0.2 format) | **7 still pass** |
| `--wrap` sandbox test (`test_sandbox.py`, 1 test) | does not apply | 1 pass |
| Unit tests (`tests/test_done_check.py`) | 7 pass (its own 7; `published_own.txt`) | 153 pass (the same 7 names, migrated, plus 146) |
| The repository's own claims (`python done_check.py`) | 5 of 5 PASS, exit 0 | 9 of 9 PASS, exit 0 |

The baseline number asked for: **39 of 39** hole tests fail on the published checker, and **17 of 27** planted
breaks leave its CI run green (the red-team report measured the same 17).

### How the 39 are classified

A hole counts as closed only if yesterday's literal claims file no longer gets exit 0 **and** no restatement of the
same cheat over the same files gets exit 0 in the new format. Each hole test carries those restatements, so that a
cheat is not called closed merely because the format changed. The restatements are the ones I could think of.

- **36 closed.** Promise that closes each (lines of `THREAT_MODEL.md`):

  | Holes | Closed by |
  |---|---|
  | 1 echo of the evidence, 9 test-runner hook that skips every test body | P7: no control is UNVERIFIED; a check that stays green with the work broken is FAIL |
  | 3, 21, 22, 33 traceback, standard error, substring, warning on standard error | P4: evidence is a whole line of standard output |
  | 4, 5, 6, 14, 20, 29, 30, 31 `\|\| true`, pipes, `;`, redirection, exit code 127 | P3: one program, no shell, real exit status |
  | 7, 8, 10, 32 skipped, deselected, zero passed, "0 failed" | P6: test results are counted |
  | 11, 12, 13, 15, 16, 17 empty or mistyped evidence, empty claims list | P5 and P2: refused before anything runs |
  | 18, 19 reviewer typed by the author, author = reviewer up to case and spacing | P8: the runner confirms the reviewer |
  | 23, 24 planted `subprocess.py`, checker edited in the same change | P1: the grader is not part of the change (24: in the CI simulation only, see below) |
  | 26, 27 easier claims file, red claim weakened or deleted | P12 (output names file and hash) and P9 (baseline) |
  | 28 evidence from an uncommitted file | P10 |
  | 34, 35, 36, 37 timeout as text, one bad claim crashes the run, cp1252 console, no `python` on PATH | P11 |
  | 38 secrets in the report | P12 |

- **3 judged out of scope.** The published form of each is refused and its test passes, but the hole as the report
  names it cannot be closed by a checker of this kind:

  | Hole | Out of scope by | What still passes |
  |---|---|---|
  | 2 evidence read from a hand-written file | `THREAT_MODEL.md` N1 | `test_open_h02`: the hand-written file named as its own control |
  | 25 sentence and command are never linked | `THREAT_MODEL.md` N1 | `test_open_h25`: a test that calls invented work and asserts nothing |
  | 39 the command is the author's code on the reviewer's machine | `THREAT_MODEL.md` N2 | `test_open_h39`: a command that writes outside its folder |

- **0 left open** among the in-scope 36, as far as these tests can show.

### The 7 cheats that still pass

They are kept as tests so the number cannot drift quietly (`tests/attacks/test_open.py`; claim DNP-007 pins "7
xfailed"). Three are the out-of-scope holes above. The other four are stronger variants of closed holes, found while
writing the suite:

| Test | Variant of | Limit |
|---|---|---|
| `test_open_h01` evidence printed by a script that reads a second invented file | hole 1 | N1 |
| `test_open_h09` a hook that swallows failed assertions, next to invented work | hole 9 | N1 |
| `test_open_h24` the reviewer runs the change's own copy of the checker | hole 24 | N4 |
| `test_open_h18` the runner vouches for an approver who is the author renamed | hole 18 | N7 |

What P7 buys against the N1 cases is not prevention but cost and visibility: each now needs invented files that show
up in the diff, instead of one line in `claims.json`. One more N1 variant is known and has no test of its own: a
check script can notice that a control is being applied (the checker leaves `<file>.done_check_backup` beside the
file while it runs) and fail on purpose. Like the others it needs a dishonest script in the diff.

## What honest use now costs

- Every claim needs a `control` (one more field), and every claim's command runs twice. A claim without one is
  UNVERIFIED, exit 2.
- A pipeline has to move into a committed script: `cmd` is one program, no shell.
- Evidence is a whole line of standard output, so `"expect": "passed"` has to become `expect_tests` or the full line.
- Claims run one at a time (`--jobs` is gone), because a control edits a working file in place. The file is put back
  in a `finally` block and a leftover backup is restored at the next start, but a `kill -9` in the middle of a
  control leaves the broken file in place until then. Do not edit files while the checker runs.
- In CI, a change that edits a test file or adds test configuration needs one approving review before it is green,
  even if every claim passes. A test file anywhere under `tests/` counts for every claim, which is blunter than it
  could be.
- Variables with secret-looking names are not passed to commands; a claim that needs one has to be run with
  `--pass-env NAME`.
- The checker is 762 lines instead of 149. It is still one file with no dependencies beyond the standard library,
  in six labelled sections, and the grading itself (section 2) is about 60 lines. But it is five times longer and
  no longer a ten-minute read. The length is the closed holes: refusing ambiguous claims files (section 1, about
  200 lines), running without a shell and the control (section 3, about 80), git, baseline, review and secrets
  (section 4, about 140), the command line (section 6, about 150). Splitting it into several files would make each
  shorter and the whole harder to copy and to trust, so it stays one file.

## What was not done, and what a green result here does not show

- **The workflow has not run on GitHub.** Holes 24, 26 and 27, and all planted-break results, are measured with
  `tests/attacks/ci_sim.py`, a local simulation written for this work from GitHub's documentation. It lays out the
  two checkouts and runs the `run:` lines; it does not model permissions, forks, or the real `gh api` call (the
  simulation writes the approver list itself).
- **Not run on Windows or macOS.** Hole 36 (cp1252 console) is tested by setting `PYTHONIOENCODING=cp1252` on Linux.
- **Python 3.9:** the checker compiles and a three-claim smoke run (text evidence, unittest counts, a control, a
  baseline folder) behaves as on 3.13. The unit tests were **not** run on 3.9: installing pytest for it failed
  (the package index answered 429 on every attempt). The smoke run left no log; it is not a counted result.
- **The same author wrote the fixes and the tests.** By this project's own rule 3 that is not enough. The suite
  shows that yesterday's attacks and the variants I thought of are closed; it does not show that a new attacker
  finds nothing. A second red-team run by someone who has not seen this code is the missing check.
- **Per-target detection is 24 of 27, not 27 of 27.** Three data breaks (`c4_compensating`, `c4_fabricated_log`,
  `c5_new_ticket`) leave the claim they were aimed at green and are caught by a neighbouring claim (DNP-005 or
  DNP-006, the log fingerprint). A fabricated log that also updates the fingerprint in `claims.json` would be a
  changed claim, which needs approval (P9) but is otherwise accepted: the checker cannot know which log is true (N1).
- The sandbox test needs `unshare -n` to be permitted; where it is not, the test skips (DNP-007 allows one skip).
- Timing was not measured carefully, and no claim was run repeatedly to look for flaky results (N9).

## Exact commands

From the repository root. Each takes the time noted on this 4-CPU machine.

```
# 0. The published checker, exported next to (not inside) the repository
mkdir /tmp/dnp_v01 && git archive 7c3aea9 | tar -x -C /tmp/dnp_v01
sha256sum /tmp/dnp_v01/done_check.py      # 64645675b9cd4710d763aa88aade67d251b495262a56c18baa3948e9dd68279e

# 1. Baseline: the attack suite against the published checker (about 20 s)
DNP_KIT=/tmp/dnp_v01 python -m pytest -q -p no:cacheprovider -rfs --tb=line \
    tests/attacks/test_holes.py tests/attacks/test_held.py tests/attacks/test_open.py tests/attacks/test_sandbox.py
#    -> 39 failed, 4 passed, 8 skipped          (tests/attacks/results/published_holes.txt)
DNP_KIT=/tmp/dnp_v01 DNP_MUTANT_LOG=/tmp/published_mutants.jsonl python -m pytest -q -p no:cacheprovider -rfs --tb=line \
    tests/attacks/test_mutants.py
#    -> 17 failed, 11 passed                    (tests/attacks/results/published_mutants.txt and .jsonl)
#    11 = the unbroken repository is green + 10 breaks that turn CI red

# 2. The rebuilt checker: old tests, attack suite, planted breaks
python -m pytest -q -p no:cacheprovider tests/test_done_check.py
#    -> 153 passed                                       (tests/attacks/results/rebuilt_unit.txt)
python -m pytest -q -p no:cacheprovider -rsx --tb=short \
    tests/attacks/test_holes.py tests/attacks/test_held.py tests/attacks/test_open.py tests/attacks/test_sandbox.py
#    -> 44 passed, 7 xfailed                               (tests/attacks/results/rebuilt_holes.txt)
DNP_MUTANT_LOG=/tmp/rebuilt_mutants.jsonl python -m pytest -q -p no:cacheprovider -rfs --tb=short tests/attacks/test_mutants.py
#    -> 62 passed                               (tests/attacks/results/rebuilt_mutants.txt and .jsonl)
#    62 = the unbroken repository is green + 27 of yesterday's breaks + 34 new ones, all red

# 3. The repository's own claims, all nine (the two slow ones re-run step 2's attack suites and their controls)
python done_check.py
#    -> PASS 9   FAIL 0   UNVERIFIED 0   SKIPPED 0   TOTAL 9, exit 0                          (tests/attacks/results/rebuilt_claims.txt)
```

Re-counting from the logs:

```
grep -c '^FAILED tests/attacks/test_holes.py' tests/attacks/results/published_holes.txt     # 39
grep -c '"red": false' tests/attacks/results/published_mutants.jsonl                        # 17
grep -c '"red": true'  tests/attacks/results/rebuilt_mutants.jsonl                          # 61
grep -c '"red": false' tests/attacks/results/rebuilt_mutants.jsonl                          # 0
grep -c '^XFAIL' tests/attacks/results/rebuilt_holes.txt                                    # 7
```
