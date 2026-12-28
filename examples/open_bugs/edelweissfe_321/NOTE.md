# EdelweissFE #321: von Mises in plane stress never yields

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.14 --with numpy==2.6.0 python check_patch.py

It runs the report's 20 increments on `master` (`f26379eae0ee`), then with `patch.diff` applied. The expected values come
from a radial return written without EdelweissFE:

| Increment | Expected von Mises, kappa | Before | After |
|---|---|---|---|
| 2 | 420, 0 | 420, 0 | 420, 0 |
| 3 | 550, 0.000367 | **630, 0** | 550, 0.000367 |
| 20 | 550, 0.017643 | **4200, 0** | 550, 0.017643 |

**The project's own tests** (all decks in `testfiles/edelweiss-only` and all of pytest, built without Marmot):

| | Passed | Failed | Errors | Skipped |
|---|---|---|---|---|
| Before | 2107 | 761 | 10 | 101 |
| After | 2108 | 761 | 10 | 101 |

No test changed outcome; the extra pass is the new deck, which fails without the fix. 752 of the failures and all 10
errors only say that the Marmot extension is missing. `python compare.py` recounts the table from `outcomes.json`.
**No existing test that runs here reaches the changed method**, so this table does not show that the fix is right. The
script above, the new deck and `other_inputs.py` do that.

## Cause and fix

`BaseHypoElasticMaterial.computePlaneStress` went wrong in two ways:

1. It called `computeStress` with zero stress and added the result to the old stress. The yield check saw only one
   increment's stress.
2. It calls `computeStress` several times to bring stress 33 to zero, and von Mises adds to `kappa` in each call.
   Nothing reset `kappa` in between.

Now each iteration starts from the old stress and the old state vars. For this the base class has to know the state vars,
so its `assignCurrentStateVars` stores them and `VonMisesMaterial` calls it. That is 12 lines added and 2 removed.

The new deck, `testfiles/edelweiss-only/VonMisesPlaneStress`, is a CPS4 tension test with linear hardening. Its `U.ref`
was made with the patched code. The lateral displacement at the top edge, -0.0446919431, matches the hand formula at the
top of the deck; without yielding it would be -0.03.

`other_inputs.py` runs 3000 random increments with and without hardening. Before the patch 778 gave a wrong stress or
`kappa` and 617 were refused with a cutback request. After it there were none of either, and the tangent matched
central differences every time.

## For the maintainer to decide

- **Other materials.** A Python material that has state vars and uses the base class's plane stress must now call
  `super().assignCurrentStateVars(...)`. If it does not, plane stress raises an `AttributeError` about
  `_currentStateVars`. In this repository only von Mises is affected. A text search of EdelweissMeshfree (`f869641682a0`)
  found no use of this base class or of plane stress; it was not run. The skeleton in `.agents/skills/ew-add-material/SKILL.md` does not make the call.
- **Documentation.** `materials.rst` and the class docstring list only 3D and plane strain for von Mises. The patch
  leaves them alone.

## What this does not show

- Marmot was not built, so `testfiles/marmot` was not run. Marmot materials use their own plane stress routine.
- Python 3.14 standard build on Linux, not the free-threaded build the project targets.
- **Part of the issue is left open.** It proposes three things. The first, iterating on the total stress and state, is
  this patch. The second, a relative tolerance for stress 33 (also issue #322), is not done: the absolute 1e-11 / 1e-8
  stays. The third is a deck, included, and a test of every Python material against the 3D routine, not included:
  `other_inputs.py` does that for von Mises only.
- So plastic steps in kPa and Pa can still end in a cutback request. In both units von Mises's own absolute tolerance of
  1e-12 fails, in 3D as well; in Pa the stress 33 tolerance fails too. In both units there are more such requests than
  before the patch, probably because the material now really yields (last lines of `review_inputs.txt`).
- The issue was read through a page-reading model, not directly.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the deck and this note. No person has reviewed them (a second
agent has, below), and nothing has been sent to the project. The reporter is a maintainer and may fix this first: **check the issue again before sending.**

`CONTRIBUTING.md` says nothing about AI-written patches; the repository has an `AGENTS.md` with guidance for AI agents.
It asks for a pull request to `master` from a branch such as `fix/materials-plane-stress-state`, a Conventional Commits
title such as `fix(materials): start plane stress iterations from the old state`, a regression deck for a bug fix
(included), and a clean `pre-commit run --all-files`. Of those hooks only black, isort and flake8 were run, on the two
changed Python files, and they pass. The licence is LGPL-2.1.

## Second agent's check

A second agent (also Claude Opus 5.6), which did not write the patch, tried to break it on 28 December 2026. It found no
error in the patch and corrected only this note. In a fresh clone and environment `reproduce.py` failed before and passed
after, and every test id had the outcome recorded in `outcomes.json`, both ways. On that day the issue was open, with no
linked pull request, and none of the pull requests found for it or for plane stress fixed it.

It added 15 inputs in `review_inputs.py`, among them pure shear and equal biaxial tension against closed forms, unloading,
reversed loading, softening, and a second material with 7 state vars. Eleven are right after the patch. The other four
stop with an error: a material that does not call `super()`, plastic steps in kPa or Pa (both described above), and two
cases of very large strain steps, where von Mises's own iteration fails, as it did before the patch. See them with
`python check_patch.py review_inputs.py` at the end of the command above.

The new deck also gives the hand formula's value with CPS4R, CPS4E, CPS8, CPS8R and NISTParallel (values in
`result.json`, not in that script).
