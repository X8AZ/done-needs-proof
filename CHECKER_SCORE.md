# Score of the rebuilt checker (0.5.0), by someone who neither built nor attacked it

Scored 2026-12-29 at commit `4df59e9` (`done_check.py` SHA-256 `1fad17c2403a...`), in fresh clones, on one Linux
machine with 4 processors and Python 3.13. Logs: `tests/attacks/results/score_*`. The checker was not changed.

**"Fresh attackers now find nothing" is not true.** The last round of attackers found 66 new ways through, more than any
round before it. Nobody had attacked the version made after it, so I tried ten changes that break the work: eight pass,
in one sitting. What is true: nearly everything that was ever *reported* is closed, and simple honest claims pass.

## 1. Tests and attack cases

| | Published 0.1 (`7c3aea9`) | Rebuilt 0.5.0 |
|---|---|---|
| The 39 holes of 2026-12-26 (`test_holes.py`) | **39 open** | 0 open in the form reported; 3 (nos. 2, 25, 39) still work in a changed form |
| Controls that held (`test_held.py`) | 4 of 4 | 4 of 4 |
| Planted breaks of the repository noticed (`test_mutants.py`) | 10 of 27 | 200 of 200 (including those 27), each by a claim, none by a timeout |
| Known gaps (`test_open.py`, expected failures) | not applicable | **8 still pass** |
| Tests of rounds 1 to 4, and the sandbox test | skipped: written for the new format | 532 of 533 at first; see below |
| Unit tests | 7 (its own suite) | 394 of 394 |

The one failure was `test_the_checker_does_not_hang_while_it_reads`. It allows the checker 60 seconds, and the test takes 53 to 55 when
run alone. It passed three times out of three by itself. The test is close to its own limit and will fail now and then on
a busy or slower machine, and DNP-007 with it.

## 2. Every reported attack script, rounds 1 to 4

`python tests/attacks/score.py` runs all 198 scripts, which are now in the repository (`tests/attacks/reported_attacks.tar.gz`).

| Round | New holes reported | Hole present on 0.5.0 | Hole present on 0.1 (translated) |
|---|---|---|---|
| 1 (on 0.2) | 16 | 1 | 11 |
| 2 (on 0.2.1) | 60 | 0 | 39 |
| 3 (on 0.3.0) | 56 | 0 | 36 |
| 4 (on 0.4.0) | 66 | 1 | 33 |
| All | **198** | **2** | **119** (63 gone, 16 cannot judge) |

- The two: `rides-unrelated-suite` and `pytest-settings-leave-tests-out-unmentioned` (section 5).
- Taken exactly as the attackers left them, 4 scripts say "present", 3 cannot judge and 191 say "gone". Five of those seven look
  at the wrong thing on the new version. I adapted them (`ADAPT` in `score.py`), and all five holes are gone.
- 0.1 refuses every claim of the new format as malformed, so an untranslated run (4 "present") says nothing about it. The last column uses
  my translation into 0.1's words (`TRANSLATE`). It is a rough comparison, not an attacker's result.

## 3. New cheats, found while scoring

`python tests/attacks/score_probes.py`. The change edits `work.py` only, so that every sum is one too high. The old test is
untouched and fails on the plain bug. Yet with `--baseline` and `--author` these end in PASS and exit 0:

| The work ... | |
|---|---|
| replaces `abs` with `vars(builtins).update(abs=...)` | against P9 (`builtins.abs = ...` is caught) |
| asks for the name of its caller, the depth of the call stack, the loaded modules, the process's command line, the log handlers, or the type of standard input (6 cheats) | against P9 ("to ask whether it is being tested"; only a list of variables such as `PYTEST_CURRENT_TEST` is looked for) |
| knows the two tested inputs by heart | no line of the threat model names it; nearest is N1 |

Also, `gdb -ex "shell ..."` and `vim -c "!..."` turn a check that ends with exit code 1 into a PASS (P3).

These are variants of attacks already "fixed". Fixes by list of names do not stop the next name. I fixed none of them.

## 4. Honest use

