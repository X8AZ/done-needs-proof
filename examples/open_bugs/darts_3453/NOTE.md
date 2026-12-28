# darts #3453: one exact step makes a wrong forecast score as perfect

**Check it in two minutes** (needs `uv` and `git`; downloads darts at commit `3654e67cd688` and its dependencies, about
600 MB unpacked; nothing is compiled):

    uv run --quiet --no-project --python 3.13 --with 'darts @ https://github.com/unit8co/darts/archive/3654e67cd6886e1593f4e2058312bc544d4deded.zip' --with numpy==2.5.5 --with pandas==3.1.2 python check_patch.py

It runs `reproduce.py` on that commit, then on a copy with `patch.diff` applied. The report's series is always 2:

| Forecast | MAE | MASE, MSSE, MARRE before | After | RMSSE, both times |
|---|---|---|---|---|
| 2, 2, 2, 2 | 0 | 1, 1, 0 | 1, 1, 0 | 1 |
| 3, 3, 3, 3 | 1 | NaN, NaN, NaN | NaN, NaN, NaN | NaN |
| 2, 1002, 1002, 1002 | 750 | **1, 1, 0** | NaN, NaN, NaN | NaN |

Wrong answers are in bold.

`python check_patch.py other_inputs.py` (same `uv` line) compares 9117 answers on random inputs with a plain NumPy
calculation. Before, 1187 were wrong, each a perfect score where NaN is right. After, none. Where the scale is not zero,
all answers were right both times.

**The project's own tests** (the metric tests and the files near code that uses metrics, listed in `result.json`):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 3194 | 0 | 27 |
| After | 3197 | 0 | 27 |

No test changed outcome. The three extra passes are the new test's three cases, which all fail without the fix.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`mase`, `msse` and `marre` averaged the per-step results of `ase`, `sse` and `arre`. When the scale is zero, those give NaN
for a wrong step and the perfect score for an exact one. `np.nanmean` then dropped the NaNs and kept only the exact
steps.

The patch averages the errors first and divides once, as the docstring formulas of MASE and MSSE are written. `mase` and
`msse` now have the same body as `rmsse`, and `marre` works like `wmape`. The docstrings already promise NaN when the
numerator is not zero, so they are unchanged. The code change is 29 lines added and 31 removed, in one file.

## Worth knowing

- **Some scores that were 1 or 0 become NaN.** `backtest()` and `gridsearch()` ignore NaN, so such a forecast is now left
  out instead of counting as perfect. If every parameter set gives NaN, `gridsearch()` raises the error it already has
  for that.
- **`ase`, `sse` and `arre` are unchanged.** An existing test asks for their per-step results. With
  `time_reduction=np.nanmean` they still average only the exact steps, so they can still differ from `mase`, `msse` and
  `marre` here.
- Averaging over components still ignores NaN. The report leaves that out too.
- Other scores may differ in the last digits, because the order of averaging and dividing changed.

## What this does not show

- The whole test suite. A wider run was stopped at about 25% after 6 minutes on this busy machine.
- The parts that need torch, polars or plotly: these are not installed here, and most of the skipped tests need them.
- One platform and one set of library versions (Linux, Python 3.13).
- Nobody but the AI that wrote it has checked it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

- **Do not open a pull request yet.** `CONTRIBUTING.md` and `AGENTS.md` accept one only for an issue that a maintainer has
  labelled `ok`. On 27 December 2026 this issue did not have the label, and someone else had offered to fix it. The first
  step is a comment on the issue, by a person.
- The project allows AI help only when a person drives the work, understands every line, can explain it in review and
  says in the pull request which tool was used and for what.
- It asks for a line under "Unreleased" in `CHANGELOG.md`. It is **not in the patch**, because entries carry a pull
  request number and the contributor's name. Possible text, under "Fixed": "Fixed `mase()`, `msse()` and `marre()`
  returning a perfect score when the denominator is zero and the forecast is exact at only some time steps. They now
  return `NaN`, like `rmsse()`."
- The branch name should start with `fix/`, and the text should say `Fixes #3453`.
- `ruff` 0.7.2, the version in the project's `pre-commit` file, reports nothing on the changed files. `pre-commit` itself
  was not run.
