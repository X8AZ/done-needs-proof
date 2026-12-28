# pvtrace #63: `Distribution` ignores the spacing of `x`, so sampling is wrong on uneven grids

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.12 --with 'pvtrace @ git+https://github.com/danieljfarrell/pvtrace@788d5fffb13ec479a533e29fa4f0e04b7f293f77' --with numpy==2.5.5 python check_patch.py

It runs these cases at commit `788d5fffb13e`, then on a copy with `patch.diff` applied:

| | Expected | Before | After |
|---|---|---|---|
| The report's uneven grid, `exp(-x)` on 0 to 5: `lookup(1.0)` | 0.636 | **0.987** | 0.636 |
| Same grid: mean of 200,000 samples | 0.966 | **0.438** | 0.966 |
| Same function, even grid: `lookup(1.0)` | 0.636 | 0.636 | 0.636 |
| Flat 500 to 700 nm emission table with points at 500, 510, 520, 700: mean wavelength from `Luminophore.emit` | 600 nm | **544 nm** | 600 nm |

**The project's own tests** (all of `tests/`; Python 3.12, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| As your CI runs it, before | 102 | 0 | 15 |
| As your CI runs it, after | 103 | 0 | 15 |
| With the compiled engine built, before | 113 | 0 | 4 |
| With the compiled engine built, after | 114 | 0 | 4 |

No existing test changed outcome (`python compare.py` recounts this from `outcomes.json`). The extra pass is the test the
patch adds, `test_non_uniform_grid`, which fails without the fix. The last 4 skips are the project's own skip marks.

## Cause and fix

The cumulative sum added the mean height of each interval but not its width. One line in
`pvtrace/material/distribution.py` now multiplies by `np.diff(x)`. On an even grid the widths cancel, so nobody using
`linspace` or `arange` was affected.

- **Wider check:** add `other_inputs.py` to the end of the command above. It compares 1,000 random spectra with exact
  areas. Of 500 uneven grids, all were wrong before and none after. All 500 even grids were right both times.
- **Whole simulation:** in `both_engines.py` a dye emits evenly from 500 to 700 nm. Before, 68% of the rays leaving the
  Python tracer and 66% of those leaving the compiled engine were below 520 nm; after, 10% in both, as expected. The
  compiled engine takes its table from `Distribution`, so the same line fixes it. This needs the engine built; our
  output is in `both_engines.txt`.

## What this does not show

- Results will change for anyone who simulated with an uneven emission or lamp spectrum. That is the point of the fix,
  but it may deserve a line in the release notes. The patch has no changelog entry: the top section of `CHANGELOG.md`
  is 3.0.0, and we did not check whether that is released.
- Within one interval, values are still drawn evenly rather than along the slope between its two ends, as before. It
  matters only where a spectrum changes a lot in one step.
- `hist=True` is unchanged. It takes `y` as the weight of each point, whatever the spacing.
- One platform and one Python version.
- We read a page-reading model's summary of the issue, not its own words. The summary says the issue suggests a fix; we
  did not see it, so we cannot say whether this one is the same. No linked pull request was found on 2026-12-28; check
  again before sending.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule on AI-written patches. The README asks for a unit test with new code, which is included, and for people
to make contact before doing a lot of work. A short comment on the issue, saying that an AI wrote this, should come
before a pull request.
