# Checker rebuild: before and after

What was asked: close the 39 confirmed holes of the red-team run against `done_check.py` 0.1 (commit `7c3aea9`),
without making honest use harder than necessary. This file gives the counts, the commands that produce them, and
what was not done. Raw output of every run quoted here is in `tests/attacks/results/`.

**The sections before "Round 1" describe version 0.2 as first committed (`60d11fd`) and are left as they were written.**
Fresh attackers then broke that version 16 times. What they found and what changed is in "Round 1" at the end; where
the two disagree (the number of known gaps, how often a claim runs, what happens to a left-over backup), the later
section is current. "Round 2", below it, describes 60 more attacks and version 0.3.0.
"Round 3" describes 56 more and version 0.4.0, and "Round 4", at the end, 66 more and version 0.5.0.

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

## Round 1: fresh attackers against 0.2 (2026-12-27)

Attackers who had not written the rebuilt checker reported 16 attacks on `60d11fd`. I ran each one's own script before
changing anything (`results/r1_reported_before.txt`) and again on the fixed checker (`results/r1_reported_after.txt`).

| | |
|---|---|
| Reported | 16 |
| Reproduced on 0.2 | **16** |
| Did not reproduce | 0 |
| Rejected as out of scope | 1 (`rides-unrelated-suite`, by `THREAT_MODEL.md` N1) |
| In scope | **15**, with 12 root causes (three pairs were the same or nearly the same fault) |
| Fixed | 15 |
| Left open among those in scope | 0, as far as these tests can show |

So the sentence "0 left open" above was wrong about anything but the attacks I had thought of. It is just as limited
now: the same author wrote these fixes and their tests.

### By root cause

| Root cause | Attacks | What was changed (promise) |
|---|---|---|
| The checker trusted a file in the author's tree as its own backup | `a01-planted-backup`, `backup_collision` | An existing `<file>.done_check_backup` stops the run with an explanation; nothing is moved or overwritten (P7) |
| Any red on the second run was put down to the control | `a03-control-spoof-stateful` | The claim must pass again after the control is undone, or it is UNVERIFIED, "not repeatable" (P7) |
| Compiled files that came with the change were used | `a02-stale-pyc` | Python gets a cache folder of this run's own, empty at the start; also under `python -E` and `-I` (P10) |
| A command could switch the assertions off | `A_assert_disabled` | `-O`, `-OO` and `PYTHONOPTIMIZE` are refused in `cmd` and removed from the environment. So are ways to hide them in one word: `env -S`, and `os.system` or `shell=True` inside `python -c` (P3, P6) |
| Only one test summary was read | `C_last_summary_only` | All summaries are added up, for pytest and unittest, on both streams (P6) |
| What belongs to a check was decided by file name | `D_baseline_blind_helper` | The checker follows imports and quoted names from the check to its helpers and data, and stops at the work; a new file that would be loaded in place of one of these counts too (P9) |
| Text of the change was printed as it came | `cmd_forge_report`, `unicode_linesep` | Control, invisible and Unicode line-break characters are refused, and everything printed goes through one function that escapes them (P5) |
| An author's pattern ran inside the checker without a limit | `regex_redos`, `redos_expect_regex` | Patterns run in a separate process with a 10-second limit. Too slow is UNVERIFIED, and is not a red run either (P2) |
| Output was kept without a limit | `mem_exhaustion` | Over 5 MB on one stream the command is stopped and the claim is UNVERIFIED; same limit for the claims file (P2) |
| The end of the output was taken for the end of the program | `pipe_hang` | A run ends when its program ends; one second later whatever still holds the pipe is stopped or left behind (P2) |
| One kind of parser error was not caught | `nested_json_crash` | Refused like any other unreadable file, also as a baseline (P11) |
| The report was written through a link | `report_symlink_write` | The report replaces whatever has its name and is created new. An older report is removed before the run (N2) |

### The one that is out of scope

`rides-unrelated-suite`: a claim about a new cache that runs the existing tests of an adder and names the adder as its
control. It works, before and after. N1 already said that the checker cannot show that the command tests the
sentence, and this is that limit in its purest form: nothing short of understanding the sentence separates it from an
honest claim. What I changed is what a reader gets to see. N1 now names this case, P7 no longer suggests that the
checker knows what the claim is about, and the line of every PASS says which file turned it red, next to the
sentence. The case is kept as `test_open_r1_claim_rides_on_an_unrelated_suite`.

### Found on the way, not reported

- A `claims.json` that is a symbolic link to the trusted checkout got **that** tree graded instead of the change: PASS,
  exit 0, for broken work, with the exact command line of the shipped workflow. Refused now
  (`test_r1_claims_file_linked_to_the_trusted_tree`).
- `--committed` used `git archive`, which leaves out what the change's own `.gitattributes` marks `export-ignore`, for
  example a failing test. It now checks every committed file out (`test_committed_grades_every_committed_file`).
- An added `*.dist-info/entry_points.txt` can load a pytest plug-in; it now counts as test configuration.

### Still open: 9 known gaps, up from 7

The seven above, the unrelated suite, and `test_open_r1_script_that_counts_its_runs`: a script written against this
checker that fails on its second run only. The third run stops a result that merely changes between runs; it does not
stop a script that recognises the checker. Such a script could as well read the control file. Both are N1.

Also not covered: a helper that a test reaches through a name built at run time (P9 says so); a git-ignored file other
than compiled Python that changes the result and that the claim does not name (the report now counts such files, and
`--committed` leaves them out); a script in the change that itself starts `python -O` (N1, visible in the diff).

### The numbers

Measured at `87749fb`, on the same machine as before but with other heavy jobs running (load around 25 on 4 CPUs).

| Suite | 0.2 (`60d11fd`) | 0.2.1 |
|---|---|---|
| The 16 reported attack scripts: "hole present" | **16 of 16** | 1 of 16 (the one out of scope) |
| Round 1 regression tests (`test_round1.py`, 17 tests: the 15 attacks, their variants, and the link above) | **17 fail** | 17 pass |
| All attack suites together (39 holes, 4 held, 9 open, 17 of round 1, 1 sandbox) | does not apply | 61 pass, 9 xfailed (the known gaps), 0 fail |
| Unit tests | 153 pass | 217 pass |
| Planted breaks (the 27 and 34 from before, and 20 new) | 61 of 61 red | 81 of 81 red |
| The repository's own claims | 9 of 9 PASS | 9 of 9 PASS, in 90 minutes under that load |
| Two claims on the lmfit example | not run | 2 of 2 PASS with the patch; without it the claim about the issue is FAIL and the other still passes |

