# UncertainSCI #127: `LinAlgError` when a PCE is built from fewer samples than basis functions

**Check it in two minutes** (needs `uv` and `git`; fetches the project at the commit below):

    uv run --no-project --python 3.13 --with "UncertainSCI @ git+https://github.com/SCIInstitute/UncertainSCI@a0e84945f266ed3035218c218d1b4dbb37fc07a5" python check_patch.py

It runs `reproduce.py` on the project as it is, then on a copy with `patch.diff` applied:

| | Before | After |
|---|---|---|
| The report's script (3 samples, 35 basis functions) | **LinAlgError** | builds; the PCE returns the 3 given outputs |
| Leave-one-out error, 3 samples, 35 unknowns | **LinAlgError** | equals a refit without each sample |
| Leave-one-out error, 19 or 20 samples, 20 unknowns | **LinAlgError** | equals a refit without each sample |
| Leave-one-out error, 21 or 40 samples, 20 unknowns | equals a refit | equals a refit |

**The project's own tests** (the whole suite, commit `a0e84945f266`, Python 3.13, numpy 2.6.0, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 52 | 0 | 0 |
| After | 53 | 0 | 0 |

No test changed outcome. The extra pass is the new regression test, which fails without the fix.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`build` fits the coefficients with `numpy.linalg.lstsq`, which accepts any number of samples. It then computes the
leave-one-out error in `lstsq_loocv_error`, which calls `numpy.linalg.solve`. That needs a square matrix, and the matrix
is square only when there are more samples than basis functions.

The patch uses `lstsq` there too when there are not enough samples. That gives the minimum-norm solution, the same choice
the fit makes. It adds 10 lines to `UncertainSCI/utils/linalg.py` and removes 3, and adds one test. With more samples
than basis functions the calculation is the same as before.

The issue is labelled `numpy2`, but numpy 1.26.4 refuses a non-square matrix with the same message.

## What to decide before merging

- **Should this build at all?** The reporter thought the fix might be as simple as checking the user's input, or that the
  bug might come from numpy 2. This patch does neither: it makes the build work. We found nothing in the docs or code that forbids fewer samples than basis functions, and
  the fit already handles it. (Samples the library generates itself number 10 more than the basis functions by default.) But such a PCE passes through every sample and can be far off elsewhere. You may prefer an
  error with a clear message, or a warning. The patch adds neither.
- **Why not use `lstsq` always?** It would be simpler. On a 310 x 300 problem we estimated it at about 5 to 6.5
  times slower than the present calculation, so the patch keeps `solve` where it works.

## What this does not show

- That a PCE built this way is accurate. We checked only that it returns the given samples and that the error metric
  matches its definition.
- `adapt_expressivity` still fails after such a build, now with a `TypeError`: an exact fit gives it no residual to work
  with. The mean, standard deviation, sensitivities, quantiles and `adapt_robustness` ran without an error in one example
  (`other_inputs.py`); we did not check their values.
- When two samples are almost the same point (they differ by 1e-14), the error is about 1e13 and agrees with a refit to
  1% only. Exactly repeated samples agree.
- When there are more samples than basis functions but the matrix is rank deficient, the metric does not match a refit.
  That was so before, and the patch does not change it.
- Many of the project's tests use new random inputs on each run, so the two recorded runs did not see the same numbers. The
  reviewing agent ran both again with one fixed seed (`UNCERTAINSCI_TEST_SEED=127`): the same outcome for every test.
- One Python version on one platform. The report came from Windows.
- The issue was read through summaries by a page-reading model, not word for word. On 28 December 2026 it had no comment
  and no linked pull request, and the project had no open pull request.
- A second AI agent, which did not write the patch, re-ran the tests both ways and tried 17 more inputs
  (`python check_patch.py review_inputs.py`): 14 raise `LinAlgError` before, none is wrong after. No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The contribution guide (`docs/dev_docs/contribute.md`) says nothing about AI-written patches, so the sender should say
that an AI wrote it. The guide asks people to volunteer on the issue first, follow the surrounding style, keep pull
requests small and add tests. `autopep8` and `flake8` with the project's settings report nothing on the changed files.
