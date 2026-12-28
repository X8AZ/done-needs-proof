# bento-tools #196: `tl.span` cuts diameters down to whole numbers

**Check it** (needs `uv` and `git`). The run took under a minute here; the first time, `uv` also downloads bento-tools
2.1.4.post2 and its dependencies, more than 1 GB. From this folder:

    uv run --no-project --python 3.11 --with bento-tools==2.1.4.post2 --with numpy==1.26.4 --with pandas==2.3.3 --with shapely==2.0.7 --with pyarrow==21.0.0 --with setuptools==80.10.2 python check_patch.py

It runs `reproduce.py` on the release as it is, then on a copy with `patch.diff` applied:

| Shape | Before | After | Right answer |
|---|---|---|---|
| the report, 2 x 2 square | 2 | 2.828427 | √8 |
| 0.5 x 0.5 square | 0 | 0.707107 | √0.5 |
| 3 x 4 rectangle | 5 | 5 | 5 |
| two separate squares | NaN | NaN | not defined by the project |

**The project's own tests** (all of `tests/`, commit `7ca49cdb7070`, Python 3.11, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 29 | 0 | 0 |
| After | 30 | 0 | 0 |

The extra one is the new test, `test_span_noninteger`; it fails without the fix. No other test changed outcome.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`span` wraps the largest distance in `int(...)`. The patch removes that call: one line in
`bento/tools/_shape_features.py`, as the report points out. The rest of the patch is the test. The column now holds
decimals for every data set; before, it held integers unless a shape gave NaN.

The cut could also take a whole unit off a whole-number diameter: a 3 x 4 rectangle turned by each whole angle from 0
to 89 degrees gave 4 instead of 5 at 2 of the 90 angles, because rounding error left it just under 5.

## Three open pull requests touch this

None is a fix for this issue on `master`.

- [#198](https://github.com/YeoLab/bento-tools/pull/198) and [#200](https://github.com/YeoLab/bento-tools/pull/200) add
  a test for this bug, `test_span_preserves_noninteger_diameter`, marked as a strict expected failure. **With this patch
  that test passes, so pytest reports it as failed** (run here with the two feature test files of #200: 42 passed, that
  1 failed). Whichever is merged second must remove the `xfail` marker; `test_span_noninteger` is then a duplicate.
- [#179](https://github.com/YeoLab/bento-tools/pull/179), a draft from 2025, replaces `tl.span` and `tl.lp` with new
  code. Its new `span` also returns the exact distance. If #179 is about to land, this patch is not needed.

## Decide this before merging: some pattern labels change

`RipleyStats` is the only code in the package that reads the span. A comment there calls it the "max dist between 2
points" on the cell border, which is the exact value. It uses as many radii as before, at slightly different distances.

`tl.lp` uses the cell span, through the Ripley features. On the project's own sample data (15 cells, spans 426 to 795),
the exact spans change the pattern labels of **11 of 2008** cell and gene pairs. For example, "none" goes from 669 to
665 and "nuclear edge" from 175 to 173. `effect_on_lp.py` makes the comparison; its output is in `effect_on_lp.txt`.

The classifier that ships with bento may have been trained on whole-number spans. We do not know, and we cannot say
which labels are more right. If the old labels must stay the same, `RipleyStats` could round the span down itself.

## What this does not show

- The existing tests check that result columns exist, not what is in them. Passing them says little about the numbers.
- Data sets that already store a span column keep the old value until `recompute=True`.
- The docstring says "the longest line segment that fits within the shape". The code measures the largest distance
  between boundary points, which is different for shapes that are not convex. The patch leaves that alone.
- Tested on one platform with Python 3.11. The project's CI also runs 3.10.
- We worked from a page-reading model's summaries of the issue and pull request pages. The code of the pull requests was
  fetched with git and read directly.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. A second agent of the same model re-ran
everything above from a fresh clone, got the same outcome for every test and the same label counts, and tried 16
more inputs (`review_inputs.py`). It left the patch as it was and corrected this note. Nothing has been sent to the
project.

We found no contribution guide and no rule about AI-written patches in the repository. Its CI runs `flake8` for syntax
errors and undefined names, then the tests. `flake8` itself was not run; the same rules in `ruff` report nothing.
