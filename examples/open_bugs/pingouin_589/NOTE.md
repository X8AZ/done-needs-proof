# pingouin #589: `rm_corr` when x or y never varies within a subject

**Check it in two minutes** (needs `uv` and `git`; downloads the pingouin 0.7.0 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with pingouin==0.7.0 --with statsmodels==0.15.0 python check_patch.py

It runs `reproduce.py` on 0.7.0 as released, then on a copy with `patch.diff` applied:

| Data | Before | After |
|---|---|---|
| the report | r = 0.944911, p = 0.015392, dof 3 | NaN, NaN, dof 2 |
| the report, x and y swapped | r = -0.405511, p = 0.594489, dof 2 | NaN, NaN, dof 2 |
| 16 rows, y flat within subjects | r = 0.584229, p = 0.036020, **no warning** | NaN, NaN |
| 16 rows, y flat except in one subject | r = -0.028937, p = 0.925237 | the same |
| 16 rows, both vary | r = -0.031054, p = 0.919783 | the same |

The first three have no right answer: take away each subject's mean and one side is all zeros. The numbers returned
there also depend on the library versions. On the oldest versions pingouin supports, the third row gives r = -0.660824,
p = 0.013933. Yours may differ too.

**The project's own tests** (all of `tests/`, then the docstring examples; commit `45728debeabc`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 207 + 78 | 0 | 0 |
| After | 207 + 78 | 0 | 0 |

No test changed outcome. There is no new test name because the regression test is six lines added to `test_rmcorr`, where
the project keeps its `rm_corr` checks. With those lines and without the fix, `test_rmcorr` fails.
`python compare.py` recounts this from the outcome of every test, in `outcomes.json`.

## Cause and fix

`rm_corr` fits an ANCOVA with one intercept per subject. If x is flat within subjects, the intercepts already explain it
and its slope can be anything. If y is flat, nothing is left to explain and r is a ratio of rounding errors.

The patch checks for this before fitting and returns NaN, as `partial_corr` already does for a constant variable. The
degrees of freedom are still given: rows minus subjects minus one. It adds 12 lines to `correlation.py` (3 of them
docstring), a changelog line and the test.

## What to know before merging

- The check is exact. A column that varies within subjects only by rounding still gives meaningless numbers.
- `ancova` has the same weakness and is unchanged: with the report's data it still gives x a p-value of 0.015392.
- `plot_rm_corr` is unchanged and still draws lines for such data.
- NaN comes without a warning, as in `partial_corr`. A warning would be a one-line addition.
- One row per subject still raises the same unclear `ValueError`.

## What this does not show

- It was not compared with the `rmcorr` R package. The expected values come from the definition: the correlation after
  subtracting each subject's mean.
- On the oldest supported versions only `tests/test_correlation.py` was run (5 passed). One platform. The documentation
  was not built.
- We worked from a summary of the issue, not the issue page. It gives r = -0.147979 for the swapped case; we got
  -0.405511.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. Nothing has been sent to the project.

`docs/contributing.rst` says "AI tools are welcome", and that pull requests which skip its rules may be closed without
review. It asks for:

- an impact rating. Its own scale puts "degenerate inputs (zero variance ...)" at **P3**, minor, which needs an issue
  first; #589 is that issue;
- a summary written by the person sending it, not by an AI. **This note cannot be used for that**;
- a draft pull request, the exact model named, an AI review run and summarised in a comment, and `/simplify` run. The
  last two have not been done;
- a check of other open pull requests for overlap. Not done here;
- validation against R, SPSS, Matlab or JASP for new or modified statistics. Not done, see above.

`ruff` at the project's pinned version reports nothing. There is one maintainer, who says reviews are the bottleneck.
