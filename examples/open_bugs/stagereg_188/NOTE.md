# stagereg #188: the residual scale of `GammaVarianceStage` ignores `sample_weight`

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with 'stagereg @ git+https://github.com/GroupiSP/stagereg@5d1e4844d5d47257f2077073f77163e4bfc31287' --with jax==0.11.1 --with flax==0.12.9 --with optax==0.2.8 --with numpy==2.5.2 python check_patch.py

It runs the report's case on `main` (`5d1e4844d5d4`), then on a copy with `patch.diff` applied. One real row has squared
residual 1; one padded row, with weight 0, has squared residual 100.

| | Expected | Before | After |
|---|---|---|---|
| The report's call | 1.0 | **50.5** | 1.0 |
| Scale set by `GammaVarianceStage.prepare` | 1.0 | **50.5** | 1.0 |
| Head's variance before training, with padding / without | 1.0 | **50.5** | 1.0 |

**The project's own tests** (Python 3.13, the versions in `uv.lock`, Linux, CPU). This is part of the suite, not all of it:

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 437 | 2 | 0 |
| After | 438 | 2 | 0 |

No test changed outcome. The extra pass is the new test, which fails without the fix. `python compare.py` recounts this
from `outcomes.json`. The same two tests in `tests/test_built_distribution.py` fail before and after:

- The clean install of the wheel takes the newest JAX and Flax, and `import stagereg.jax` then fails.
- `CITATION.cff` lists one author and `pyproject.toml` two.

## Please decide first: the documents called this intended

ADR 0016 says "The scale is one unweighted scalar over every target element", and the docstring of
`_mean_squared_residual` said the same. We treated the issue as a bug because the reporter's account name,
`debrevitatevitae`, is also the author name on the newest commit on `main`. The patch therefore changes that sentence of the ADR. If the unweighted mean was a
deliberate choice, this patch is not wanted.

## Cause and fix

`_mean_squared_residual` divided the sum of the squared residuals by their number. The cached batches carry
`sample_weight`, and the training loss uses it, but this function never read it.

It now divides the weighted sum by the sum of the weights. It lines the weights up with `align_sample_weight`, the
helper the losses already use. Batches without weights go through the same arithmetic as before.

The patch changes one function and two docstrings in `src/stagereg/jax/supervised_staged.py`, adds one test, and adds a
changelog entry.

A wider check: add `other_inputs.py` to the end of the command above. It compares 350 random cases with
`numpy.average`: one or three outputs, one to four batches, several weight shapes. With absent or equal weights, all are
right before and after. With weights that differ between rows, 188 of 210 were wrong before and none after.

## Two cases that now raise an error

- If every training weight is zero, `prepare` raises its existing "positive finite mean" error. It used to set the
  unweighted mean.
- If the weights do not fit the targets, `prepare` raises the error that the loss would otherwise raise in training.

## What this does not show

- Not run, because our machine was too busy: the tests for the posterior stage, Bayes by Backprop, MC dropout, pSGLD,
  distributions, mean-variance estimation, tracking, and three of the clustered-data files. `result.json` lists them.
  Some of them train a variance stage. **CI should run them.**
- No existing test gives the variance stage weights, so the unchanged results show that nothing else broke, not that the
  fix is right.
- The effect on a trained model was not measured, only the scale and the head's starting variance.
- A `nan` residual in a row of weight 0 still raises an error, as before.
- One platform and one Python version.
- The issue was read only as a page-reading model's summary. It says the issue proposes an approach, but not which, so
  this patch was not compared with it.
- No second agent and no person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The project has no rule on AI-written patches; it keeps instructions for coding agents in `AGENTS.md`. Its contributing
guide asks for:

- an issue in which you say you would like to work on it, before any code. **Not done:** #188 is someone else's issue,
  so ask there first;
- a draft pull request to `main`, linked to the issue;
- `pre-commit`, `pytest` and `mkdocs build --strict` passing. The docs build passes, and ruff and docformatter, at the
  versions `pre-commit` uses, report nothing on the changed files. `pre-commit` itself was not run, and `pytest` only in
  part, as above.