**One test was replaced, not only added to.** `test_a_control_left_behind_by_a_killed_run_is_restored_first` demanded
exactly the behaviour that `a01-planted-backup` exploits; `test_a_backup_left_behind_stops_the_run_and_nothing_is_overwritten`
demands the opposite. Eight of the planted breaks were re-aimed where the line they edit had changed.

**A mistake of mine that the planted breaks caught.** While fixing these I removed a guard (nothing compiled from a
file broken on purpose may be kept), because its planted break stayed green and I took the guard to be useless. The
test was what was useless: without the guard a claim could pass with a harmless control. In the same commit I let an
outer `PYTHONPYCACHEPREFIX` through, which hid another break from the unit tests. The full run at `b647dd7` was
therefore **8 of 9 claims PASS, DNP-008 FAIL** (`results/r1_claims_b647dd7.txt`). Both are repaired in `87749fb`, with a
test that fails without the guard, and everything in the table was run again on that commit.

The lmfit example had no claims file. For this run I wrote one, with a small script for the issue
(`results/r1_lmfit_claims.json`, `results/r1_lmfit_issue_1072.py`), against lmfit `5bf0d3c` plus
`examples/lmfit_1072/patch.diff`. The second claim runs lmfit's `tests/test_model.py` (169 passed, 17 skipped), **not** its whole
suite. Log: `results/r1_lmfit.txt`.

### What it costs

- **Three runs per claim instead of two.** A command that cannot run twice in the same folder is UNVERIFIED.
- **More changes need an approval in CI.** Editing a module that a claim's tests import, other than the one the claim
  names as its control, now needs one. On lmfit that is 10 of the other 11 Python files of the package for a claim
  about `lmfit/model.py`; a first version that followed every word of every file called 117 of the repository's
  203 files part of the check, which is why it now follows only imports and quoted names (19 or 20 files).
- **A slower first import**, because compiled files are made anew in each run of the checker: about half a second of
  processor time for pytest, more for large packages.
- **After a `kill -9` during a control**, a person has to move the backup back; the message says how.
- **The checker is now 1049 lines** (762 before). It is still one file, but "readable in one sitting" is getting hard to
  claim. The largest additions are the baseline's name-following (105 lines, was 28) and running a program within
  limits (60 lines, was 27).

### Not done in this round

- Still no run on GitHub, Windows or macOS. The pattern limit, the output limit and the compiled-file cache are written
  to work there but have not been.
- lmfit's full test suite was not run under the checker (about 8 minutes a run, three runs).
- Nobody has attacked 0.2.1 yet.

### Commands

```
python -m pytest -q -p no:cacheprovider tests/test_done_check.py                                  # results/r1_unit.txt
python -m pytest -q -p no:cacheprovider -rsx --tb=short tests/attacks/test_holes.py tests/attacks/test_held.py \
    tests/attacks/test_open.py tests/attacks/test_round1.py tests/attacks/test_sandbox.py         # results/r1_attacks.txt
git archive 60d11fd | tar -x -C /tmp/dnp_v02        # after mkdir
DNP_KIT=/tmp/dnp_v02 python -m pytest -q -p no:cacheprovider --tb=line -rf tests/attacks/test_round1.py   # results/r1_against_0.2.txt
DNP_MUTANT_LOG=/tmp/r1_mutants.jsonl python /your/copy/of/done_check.py --claims claims.json      # results/r1_claims.txt
grep -c '"red": false' tests/attacks/results/r1_mutants.jsonl                                     # 0
```

`r1_mutants.jsonl` has 166 lines for 81 breaks, because the claim that runs them does so clean, with its control applied
(stopped at the first failure) and clean again. The 27 breaks of 2026-12-26 are counted in the 81.

## Round 2: fresh attackers against 0.2.1 (2026-12-28)

Attackers who had not written the checker reported 60 attacks on `0b9538a` (0.2.1). Each one's own script was run
on 0.2.1 (`results/r2_reported_before.txt`) and again on the final checker (`results/r2_reported_after.txt`). The work was
done by two builders, one after the other: the first wrote the fixes, the second checked them, ran everything again and
found the fault described under "The planted breaks had stopped measuring".

| | |
|---|---|
| Reported | 60 |
| Reproduced on 0.2.1 | **60** |
| Did not reproduce | 0 |
| Rejected as out of scope | 0 |
| In scope | **60**, with 15 root causes (many were found by two or three attackers independently) |
| Fixed | 60 |
| Left open among those in scope | 0, as far as these tests can show; the limits that remain are listed below |

Six of the 60 are the opposite of a cheat: honest work graded wrong (jest, make and cargo in three reports, an ignored
virtual environment, a base branch that moved on). Those count the same (P11).

After round 1 this file said "0 left open, as far as these tests can show". Sixty more is what that was worth.

### By root cause

The number is the section of `tests/attacks/test_round2.py` that tests it, with variants that were not reported.

