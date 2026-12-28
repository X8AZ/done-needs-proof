# precise #92: `OASCovariance` takes 5 observations for 100

**Check it** (needs `uv` and `git`; took about 45 s here on a busy machine):

    uv run --quiet --no-project --python 3.13 --with 'precise @ git+https://github.com/microprediction/precise@6ad2b4861e9fe0b7a6d9cbb34b4e868bfda896ec' --with numpy==2.5.5 python check_patch.py

It runs `reproduce.py` with `main` (`6ad2b4861e9f`), then with a copy that has `patch.diff` applied.

| Case (20 variables) | Before | After |
|---|---|---|
| The report: 5 observations, `r=0.01`; batch OAS for 5 shrinks by 0.827 | **shrinks by 0.048**, condition number 160, log score -242.2 | 0.827, 2.69, -30.2 |
| The same, `r=0.05` | **0.233** | 0.827 |
| 7 decay rates from 0.001 to 1, each at 14 stream lengths from 2 to 500: same as batch OAS at the sample size the weights have? | **no in 84 of 98** | yes in all 98 |
| `EwaCovariance`, `LedoitWolfCovariance`, `EmpiricalCovariance` on one stream | | exactly the same |

The sample size in the third row is measured, not taken from a formula: fed the rows of an identity matrix,
`EwaCovariance.location_` is the vector of weights, and the size is `1 / sum(weights**2)`.

**The project's own tests** (the whole suite): 838 passed before, 845 after, none failed or skipped. The 7 extra passes
are the cases of the new test; all 7 fail without the fix. `python compare.py` recounts this from `outcomes.json`.
`ruff check` and `mypy` pass.

## Cause and fix

`OASCovariance` set `n = max(1/r, 2)` at all times. But `ewa_update` averages the first `n_burn` observations equally, so
until then `n` is simply their count. After that it moves to `(2-r)/r`, about twice `1/r`.

The patch adds `ewa_n_eff(state)` beside `ewa_update` in `precise/_state.py` (13 lines) and calls it in `precise/oas.py`
(2 lines in, 3 out). It needs nothing new in the state, so old checkpoints still load. One test and a changelog line are added.

The issue suggests the count during burn-in and a tracked `sum_w2` after it. The patch gives the same number from a formula
instead of a new state key; `review_inputs.py` tracks `sum_w2` step by step and the results agree.

## For the maintainer to know

- **Every `OASCovariance` result changes**, not only early ones: a settled stream is now shrunk by about half as much.
- **On settled streams that was slightly worse in our small trial.** Mean log score over 300 made-up streams with two
  common factors: -31.70 before and -31.76 after (`r=0.01`, 800 observations); -32.47 and -32.58 (`r=0.05`, 200). Early
  on it was much better: -190.1 and -36.7 (`r=0.01`, 5 observations). `check_patch.py` prints all 14 pairs.
- `EwaNonlinearShrinkageCovariance` and `SchurConditionalCovariance` use `min(n_samples, (2-r)/r)`. That would be a
  shorter patch, but is only close: at `r=0.5` it says 3 for 5 equally weighted observations, and at `r=0.001`, 500
  observations in, it says 500 where the weights give about 381. Those two classes were not touched.
- `LedoitWolfCovariance` also uses `1/r`, and does not shrink at all during burn-in. Not touched.
- The lower limit of 2 is gone: for `r` above 2/3 the true size is below 2. At `r=1` the result is now a multiple of the identity.
- The model behind `suggest()` was fitted with the old `OASCovariance`. It was not refitted, nor were the scripts in
  `research/` or any figures in the papers rerun. The online spectral calibration paper has an OAS column in a results table.

## What this does not show

- OAS is derived for equally weighted Gaussian data. Putting an effective size into it after burn-in is an approximation,
  before and after this patch.
- All data here are made up. One platform (Linux): the project's tests on Python 3.14, `check_patch.py` on 3.13.
- The issue was read through summaries by a page-reading model, not word for word.
- No person has reviewed this. A second AI agent, which did not write the patch, re-ran everything and tried 11 more inputs:
  9 wrong before, none after (`python check_patch.py review_inputs.py`, in the same environment as above).

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

`CONTRIBUTING.md` welcomes contributions made with AI help: the sender is responsible for the change, it must come with
tests, and the pull request must say an assistant was used. It also asks for one topic per pull request, a line
under "Unreleased" in the changelog (included), and passing `pytest`, `ruff check` and `mypy`. The issue was opened by the
maintainer, who may already plan a fix.
