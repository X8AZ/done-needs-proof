# PySCF #3755: TDA skips the lowest excited state when few states are requested

> **DROPPED, 28 December 2026: do not send this.** The bug is real and the patch fixes the report's example, but it makes
> one of the project's own tests fail. That test asserts a list with the lowest state missing. Our rule is no new
> failures, and we do not edit an existing test to get there. The patch is also only a partial cure: in that same test
> system the lowest state is still missed when 1, 2 or 3 states are requested.

**Check it in two minutes** (needs `uv` and `git`; downloads the PySCF 2.15.1 wheel, where the patched lines are the same
as at the commit below; nothing is compiled):

    uv run --no-project --python 3.13 --with pyscf==2.15.1 --with numpy==2.5.5 --with scipy==1.18.1 python check_patch.py

It runs two scripts on 2.15.1 as released, then on a copy with `patch.diff` applied. Energies are in eV, and every solve
reports itself as converged:

| | Lowest state, full matrix | First state, before | First state, after |
|---|---|---|---|
| The report: formamide, TDA, `nstates=1` | 6.183 | 9.109 | **6.183** |
| The project's test case: diamond, PBE0, TDDFT, `nstates=5` | 4.685 | 4.790 | **4.685** (the test expects 4.790) |
| The same case, `nstates=1`, `2` or `3` | 4.685 | 4.790 | 4.790, still wrong |

**The project's own TDSCF tests** (commit `d01fdccd6cf0`, Python 3.13, Linux; `pyscf/tdscf/test`, `pyscf/pbc/tdscf/test` and
`pyscf/x2c/test/test_tdscf.py`):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 184 | 0 | 11 |
| After | 184 | **1** | 11 |

One test went from passed to failed, and the patch's own new test passes. `python compare.py` recounts this from the
outcome of every test, in `outcomes.json`.

## Cause

The solver starts from the `nstates` smallest orbital energy gaps and nothing else. In formamide the smallest gap is
π→π\*, but the lowest state is n→π\*. The two have different symmetry and the A matrix never mixes them, so a solver that
starts from the first cannot reach the second. The patch starts from three more gaps than states requested.

## The test that fails

`pyscf/pbc/tdscf/test/test_uks.py`, `DiamondPBE0.test_tdhf`, asks for 5 states. Its comment says "nstates=6 is required to
derive the lowest state", and it checks the first two energies against states 2 and 3 of the full matrix. So the
maintainers already know of this behaviour, and any fix that finds the lowest state at `nstates=5` fails this test.
(Here 6 was not enough without the patch either; 8 was.)

## What a maintainer would have to decide

- Whether asking for extra states is the user's job. If so, a sentence in the documentation, or a warning, may be the
  better answer to the report.
- If not, how much extra work is acceptable. On 11 small molecules (`guess_strategies.py`, output in
  `guess_strategies.txt`), today's guess gave a wrong list in 45 of 688 solves. With three more guesses it was 0 of 688,
  for 17% more matrix-vector products. The diamond case shows that three is not always enough.
- A fixed minimum number of guesses, used only when very few states are requested, might fix the report and leave the
  test alone. We did not try it: we would be choosing the number to suit the test, and the test's own case would stay
  wrong.

## What this does not show

- Only the 17 TDSCF test files were run, not the whole suite. A run of tests that use TDSCF elsewhere (gradients, BSE,
  solvent) was stopped when the failure was found.
- PySCF's own C code was compiled from the commit. libcint, libxc, xcfun, OpenBLAS and `libsolvent.so` came from the 2.15.1
  wheel.
- The report also names TDDFT. For formamide TDDFT gave the right first state; the diamond case is a TDDFT one.
- We worked from a summary of the issue, not the issue page. No second agent and no person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the scripts and this note. Nothing has been sent to the project.

`AI_POLICY.md` allows AI-assisted patches if the use is disclosed, with the tool and how it was used, and if a person has
reviewed the code, can explain it, and submits it themselves. It also asks people not to let AI speak for them in
issues and pull requests, so this note should not be pasted there.