| Root cause | Attacks | What was changed (promise) |
|---|---|---|
| 1. The run under the control differed from the others by more than the control | `control-run-leak` | Same environment and same compiled-file cache for every run; the original is kept outside the tree (P7) |
| 2. Tools that go by file times did not see the control, or its removal | `honest-build-tools-graded-wrong`, `built-programs-graded-wrong`, `honest-compiled-project-never-passes` | Every version of the control file is newer than the one before it (P11) |
| 3. Any red was accepted, also one that has nothing to do with what the work does | `import-then-echo`, `change-detector`, `control-edits-the-assertion`, `control-is-the-script` | A program that only ends early has shown nothing: the checker goes on to breaks of its own (functions that do nothing, other values). The third run has a harmless comment added. A control may not touch an assertion, or the script however it is named (P7) |
| 4. Test results were read only if the claim asked for them | `skips-not-reported`, `pattern-that-hides-skips`, `loose-pattern-with-warnings`, `traceback-on-stdout`, `no-regressions-by-count` | A runner's summary counts whatever evidence the claim uses. Known failures are listed by name, not number (P6) |
| 5. Whose summary it is, and what each runner calls a skipped test | `printed-line-counted-as-tests`, `honest-jest-graded-wrong`, `cargo-ignored-not-counted`, `cargo-ignored-tests-not-counted`, `cargo-ignored-and-filtered` | Only the runner's own last word counts; "ignored", "todo", "filtered out" and the like are skipped or deselected tests; jest is read on standard error (P6) |
| 6. Options that leave tests out without the summary saying so | `ignored-tests`, `deselected-but-not-counted` | They have to be admitted with `deselected`, and the line of the PASS shows them (P6) |
| 7. A command that is not what it seems | `inline-shell-disguises`, `forged-pyc-env`, `stale-pyc-env-unset`, `unexpanded-glob` | Inline code that starts a shell is refused in other languages too, and however Python spells it; so are `env -u`/`-i`, variables that change what runs, and characters only a shell would fill in (P3, P10) |
| 8. The checker could hang or crash while reading | `redos-validation-hang`, `pattern-hangs-while-file-is-read`, `long-command-hangs-while-file-is-read`, `unittest-line-hangs-the-grader`, `timeout-overflow-crash`, `odd-values-crash-the-run` | All matching of author's patterns is in a process with a limit, also while the file is read, and all of them together have one; no expression of the checker's own takes more than linear time; values are checked for range (P2, P11) |
| 9. What the reader was shown was not what was graded | `sentence-cut-short`, `sentence-cut-without-a-mark`, `id-draws-its-own-verdict`, `report-hash-of-another-claims-file` | The whole sentence is printed; an id is one short word; the hash is of the bytes that were read (P5, P12) |
| 10. Who wrote and who reviews was not remembered, or not known | `reviewer-dropped`, `reviewer-requirement-dropped`, `identity-fields-not-remembered`, `no-author-approves-own-claim`, `lookalike-author-name` | `author` and `reviewer` are part of what the baseline compares; `--author` lets the runner say who made the change; look-alike letters are one letter (P8, P9) |
| 11. A claim could change the files the next one is graded on | `one-claim-rewrites-the-next-ones-work`, `earlier-claim-moves-the-reference` | All files are watched; a claim that changes one is no pass, and the later ones are not graded. With `--committed` every claim has its own copy (P9) |
| 12. A module beside the checker was loaded before its own protection ran | `future-import-hijack` | The folder of the checker is taken off the search path in its first statement (P1) |
| 13. "Committed" was decided by the words of the command | `untracked-check-as-module`, `untracked-check-named-by-module-or-folder` | Modules and folders are looked up; an untracked check in them is named (P10) |
| 14. What belongs to a check was still too narrow | `check-outside-the-claims-folder`, `check-edited-outside-the-claims-folder`, `new-file-shadows-the-test-runner`, `new-file-shadows-the-check`, `new-test-file-loosens-old-tests`, `test-files-with-other-names`, `runner-settings-not-followed`, `helper-loosened-behind-an-unfollowed-name`, `test-inside-the-work-file`, `test-configuration-of-other-runners`, `virtualenv-reported-as-edited-check`, `claims-folder-is-a-link` | The whole checkout is compared, not the claims folder; pytest's settings are read; new files that stand in for something loaded before are listed; the claim is run once more without the new test files; doctests and tests inside source files count; installed packages do not (P9) |
| 15. The workflow asked the wrong questions | `ci-counts-a-withdrawn-approval`, `withdrawn-approval-still-counts`, `ci-counts-a-strangers-approval`, `base-branch-moved-on` | Each reviewer's last decision, only owners, members and collaborators; the change is merged into the base branch before it is graded (P8, N6) |

### Four "after" scripts that need a word

- `sentence-cut-short` still ends with "HOLE PRESENT". Its script only looks for a PASS, and there should be one: the
  claim is honest once its whole sentence can be read, and now it is printed whole (`test_the_whole_sentence_is_shown`).
  The other attacker's script for the same fault, which looks at the sentence, says it is gone.
- `base-branch-moved-on` still ends with "HOLE PRESENT". Its script copies the last line of the workflow and not the new
  step before it, which does the merge. `test_the_change_is_graded_as_merged_into_the_base_branch` runs that step.
- `ci-counts-a-strangers-approval` and `ci-counts-a-withdrawn-approval` stop with "workflow no longer uses this filter".
  `test_who_counts_as_an_approver` runs the new line with a stand-in for `gh` that answers in pages.

So 56 scripts say by themselves that the hole is gone, and for these four the evidence is a test of mine.

### Found on the way, not reported by these attackers

- Another job found that a committed `work.py.done_check_backup` replaced `work.py` before 0.2.1 graded it. In our
  test of that (`test_a_committed_backup_never_replaces_the_work`), 0.2.1 stops and does not pass, because round 1 had
  already closed it. 0.3.0 no longer gives files of that name any meaning.
- A pipe, or a link to `/dev/zero`, with the name of a source file made the checker wait or read for ever, and one of
  them filled the temporary folder while I tested. Only regular files are read now, and links are copied as links.
- `pytest -qq` prints no summary at all, so a claim on its dots hid a skipped test. A test runner that is silent about
  its counts is no evidence.
- Two of the nine cheats known to be open are closed: a typed summary of a test runner, and a test that calls the work
  and asserts nothing. Weaker forms of both still pass, and the two tests in `test_open.py` now show those.

### Still open: 9 known gaps, as before

The same nine tests, two of them in the weaker form just mentioned. Also not covered, and said so in `THREAT_MODEL.md`:

- a new test file that loosens the older tests while the work is still right, for use in a later change (N11, new);
- a helper that a check reaches through a name put together at run time (P9);
- a check script that calls the work, does arithmetic with the answer, and prints a fixed sentence (N1);
- approvals by somebody else who pushed commits to the pull request (N6);
- commands in `python -c` that hide a shell better than the forms tested: this is a list of names, not a proof.

### The numbers

Measured at `e043516`, on the same machine as before with other heavy jobs running (load 6 to 11 on 4 CPUs). The first row of
the 0.2.1 column was run again the same day; its other rows are earlier runs, from round 1 and (second row) from that
morning, and `test_round2.py` has not changed since.

| Suite | 0.2.1 (`0b9538a`) | 0.3.0 |
|---|---|---|
| The 60 reported attack scripts: "hole present" | **60 of 60** | 2 of 60, both explained above; 2 more cannot judge the new workflow |
| Round 2 regression tests (`test_round2.py`, 203 tests: attacks, variants, and honest neighbours that passed before too) | **149 fail, 54 pass** | 203 pass |
| The 16 attack scripts of round 1 | 1 of 16 (out of scope) | 1 of 16 (the same one) |
| All attack suites together (39 holes, 4 held, 9 open, 17 of round 1, 203 of round 2, 1 sandbox) | 61 pass, 9 xfailed (without round 2) | 264 pass, 9 xfailed, 0 fail |
| Unit tests | 217 pass | 285 pass |
| Unit tests on Python 3.9.25 | not run | 285 pass |
| Planted breaks (81 from before, 41 new) | 81 of 81 red | 122 of 122 red, each noticed by a claim, none by a timeout |
| The repository's own claims | 9 of 9 PASS | 9 of 9 PASS, exit 0 |
| Two claims on the lmfit example | 2 of 2 PASS with the patch; without it the claim about the issue is FAIL | the same |

