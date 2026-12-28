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

**The project's own tests** (the whole suite; Python 3.13, the versions in `uv.lock`, Linux, CPU):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 708 | 2 | 2 |
| After | 711 | 2 | 2 |

No test changed outcome. The three extra passes are the new tests, which fail without the fix. `python compare.py`
recounts this from `outcomes.json`. Two tests in `tests/test_built_distribution.py` fail before and after:

- The clean install of the wheel takes the newest JAX and Flax, and `import stagereg.jax` then fails.
- `CITATION.cff` lists one author and `pyproject.toml` two.

The two skipped tests, in `tests/jax/test_tracking_run.py`, need `tensorboardX`, which was not installed.

## Please read first: the issue asks for this fix, and its author may be writing it

We read the issue page on 28 December 2026 through a page-reading model, not word for word. It proposes a weighted mean
through `align_sample_weight`, which is what this patch does. It asks for tests of a zero-weight row, of weights per time
step and of weights that are all zero; the patch has all three. **It also carries the
form's line "I would like to work on it"**; we could not see whether that box is ticked. So ask on the issue, and offer the
patch there, before opening a pull request. No pull request was open that day.

The issue does not mention ADR 0016, which says "The scale is one unweighted scalar over every target element". The patch
changes that sentence. If the unweighted mean was a deliberate choice, this patch is not wanted.

## Cause and fix

`_mean_squared_residual` divided the sum of the squared residuals by their number. The cached batches carry
`sample_weight`, and the training loss uses it, but this function never read it.

It now divides the weighted sum by the sum of the weights. It lines the weights up with `align_sample_weight`, the
helper the losses already use. Batches without weights go through the same arithmetic as before.

The patch changes one function and its docstring, the docstrings of `GammaVarianceStage.prepare` and `ResidualScale`, and
one sentence of ADR 0016. It adds three tests and a changelog entry.

A wider check: add `other_inputs.py` to the end of the command above. It compares 350 random cases with
`numpy.average`: one or three outputs, one to four batches, several weight shapes. With absent or equal weights, all are
right before and after. With weights that differ between rows, 188 of 210 were wrong before and none after.

A second agent tried 14 more inputs, in `review_inputs.py` (run it the same way). They include padded sequences, one mask
over three outputs, and a batch that is all padding. In one of them the head was trained for 100 epochs with a summed
loss, with and without two padded rows. The variance it learned is now the same (0.0009 to 0.0013); before, the padded
run learned 8 to 15.

## Cases that now raise an error in `prepare`

- **A loss of your own with weights that fit the loss but not the targets.** Example: targets `(B, T, 3)`, weights
  `(B, T)`, and a loss that averages over the three outputs before it applies the weights. This trained before; now
  `prepare` raises "sample_weight must be broadcastable". Weights of shape `(B, T, 1)` fit the targets. With the
  default loss, such weights already raised an error in training.
- **Every training weight is zero.** `prepare` raises its existing "positive finite mean" error, as the issue asks. It
  used to set the unweighted mean.
- **Weights that sum to zero because some are negative.** The same error.

## What this does not show

- No existing test gives the variance stage weights, so the unchanged results show that nothing else broke, not that the
  fix is right.
- The effect on a trained model was measured only on that six-row example, not on real data.
- A `nan` residual in a row of weight 0 still raises an error, as before.
- One platform and one Python version.
- The issue also suggests, as separate items, saying in the docstring of `Batch.sample_weight` that weights per time step
  are supported, and a built-in weighted mean for `make_supervised_loss`. This patch does neither.
- A second AI agent reviewed this. No person has.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the tests and this note. Nothing has been sent to the project.

The project has no rule on AI-written patches; it keeps instructions for coding agents in `AGENTS.md`. Its contributing
guide asks for:

- an issue in which you say you would like to work on it, before any code. **Not done:** #188 is someone else's issue,
  so ask there first;
- a draft pull request to `main`, linked to the issue;
- `pre-commit`, `pytest` and `mkdocs build --strict` passing. The docs build passes, and ruff and docformatter, at the
  versions `pre-commit` uses, report nothing on the changed files. `pre-commit` itself was not run, and `pytest` has the
  two failures above, with and without the patch.