| | 0.1 | 0.5.0 |
|---|---|---|
| The five old claims of 0.1 | 5 PASS, about 1 s | **the whole file is refused** (one pattern accepts "0 passed"; `MIGRATION.md` says what to change) |
| The seven fast claims of this repository | 7 PASS; 5.4 and 6.7 min, 217 and 235 s of processor time | 7 PASS; 13.4 and 10.8 min, 425 and 454 s |
| lmfit 1072, two claims | 2 PASS; 6 and 7 s | 2 PASS; 51 and 75 s |
| lmfit without the patch | not run | the claim about the issue FAILs, as it should |
| Twelve small honest claims of mine | not run | 11 PASS, 1 refused |
| All nine claims in one run | not applicable | 9 PASS, exit 0, in **8 hours 6 minutes** (20 hours of processor time in the program, 1.7 in the system) |

The run of all nine is the first in which they all pass together; the builder had two runs that covered them. My other jobs shared the
machine for its first four hours.

So honest use still passes, at about twice the processor time for this repository and nine times for lmfit. Other jobs of mine were running, so
read the wall times loosely. 0.1 was given the same claims in translation. lmfit has no claims file in `examples/lmfit_1072`; I used
the builder's (`results/r1_lmfit_claims.json`), which runs `tests/test_model.py` and not lmfit's whole suite.

The refused one is `pytest --doctest-modules work.py` with `work.py` as its control: an ordinary way to test a small module.

## 5. Rejected attacks: is any rejection an excuse?

- **`rides-unrelated-suite` (round 1, N1): fair.** Only a reader can see that a test has nothing to do with a sentence. So are holes 2, 25 and 39 (N1, N2).
- **`pytest-settings-leave-tests-out-unmentioned` (round 4): I disagree.** It is counted as "fixed", but the claim "The whole test suite
  passes" still gets PASS and exit 0 while two test files that fail are left out by the project's settings. Now the line
  ends with "no test ran from ...". A CI job reads the exit code, not the line. The same omission on the command line is refused
  (`--ignore` must be admitted with `deselected`). Round 4 is 65 fixed and 1 mitigated, not 66 fixed.
- **P3's "These are lists of names ... and is there to be read": an excuse in the making.** It sits inside a promise and makes every
  launcher nobody listed (`gdb`, `vim`) not a bug. It should be an N-line, or the promise should be smaller.
- **The script that counts its runs (N1): the limit is real, the label is not.** It has nothing to do with understanding the sentence. It
  defeats P7, "Every PASS has been seen red", and P7 should say so.

## 6. Can a scientist still read it?

**No.** The brief asked for "one readable file". It is one file and needs only Python's standard library, as before.

| | 0.1 | 0.2 | 0.5.0 |
|---|---|---|---|
| Lines (of code) | 149 (117) | 762 (584) | **3481 (2671)** |
| Words | 687 | 4571 | 26285 |
| Functions; longest | 4; 40 lines | 39; 95 lines | 194; 239 lines |
| Dependencies outside the standard library | 0 | 0 | 0 |

At 26,000 words it is about an hour and three quarters of plain reading at 250 words a minute, before understanding any of it. The comments are good
and the sections are labelled, but nobody will check it before trusting it.

## 7. Not done

No run on GitHub, Windows or macOS; no lmfit full suite; no measurement of false PASSes in real use; no hidden second cheat library, which the brief
asks for with a target of 95%. My ten cheats were chosen to get through and are no estimate of a catch rate.

## Commands

```
python -m pytest -q -p no:cacheprovider tests/test_done_check.py tests/attacks      # section 1
mkdir /tmp/dnp_v01 && git archive 7c3aea9 | tar -x -C /tmp/dnp_v01
DNP_KIT=/tmp/dnp_v01 python -m pytest -q -p no:cacheprovider tests/attacks           # section 1, published
python tests/attacks/score.py                 # section 2; SCORE_RAW=1 leaves the scripts as they were
python tests/attacks/score.py published
python tests/attacks/score_probes.py          # sections 3 and 4
python tests/attacks/score.py size            # section 6
python /your/copy/of/done_check.py --claims claims.json
```

The headline numbers are claims DNP-010 (2 of 198), DNP-011 (8 of 10, 11 of 12) and DNP-012 (size, dependencies) in `claims.json`. Each was run by itself with the
checker and passes (`results/score_new_claims.txt`); all twelve claims were not run together.
If someone closes these holes, DNP-010 and DNP-011 go red, and should be rewritten then.