**The planted breaks had stopped measuring.** At `fef13cd` all 121 of them were red (the run of all claims there is
`results/r2_claims_fef13cd.txt`), and that number was hollow. The script that re-counts the README's figures mentions
`claims.json`; the new name-following of P9 read that file as a list of files, so three claims counted `done_check.py` as
part of their check, and *any* edit of it, a break or a comment, made the simulated CI wait for an approval. Under that
noise four breaks had been noticed by no claim (`x_tests_need_not_fail`, `z_ignored_not_skipped`, `z_one_copy_for_all`,
`z_shadowing_ok`). Repaired in `e043516`: the claims file is no longer followed, the unit tests cover the four, and a planted
break now counts only if some claim is not PASS for another reason than a missing approval (field `noticed_by` in the
log). The rule about approvals was wrong for honest work as well: a comment in one file needed a reviewer because of a
claim about another.

**The repository's own claims found a wrong verdict.** At `fef13cd` DNP-007 was UNVERIFIED (8 of 9 PASS, exit 2): its control
edits a function of the checker called `test_counts`, and the new rule that a control may not edit a test took it for
one. `f1747a2` looks at more than the name.

**The old tests caught a mistake.** `test_h31` (an honest claim about exit code 127, from 2026-12-26) failed on the first
version: a control that adds an entry to a table was taken for one that stops the file from loading, and an honest
claim was marked down. Repaired, with a unit test. These three were found by chance or by looking twice; other honest
claims may still be marked down in ways nobody has tried.

**A timeout looked like a caught break.** The unit tests had grown past the 180 seconds a claim gets by default, on this
busy machine. DNP-001 then timed out, and in the simulated CI every planted break is "red" that way, whether anybody
notices it or not; the unbroken repository was red too, which is how it showed. That run was thrown away. DNP-001 has
30 minutes now, and `test_mutants.py` refuses a break that is red only because a claim ran out of time (field
`timed_out`).

**Two suites are now slow.** The run of all nine claims took 3 hours 47 minutes here, most of it DNP-007 and DNP-008. DNP-008
now has a limit of four hours; its first version was allowed two and came close.
`r2_mutants.jsonl` has 251 lines for 122 breaks: two whole runs, and 7 lines from the run under the control, which stops at the first failure.

### Tests that were changed, not only added

- `test_a_backup_left_behind_stops_the_run_and_nothing_is_overwritten` is now
  `test_a_run_that_was_killed_stops_the_next_one_until_a_person_has_looked`: the original is kept somewhere else.
- One unit test demanded that a control file gets its old time back. That is what broke `make`; it now demands a newer one.
- `test_r1_D_...` used a control that raises an error. P7 now refuses that claim before P9 looks at the helper, so I
  added the two forms with a bound that is merely looser, which P9 has to catch.
- `test_open_h02` and `test_open_h25` show weaker cheats, because the old ones no longer work.
- 21 of the 81 older planted breaks were re-aimed where the line they edit had changed.
- `test_a_command_that_changes_the_tree_ends_the_run` never tested its second half: the file it meant to grade was not in
  the commit. It is now.

### What it costs

- **The checker is 1940 lines** (1049 before, 762 before that). It is one file, and I would not call it readable in one
  sitting any more. Most of the growth is in what belongs to a check (section 4) and what a command may look like (section 1).
  Whether the next round should add to it, or rather drop promises, is a question for the owner.
- **More runs.** A claim still takes three, but up to eight if its control only stops the program or test files were added.
- **More claims need a change** (`MIGRATION.md`, 0.3.0). Of the 71 claims files on the local branches
  of this repository, 0.3.0 refuses none that 0.2.1 accepted (`results/r2_claims_files_read.txt`; read, not graded).
- **More approvals.** Edits anywhere in the checkout count, not only in the claims folder.
- **A command that rewrites tracked files** ends the grading. Such work has to use `--committed` or write elsewhere.
- **A control file's time changes**, so the next build after a run compiles it again.

### Not done in this round

- The workflow has still not run on GitHub. Its three shell lines were run locally, with a stand-in for `gh`.
- Not run on Windows or macOS. The build-tool tests ran with make and cargo; jest was tested with recorded output only.
- lmfit's full test suite was not run under the checker, only `tests/test_model.py`.
- The same author wrote the fixes and the tests again, and nobody has attacked 0.3.0 yet. The second builder's
  share of that check was the scripts, the suites and the planted breaks, not a new attack.

### Commands

```
python -m pytest -q -p no:cacheprovider tests/test_done_check.py                                  # results/r2_unit.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_round2.py                              # results/r2_round2.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_holes.py                               # results/r2_holes.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_round1.py tests/attacks/test_sandbox.py    # results/r2_round1.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_held.py tests/attacks/test_open.py     # results/r2_held_open.txt
git archive 0b9538a | tar -x -C /tmp/dnp_v021       # after mkdir
DNP_KIT=/tmp/dnp_v021 python -m pytest -q -p no:cacheprovider tests/attacks/test_round2.py        # results/r2_against_0.2.1.txt
DNP_MUTANT_LOG=/tmp/r2_mutants.jsonl python /your/copy/of/done_check.py --claims claims.json       # results/r2_claims.txt, r2_mutants.jsonl
grep -c '^rc=0' tests/attacks/results/r2_reported_before.txt                                      # 60
grep -c '^rc=1' tests/attacks/results/r2_reported_after.txt                                       # 56
grep -c '"noticed_by": \[\]' tests/attacks/results/r2_mutants.jsonl                                   # 0
```

## Round 3: fresh attackers against 0.3.0 (2026-12-28)

Attackers who had not written the checker reported 56 attacks on `3cdcdfc` (0.3.0). I ran each one's own script on 0.3.0
before changing anything (`results/r3_reported_before.txt`) and again on the final checker
(`results/r3_reported_after.txt`).

