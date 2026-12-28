# SimPEG #1875: the target misfit is three times too large for magnetic amplitude data

**Check it in two minutes** (needs `uv` and `git`; downloads simpeg 0.26.0):

    uv run --no-project --python 3.13 --with simpeg==0.26.0 python check_patch.py

It runs `reproduce.py`, based on the report's script, on 0.26.0 as released, then on a copy with `patch.diff` applied.
There are 100 stations with one number each, so the target should be 100:

| | Before | After |
|---|---|---|
| Total field: target | 100 | 100 |
| Total field: data misfit where the inversion stops | 67 | 67 |
| Amplitude: target | **300** | 100 |
| Amplitude: data misfit where the inversion stops | **227** | 86 |

**The project's own tests** (35 test files, commit `82c5ff829f83`, Python 3.13, Linux):

| | Passed | Failed | Skipped | Expected failures |
|---|---|---|---|---|
| Before | 1523 | 0 | 4 | 341 |
| After | 1528 | 0 | 4 | 341 |

No test changed outcome. The five extra passes are the new regression test, which fails without the fix.
`python compare.py` recounts this from `outcomes.json`. **This is not the full suite**: see below.

## Cause and fix

Five directives take the number of data from the simulation's survey. For amplitude data the survey lists three field
components per station, but there is one amplitude per station.

The patch takes the number from the data misfit (`dmis.nD`), which is the length of the observed data. It changes
8 lines in `simpeg/directives` and adds one test. The directives are `TargetMisfit`, `MultiTargetMisfits`,
`UpdateIRLS`, `PairedBetaSchedule` and `MovingAndMultiTargetStopping`.

The project already counts this way in two places: `SaveOutputEveryIteration.plot_misfit_curves` uses `dmis.nD`, and the
existing test of `UpdateIRLS` expects the data misfit's `nD`.

## What to decide before merging

- **Is this the right place?** The count could instead be corrected in the survey or the simulation. We chose the
  directives because the simulation uses `survey.nD` for the size of its three-component arrays.
- **One workaround will break.** Code that sets `chifact=1/3` to get the right target will now get one three times too
  small. Setting `target` or `phi_d_star` by hand works as before.
- **Amplitude inversions will run longer** and fit the data more closely. A sparse inversion of the same data with
  `UpdateIRLS` ended at a data misfit of 353 before and 112 after (`other_inputs.py`).

## What this does not show

- That the recovered models are better. We checked the target and the data misfit, on one synthetic data set with one
  noise seed.
- The gallery example `plot_inv_mag_nonLinear_Amplitude.py` runs to the end both ways. Its target goes from 1200 to 400
  for 400 data, but it ends at the same data misfit, 26.9. Its signal is far below its noise because of another open
  issue, #1872, so it is not evidence for this fix.
- `SaveOutputEveryIteration.plot_tikhonov_curves` also reads `survey.nD`. It fails with an `AttributeError` for a
  different reason, before and after this patch, so we left it alone. `load_results` has the same line.
- The tests we ran include every test file that mentions directives. We did not run most of the electromagnetics tests,
  the flow, meta and utils tests, or the ones that run the examples. `result.json` has the list.
- Skipped tests are not passes. One Python version on one platform.
- The fix was written from a summary of the issue, not the page itself. No person has reviewed it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

According to our summary of the issue, the reporter offered a pull request, so ask there first. At this commit the
contribution guide says nothing about AI-written patches. Our screening found an open pull request that would add an AI
policy ([#1869](https://github.com/simpeg/simpeg/pull/1869)); read it before sending anything. The guide asks for a
tightly scoped change, tests for all new code, passing tests, and a mention of `@simpeg/simpeg-developers` when it is
ready for review. `black`, `ruff` and `flake8` with the project's settings report nothing on the changed files.
