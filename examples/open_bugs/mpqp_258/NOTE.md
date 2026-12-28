# mpqp #258: `MIXER_BITFLIP` uses the identity where it needs Pauli-Z

> **DROPPED, 28 December 2026: do not send this.** The bug is real and a one-character fix removes it, but the fix makes
> one of the project's own tests fail. That test expects an answer the documented mixer cannot give, so it was
> written around the bug. Our rule is no new failures, and we do not edit an existing test to get there. The
> maintainers have to decide what that test should say.

**Check it in two minutes** (needs `uv` and `git`; downloads the mpqp 0.6.1 wheel, whose `qaoa.py` is the same as at the
commit below):

    uv run --no-project --python 3.13 --with mpqp==0.6.1 python check_patch.py

It runs two scripts on 0.6.1 as released, then on a copy with `patch.diff` applied:

| | Before | After |
|---|---|---|
| Matrices that match the documented formula (3 graphs, `bitflip` 0 and 1) | 0 of 6 | 6 of 6 |
| The report's graph, `bitflip=1`: largest entry | 0.0 | 1.0 |
| The project's test case: answer (its test expects 101) | 101 | **100** |
| The same case: probability of 101 at 500 random parameters | 0.000 to 0.671 | 0.125 to 0.125 |

**The project's own tests** (commit `efa580a77891`, Python 3.13, Linux, all providers installed):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 1824 + 16 | 0 | 30 |
| After | 1824 + 15 | **1** | 30 |

The first number is the default run of `pytest`. The second is `tests/execution/test_qaoa.py` with `--long-local`. A
default run does not collect that file's one test function, so it stays green with the fix. The project's CI adds
`--long-local` on `main` and on pull requests to `main`, so the failure would show there. `python compare.py` recounts
this from the outcome of every test, in `outcomes.json`.

## Why no correct fix can pass that test

`QaoaMixerType` documents the mixer as a sum over vertices `v` of `X_v` times `(I + (-1)^b Z_w) / 2` for each neighbour
`w`. In words: a qubit may flip only while all its neighbours are in state `b`. The code writes `Z` as
`[[1, 0], [0, 1]]`, so every qubit flips freely (`b = 0`) or never (`b = 1`).

The failing test uses the graph 0-1, 0-2 with `b = 0` and expects 101. From 101, qubit 0 may not flip because qubit 2
is 1, and qubits 1 and 2 may not flip because qubit 0 is 1. The mixer cannot move anything into or out of 101, so
its probability stays at the 1/8 it starts with, whatever the depth or the optimizer.

## What a maintainer would have to decide

- Change the expected answer, or the graph or problem, in that test. With the fix the solver answers 100 (cost -3).
  Among the states the mixer connects to each other, 011 has the same cost, so 100 is not the only right answer.
- Or keep today's behaviour and change the documented formula. We think that is the wrong way round: today
  `bitflip=1` does nothing at all.

## What this does not show

- The other tests that need `--long-local` or `--long` were not run, before or after. 30 of them are the skips above;
  skipped tests are not passes.
- No regression test was written, because the fix is not proposed. `reproduce.py` has the expected matrices for one.
- One platform and one Python version. We worked from a summary of the issue, not the issue page.
- No second agent and no person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the scripts and this note. Nothing has been sent to the project.

`CONTRIBUTING.md` says nothing about AI-written patches. It asks for an issue first (#258 is one; our summary shows no
maintainer reply), commit messages like `fix: ...`, `black` and `isort` formatting, and new tests.