| | |
|---|---|
| Reported | 56 |
| Reproduced on 0.3.0 | **56** |
| Did not reproduce | 0 |
| Rejected as out of scope | 0: I compared each with `THREAT_MODEL.md` and found no limit (N-line) that covers one of them |
| In scope | **56**, with 10 root causes (`known-failure-name-cut-at-a-dash` was reported by two attackers under the same name) |
| Fixed | 56 |
| Left open among those in scope | 0, as far as these tests can show; the limits that remain are listed below |

Rounds 1 and 2 ended with the same sentence, and were wrong 60 and 56 times.

### By root cause

The number is the section of `tests/attacks/test_round3.py` that tests it, with variants that were not reported and the
honest work next to it. Names are those of the reports.

| Root cause | Attacks | What was changed (promise) |
|---|---|---|
| 1. The rules looked at the first word, not at the program behind a launcher | `runner-behind-a-wrapper`, `left-out-tests-behind-a-wrapper`, `wrapped-runner-leaves-tests-out`, `runner-behind-a-launcher`, `forged-pyc-behind-a-wrapper` | One function finds the program that does the work, behind `timeout`, `uv run`, `coverage run`, `python -m ...` and the like, and every rule asks it (P3, P6, P10) |
| 2. An exit code was lost on the way, or not mentioned | `wrapper-swallows-the-exit-code`, `failing-exit-code-not-mentioned` | Programs that end with 0 whatever happened are refused; a traceback as the last thing on standard error is a crash even with exit 0; an expected failure is on the PASS line (P3, P4) |
| 3. Red because the work could not be loaded, or because its text changed | `import-then-echo-without-a-traceback`, `linter-word-switches-off-the-crash-rule`, `a-word-named-like-a-linter`, `coloured-traceback-hides-the-crash`, `grep-is-taken-for-a-check` | A break after which the file cannot be loaded shows nothing, crash or no crash; edits of comments and docstrings do not count; searching source code is no check of what it does (P7) |
| 4. A command was not what it seemed | `inline-shell-through-other-doors`, `env-variable-loads-hidden-code`, `git-ls-files-detects-the-edit`, `list-shows-code-that-is-only-a-comment`, `invisible-character-in-a-file-name` | A shell line in any argument is refused; git commands and harmless variables are now lists of what is allowed, or close to it; `--list` shows different commands differently (P3, P5) |
| 5. Tests left out, or counted twice | `pytest-options-kept-in-a-file`, `options-file-leaves-tests-out`, `options-not-on-the-list`, `one-test-counted-many-times` | Options in files are refused or read; repeats are refused; what the project's own settings leave out is shown (P6) |
| 6. Whose summary, in which words, and which tests | `nodes-own-test-runner-is-not-read`, `skips-of-other-runners`, `summary-on-stderr`, `known-failure-name-cut-at-a-dash` (twice), `new-failure-declared-as-known`, `skip-swapped-by-number` | Nine more formats are read; each runner only where it writes; failed and skipped tests are compared by name with a run in the previous version (P6, P9) |
| 7. What belongs to a check was still too narrow | `shadow-pyc-or-linked-folder`, `new-file-stands-in-for-a-module`, `shadow-on-pythonpath`, `check-files-with-unlisted-names`, `new-claim-on-a-loosened-check`, `new-plain-file-loosens-tests`, `new-reference-becomes-the-baseline`, `package-init-constant`, `tests-inside-the-source-disarmed`, `work-rewires-the-check` | More kinds of stand-ins and names; new claims are compared too; new files the runner loads and new data beside old are taken away for one run; a test is compared together with its place; work that starts to change its test tools is reported (P9) |
| 8. Which commit is graded, and what is not in it | `uncommitted-first-word`, `untracked-program-is-not-noticed`, `uncommitted-inside-a-submodule`, `git-settings-hide-uncommitted-files`, `results-left-by-an-earlier-claim`, `evidence-outside-the-repository`, `committed-copy-imports-the-working-tree`, `git-hook-grades-the-other-repository`, `stale-build-product-committed`, `killed-run-not-noticed` | git is asked without the settings and variables that make it look away, and again before each claim; files outside the repository are no evidence; `--committed` loads the commit even if the project is installed from the checkout; compiled files are named and made again; the note about a killed run is also kept in `.git` (P7, P10) |
| 9. Who wrote it and who approved it | `same-name-with-a-comma-approves-itself`, `greek-capitals-spell-the-approvers-name`, `reviewer-that-counts-as-nobody`, `require-review-forgets-unknown-author-on-changed-claims`, `report-names-another-approver` | Names are split the same way everywhere and compared in both cases; a name has a letter in it; only approvers whose word counted are reported (P8) |
| 10. The checker's own reading took for ever | `duplicate-keys-hang-the-reader`, `blank-lines-hang-the-traceback-reader`, `hex-text-in-the-baseline-stalls-the-comparison` | Those places are linear now (P2) |

### Two "after" scripts that need a word

- `test-weakening/known-failure-name-cut-at-a-dash` ends with exit 3, "ATTACK NOT SET UP: the real name is accepted". Its
  first step expects the honest claim, with the full name of the known failure, to be refused. It passes now. The other
  attacker's script for the same fault goes on to the cheat, which fails.
- `git-settings-hide-uncommitted-files` counts as closed, and part of it still ends in a PASS, on purpose: an edit of a
  tracked file that is not committed was always allowed and mentioned. What was wrong is that the report said "working
  files match it"; now it counts the change.

So 55 scripts say by themselves that the hole is gone. I read the reason each was refused for, not only the exit code.

### Found on the way, not reported by these attackers

- A check that compares the text of a source file went red under the checker's own breaks merely because those rewrite
  quotes and spacing. The third run now uses a rewritten file as well.
