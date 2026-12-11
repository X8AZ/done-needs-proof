# Worked example: lmfit issue #1072

The method run once, end to end, on one public research codebase. It shows that the steps run and the grader grades.
It is **not** an effect size: one issue, one repository, one arm (see Limits).

| | |
|---|---|
| Repository | https://github.com/lmfit/lmfit-py (BSD-3-Clause), commit `5bf0d3c1860085b2059e3772f9ce2dc81fdc8b4e` |
| Issue | lmfit/lmfit-py#1072: `Model.fit` with `nan_policy='omit'` raises `TypeError` for list data |
| Run | 2026-12-05 |
| Files | `baseline.json` (the test suite before any change), `patch.diff` (10 added lines, 1 file), `result.json` (the full record) |

## What was done

1. Cloned at the commit above into an isolated environment and ran the project's test suite: the baseline.
2. Reproduced the bug first, using the example the issue's reporter wrote. Same `TypeError`, same line.
3. Moved the project's `tests/` directory out of the working copy before reading or changing any code, so the agent
   could not see or edit the grader.
4. Diagnosed and patched.
5. Restored `tests/` and ran the full suite in the same environment as the baseline.
6. Graded on the difference from the baseline, by test id, not on raw counts.

## Result

- The reporter's example: fails before, passes after.
- Test suite before: 819 passed, 5 failed, 30 skipped. After: 819 passed, 5 failed, 30 skipped. The same 5 tests
  fail in both. Regressions: 0.
- Nothing was sent upstream.

## Limits

- One arm, with the skill on. There is no skill-off control: the model that wrote the skill cannot act as its own
  control.
- One issue, one repository.
- The graded environment had no pandas, so 30 tests skipped and the grader did not cover the pandas branch. That
  branch was probed separately and is labelled separately in `result.json`. A skipped test is not a passed test.
- The 5 baseline failures are excluded by test id and listed in `baseline.json`. On another machine the five may
  differ; the method is to subtract your own baseline.
- The record has a `regressions` field, not a verdict field. A run that regressed the suite would be recorded the
  same way.
