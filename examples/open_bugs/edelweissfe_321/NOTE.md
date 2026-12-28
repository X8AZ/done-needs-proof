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
  `_currentStateVars`. In this repository only von Mises is affected. EdelweissMeshfree was not checked, and the
  skeleton in `.agents/skills/ew-add-material/SKILL.md` does not make the call.
- **Documentation.** `materials.rst` and the class docstring list only 3D and plane strain for von Mises. The patch
  leaves them alone.

## What this does not show

- Marmot was not built, so `testfiles/marmot` was not run. Marmot materials use their own plane stress routine.
- Python 3.14 standard build on Linux, not the free-threaded build the project targets.
- In kPa, plastic steps still fail, in 3D as well: von Mises has an absolute tolerance of 1e-12. Not touched here.
- The issue was read only as a summary. It proposes a fix that was not seen, so this one may differ.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the deck and this note. No person has reviewed them, and nothing has been sent
to the project. The reporter is a maintainer and may fix this first: **check the issue again before sending.**

`CONTRIBUTING.md` says nothing about AI-written patches; the repository has an `AGENTS.md` with guidance for AI agents.
It asks for a pull request to `master` from a branch such as `fix/materials-plane-stress-state`, a Conventional Commits
title such as `fix(materials): start plane stress iterations from the old state`, a regression deck for a bug fix
(included), and a clean `pre-commit run --all-files`. Of those hooks only black, isort and flake8 were run, on the two
changed Python files, and they pass. The licence is LGPL-2.1.