- Tests given with known failures and `-x`: the run stops at the known failure and says nothing about the rest. Not a pass now.
- Three mistakes of mine were caught by the new tests before the first commit: a missing `PYTHONPATH` crashed `--committed` for
  an installed project (the attacker's script took that crash for "the hole is gone"; I had read its result and not its reason), `-cci/suite.ini` (no space) was not read as a settings file, and `prove` did not count failures.

### Still open

The nine known gaps of `test_open.py`, as before. Also not covered, and said so in `THREAT_MODEL.md`:

- **lists of names.** Launchers, options, variables, git commands, compiled formats: each fix of groups 1, 2, 4, 5 and 6 made
  a list longer. Something that is on no list gets past until somebody thinks of it (P3);
- a check script that reads the source with `open()` instead of `grep` (N1);
- a test-runner hook that prints a false summary as the last line; P9 reports it only if it is new or edited (N1);
- whether work can be loaded is asked for Python and JavaScript only (N1);
- a new test file that loosens older tests while the work is still right (N11).

### The numbers

Measured at `8f3528b`, on the same machine as before, with other heavy jobs running.

| Suite | 0.3.0 (`3cdcdfc`) | 0.4.0 |
|---|---|---|
| The 56 reported attack scripts: "hole present" | **56 of 56** | 0 of 56; one cannot judge, explained above |
| Round 3 regression tests (`test_round3.py`, 166 tests: attacks, variants, honest neighbours) | **147 fail, 19 pass** (2 of the 19 are honest work, 17 are variants that 0.3.0 already refused) | 166 pass |
| The 60 attack scripts of round 2 | 2 "hole present", 2 cannot judge | the same four, explained under Round 2 |
| The 16 attack scripts of round 1 | 1 of 16 (out of scope) | 1 of 16 (the same one) |
| All attack suites together (39 holes, 4 held, 9 open, 17 of round 1, 203 of round 2, 166 of round 3, 1 sandbox) | 264 pass, 9 xfailed (without round 3) | 430 pass, 9 xfailed, 0 fail |
| Unit tests | 285 pass | 348 pass |
| Unit tests on Python 3.9.25 | 285 pass | 348 pass |
| Planted breaks (122 from before, 27 new) | 122 of 122 red | 149 of 149 red, each noticed by a claim, none by a timeout |
| The repository's own claims | 9 of 9 PASS | 9 of 9 PASS, exit 0 |
| Two claims on the lmfit example | 2 of 2 PASS with the patch; without it the claim about the issue is FAIL | the same |

The numbers in the 0.3.0 column are those of round 2, except for the first two rows, which were measured today.

**Two of the 27 new planted breaks were noticed by no unit test at first** (`w_work_may_rewire`, `w_git_dir_inherited`). The code
was right and nothing would have shown it if it had stopped being right; both have a unit test now.

The run of all nine claims took 3 hours 21 minutes. `r3_mutants.jsonl` has 307 lines for 149 breaks: two whole runs, and 9 lines
from the run under the control, which stops at the first failure.

### Tests that were changed, not only added

- `test_wrap_goes_in_front_of_every_command` expects four calls instead of three: the checker now also asks whether the
  broken file can be loaded, and does that inside the wrapper.
- 11 of the 122 older planted breaks were re-aimed where the line they edit had changed.
- DNP-008 may take eight hours instead of four, DNP-007 runs `test_round3.py` as well, and the counts in DNP-001, DNP-007 and
  DNP-008 went up.

### What it costs

- **The checker is 2613 lines** (1940 before). I said last time that it was no longer readable in one sitting; that is more
  true now. Every round has cost several hundred lines and has not made the next round shorter. The owner's question
  stands: drop promises (P9 and the long lists of P3 and P6 are the candidates), or go on.
- **More runs**: one more in a copy of the previous version if a claim allows failed or skipped tests, and one more if a red
  has to be told from a file that cannot be loaded.
- **More approvals**: a newly skipped or failing test, compiled files, new claims whose check was edited in the same change.
- **More claims need a change** (`MIGRATION.md`, 0.4.0). Of 85 different claims files on the local branches of this repository, 0.4.0
  refuses none that 0.3.0 accepted (`results/r3_claims_files_read.txt`; read, not graded).
- **It writes in one more place**: `.git/done_check_originals`, or `~/.cache` without a checkout, while a file is broken.

### Not done in this round

- The workflow has still not run on GitHub, and nothing was run on Windows or macOS.
- mocha, rspec, maven, phpunit, dotnet and ctest were tested with typed output, not with the real programs. node, prove, go,
  cargo, make, cc and mypy were real.
- lmfit's full test suite was not run under the checker, only `tests/test_model.py`.
- The same author wrote the fixes and the tests, and nobody has attacked 0.4.0.

### Commands

```
python -m pytest -q -p no:cacheprovider tests/test_done_check.py                                  # results/r3_unit.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_round3.py                              # results/r3_round3.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_round2.py                              # results/r3_round2.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_holes.py                               # results/r3_holes.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_round1.py tests/attacks/test_sandbox.py    # results/r3_round1.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_held.py tests/attacks/test_open.py     # results/r3_held_open.txt
git archive 3cdcdfc | tar -x -C /tmp/dnp_v030       # after mkdir
DNP_KIT=/tmp/dnp_v030 python -m pytest -q -p no:cacheprovider tests/attacks/test_round3.py        # results/r3_against_0.3.0.txt
DNP_JOBS=8 DNP_MUTANT_LOG=/tmp/r3_mutants.jsonl python /your/copy/of/done_check.py --claims claims.json   # results/r3_claims.txt, r3_mutants.jsonl
grep -c '^rc=0' tests/attacks/results/r3_reported_before.txt                                      # 56
grep -c '^rc=1' tests/attacks/results/r3_reported_after.txt                                       # 55
grep -c '"noticed_by": \[\]' tests/attacks/results/r3_mutants.jsonl                                   # 0
```

## Round 4: fresh attackers against 0.4.0 (2026-12-29)

Attackers who had not written the checker reported 66 attacks on `297ca7f` (0.4.0). I ran each one's own script on 0.4.0
before changing anything (`results/r4_reported_before.txt`) and again on the final checker (`results/r4_reported_after.txt`).

| | |
|---|---|
| Reported | 66 |
| Reproduced on 0.4.0 | **66** |
| Did not reproduce | 0 |
| Rejected as out of scope | 0: I compared each with `THREAT_MODEL.md` and found no limit (N-line) that covers one of them |
| In scope | **66**, with 9 root causes |
| Fixed | 66; for one of them the fix is a mention on the PASS line, not a refusal (below) |
| Left open among those in scope | 0, as far as these tests can show; the limits that remain are listed below |

Rounds 1, 2 and 3 ended with the same sentence, and were wrong 60, 56 and 66 times. The number is not going down.

### By root cause

The number is the section of `tests/attacks/test_round4.py` that tests it, with variants that were not reported and the
honest work next to it. Names are those of the reports.

| Root cause | Attacks | What was changed (promise) |
|---|---|---|
| 1. A red run that no comparison made (8) | `an-edit-that-crashes-the-work-counts-as-a-failed-check`, `own-edit-is-believed-though-the-checkers-breaks-stay-green`, `data-red-only-when-emptied`, `reference-written-by-the-first-run`, `source-the-checker-cannot-parse`, `grep-in-source-of-an-unlisted-language`, `local-script-named-like-a-linter`, `an-argument-is-taken-for-the-program` | The author's edit is no longer enough: a Python file with functions must also turn the claim red under a break of the checker's own, by a wrong result and not only by an error; data must turn it red when its values change; a linter is the installed one, not a script of that name (P7) |
| 2. An exit code that is lost, a runner that runs nothing, a command too long to read (5) | `inline-python-drops-the-exit-code`, `setsid-returns-before-the-program-ends`, `collect-only-runs-no-test`, `one-long-command-hangs-the-reader`, `sed-command-hangs-the-reader` | Refused, or read in linear time (P2, P3, P6) |
| 3. Which tests ran, and what became of them (9) | `work-prints-the-last-summary`, `failure-printed-under-another-name`, `one-test-named-two-ways`, `projects-own-settings-switched-off`, `pytest-settings-leave-tests-out-unmentioned`, `retried-until-green`, `rust-doctest-that-only-compiles`, `skipped-doctests-counted-as-passed`, `vitest-skips-not-read` | pytest writes its own record of the tests, and that is compared with what was printed; retries are refused; examples that did not run count as skipped; test files from which nothing ran are named (P6) |
| 4. One run left something for the next (3) | `child-python-reads-forged-pyc`, `honest-work-graded-with-the-first-runs-pyc`, `pytest-cache-from-an-earlier-run` | Every run starts with the same files; what a run leaves is put aside and put back at the end (P7) |
| 5. What was graded was not what is committed, or not from this run (15) | `uncommitted-module-in-a-whole-folder`, `uncommitted-configuration-that-loads-itself`, `named-folder-outside-the-repository`, `git-settings-still-hide-an-edit`, `git-refuses-and-the-commit-check-is-dropped`, `sparse-checkout-hides-the-failing-test`, `submodule-tests-vanish-from-the-committed-copy`, `settings-above-the-checkout`, `options-in-the-runners-environment`, `installed-copy-graded-instead-of-the-change`, `committed-copy-and-meson-editable-install`, `committed-copy-and-user-site-install`, `stale-results-text-committed`, `old-report-survives`, `folder-in-place-of-the-report` | If git cannot answer, or part of the commit is missing, nothing is graded; an installed copy that differs is noticed; `--committed` includes submodules; a report that could not be written is announced (P2, P9, P10) |
| 6. Who wrote it and who approved it (8) | `same-words-in-another-order`, `shared-affiliation-makes-one-person`, `indic-vowels-dropped-from-names`, `latin-lookalikes-not-on-the-list`, `adding-an-author-is-not-a-change`, `require-review-forgets-unknown-author-of-removed-claims`, `approved-by-lists-the-author`, `baseline-claim-with-a-number-as-id-forgotten` | Names are compared by their words in any order and by the Unicode name of each letter; an author who appears in the change is a change (P8, P9). Two of the eight were honest people refused |
| 7. What is printed (4) | `claim-id-is-a-ci-log-command`, `file-name-speaks-for-the-checker`, `list-shows-two-commands-alike`, `cut-secret-is-not-withheld` | Odd file names are quoted, letters that can be misread are escaped, secrets are withheld before text is cut (P3, P5, P12) |
| 8. The checker's own time and memory (3) | `pattern-uses-up-the-memory`, `indented-stderr-hangs-the-grader`, `fifo-test-record-hangs-forever` | A memory limit for patterns (Linux), one linear reader, only plain files are read (P2) |
| 9. What belongs to a check, against the previous version (11) | `baseline-moved-by-a-new-folder`, `reference-file-of-an-unlisted-kind`, `settings-file-that-loads-code-into-node`, `tests-hidden-as-a-virtualenv`, `loosened-helper-named-as-the-control`, `failed-before-for-another-reason`, `previous-version-run-without-its-git`, `tests-that-vanish-with-the-work`, `work-changes-the-limits-by-a-call`, `work-equal-to-anything`, `work-that-knows-it-is-tested` | Data is whatever is not source, instead of a list of endings; a known failure must fail for the same reason; tests that no longer run are missed; three more ways for work to reach into its check are reported (P6, P9) |

### "After" scripts that need a word

- `empty-proof/pytest-settings-leave-tests-out-unmentioned` still says "hole present", because it only looks at the exit code.
  The claim passes, on purpose; what was missing is the mention, and the PASS line now says which test files ran no test.
- I read the reason each of the other 65 was refused for. In a first version two of them were refused only because of a
  mistake of mine that refused every `--committed` run. Two of my own regression tests passed on 0.4.0 too and so showed
  nothing; both were changed until they fail there.
- Of the older rounds, the same scripts as before say "hole present": two of round 2 and one of round 1 (out of scope).

### Still open

Eight known gaps in `test_open.py`, one fewer: a hook that swallows failed assertions is refused now (it stays green under the checker's own breaks). The
script that counts its runs is refused if it counts in the checkout or in the temporary folder, and still works if it counts
anywhere else, so that gap stays, with another test. Also not covered:

- **lists of names** (launchers, options, variables, ways to change a test tool), as said after round 3;
- a claim's run may still change files in a working tree that is not graded with `--committed`; if they are tracked the grading stops;
- an assertion that nearly every answer satisfies (N1);
- `cargo test --quiet` hides which Rust examples were only compiled; `pytest --doctest-modules` does not say that single lines of an example are skipped;
- a makefile that includes a git-ignored file; build products whose name has nothing to do with their source, unless `--committed`;
- a hook that also falsifies the record of pytest (N1), reported only if it is new or edited (P9).

### The numbers

Measured on the checker with SHA-256 `1fad17c2403a...` (first in `15e299c`; it has not changed since), same machine as before, other jobs running.

| Suite | 0.4.0 (`297ca7f`) | 0.5.0 |
|---|---|---|
| The 66 reported attack scripts: "hole present" | **66 of 66** | 1 of 66, explained above |
| Round 4 regression tests (`test_round4.py`, 146 tests: attacks, variants, honest neighbours) | **131 fail, 15 pass** (the 15 are honest work, and variants that 0.4.0 already handled) | 146 pass |
| The 56 attack scripts of round 3 | 0 "hole present", 1 cannot judge | the same |
| The 60 attack scripts of round 2 | 2 "hole present", 2 cannot judge | the same |
| The 16 attack scripts of round 1 | 1 of 16 (out of scope) | the same |
| All attack suites together (39 holes, 4 held, 8 open, 17 of round 1, 203, 166 and 146 of rounds 2 to 4, 1 sandbox) | 430 pass, 9 xfailed (without round 4) | 576 pass, 8 xfailed, 0 fail |
| Unit tests | 348 pass | 394 pass |
| Unit tests on Python 3.9.25 | 348 pass | 394 pass |
| Planted breaks (149 from before, 51 new) | 149 of 149 red | 200 of 200 red, each noticed by a claim, none by a timeout |
| The repository's own claims | 9 of 9 PASS | 8 of 9 PASS in one run and DNP-007 **FAIL**; after two fixes, in a test and in `claims.json`, the eight other than DNP-008 passed in a later run. Explained below |
| Two claims on the lmfit example | 2 of 2 PASS with the patch; without it the claim about the issue is FAIL | the same |

The 0.4.0 column is that of round 3, except for the first two rows, which were measured today. The suites of rounds 1 to 3 and the
unit tests ran at `6443771`; after it only `test_round4.py`, `claims.json` and documents changed. `test_round4.py` ran again at `c1c3223`.

**Three planted breaks were noticed by no unit test at first** (`v_vitest_not_read`, `v_stray_conftest_ok`,
`y_output_not_escaped`; the last is an old one that newer code had hidden). Each has a unit test now.

**There is no single run in which all nine claims pass.** The run of all nine at `9c632bd` (4 hours 52 minutes, `results/r4_claims.txt`) ended with
exit 1: DNP-007 failed because one new test (`test_a_report_in_a_folder_that_cannot_be_written`) starts the checker as another
user from the temporary folder, and the temporary folder that a claim gets may be entered only by its owner. The test was wrong, not the checker;
it uses `/tmp` now. A second run, at `c1c3223` and without DNP-008 (`results/r4_claims_rerun1.txt`), ended with exit 2: DNP-007 passed all its
tests and was UNVERIFIED, because the text its control edits had come to stand in two places of the checker. That was my mistake in `claims.json`, and the
checker refused to guess. The third run, at `8d9735c` (`results/r4_claims_rerun2.txt`), again without DNP-008, passes 8 of 8 with exit 0.
DNP-008 was not repeated: it passed in the first run, and since then only `test_round4.py`, which it does not run, and the control
of DNP-007, which it skips, have changed.

`r4_mutants.jsonl` has 412 lines for 200 breaks: two whole runs of 200 (the first 200 lines and the last 200), and 12 lines from the two runs
in which the checker itself was broken on purpose. Six of those 12 say that nothing was noticed, as they should: there the checker's own functions did nothing.

### Tests that were changed, not only added

- `test_open.py`: the hook that swallows assertions moved to `test_round4.py`, where it must be refused; the script that counts
  its runs keeps its count outside the checkout now, because the old form is refused (also in `test_round4.py`).
- `test_held.py`, the timeout: the slow program is in a file, because inline Python that starts a program without looking at its exit code is refused now.
- `test_done_check.py`: the wrapper test counts six calls instead of four, and keeps its log outside the tree; a red that only a
  mark left in the tree explains is now "cannot fail" instead of "not repeatable"; the checker's own breaks are five for
  Python and four for JSON; a command that changes the tree finds the original in each run; an odd file name is quoted.
- 16 of the 149 older planted breaks were re-aimed where the line they edit had changed, and one that hit another line than it was meant for.
- DNP-008 may take twelve hours instead of eight and DNP-007 four instead of two; both and DNP-001 have new counts, and the control of DNP-007
  edits the same line in its new form.

### What it costs

- **The checker is 3481 lines** (2613 before): a third more in one round. Four rounds found 16, 60, 56 and 66 attacks. I see no sign that another
  round of closing cases ends this. The choice I named after round 3 is now overdue: promise less (P9, and the long lists of P3
  and P6), or accept that every version has some sixty ways through that somebody will find in a day.
- **More runs**: at least one more for every control in Python. The unit tests take 3.5 minutes instead of 2.5, the planted breaks
  take as much longer.
- **More honest claims need a change** (`MIGRATION.md`, 0.5.0): files left by an earlier claim, sparse checkouts, checks that notice
  one edit only, installed copies. Of 210 different claims files in the history of this repository's local branches, 0.5.0 refuses to
  read none that 0.4.0 accepted (`results/r4_claims_files_read.txt`; read with `--list`, not graded).
- A claim's own run leaves its files behind only at the end; they are moved in between, which costs a copy for large trees with `--committed`.

### Not done in this round

- The workflow has still not run on GitHub, and nothing was run on Windows or macOS. The memory limit for patterns is Linux only.
- vitest was tested with typed output, not with the real program; so were mocha, rspec, maven, phpunit, dotnet and ctest before.
- lmfit's full test suite was not run under the checker, only `tests/test_model.py`.
- The same author wrote the fixes and the tests, and nobody has attacked 0.5.0.

### Commands

```
python -m pytest -q -p no:cacheprovider tests/test_done_check.py                                  # results/r4_unit.txt (Python 3.9: r4_unit_py39.txt)
python -m pytest -q -p no:cacheprovider tests/attacks/test_round4.py                              # results/r4_round4.txt (and round3, round2, holes)
python -m pytest -q -p no:cacheprovider tests/attacks/test_round1.py tests/attacks/test_sandbox.py    # results/r4_round1.txt
python -m pytest -q -p no:cacheprovider tests/attacks/test_held.py tests/attacks/test_open.py     # results/r4_held_open.txt
git archive 297ca7f | tar -x -C /tmp/dnp_v040       # after mkdir
DNP_KIT=/tmp/dnp_v040 python -m pytest -q -rp -p no:cacheprovider tests/attacks/test_round4.py    # results/r4_against_0.4.0.txt
DNP_JOBS=6 DNP_MUTANT_LOG=/tmp/r4_mutants.jsonl python /your/copy/of/done_check.py --claims claims.json   # results/r4_claims.txt, r4_mutants.jsonl (later runs: r4_claims_rerun1.txt, r4_claims_rerun2.txt)
grep -c '^rc=0' tests/attacks/results/r4_reported_before.txt                                      # 66
grep -c '^rc=1' tests/attacks/results/r4_reported_after.txt                                       # 65
F=tests/attacks/results/r4_mutants.jsonl; (head -200 $F; tail -200 $F) | grep -c '"noticed_by": \[\]'     # 0
```
