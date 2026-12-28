# sktime #12582: `Macroeconomic` reports 14 dimensions but returns 12 columns

> **Hold: look at pull request #12587 before sending.** A page-reading model's summary of the issue page, read on
> 28 December 2026, shows that number near the title but also says no pull request is linked. We did not open it. If it
> fixes this issue, do not send this patch. The summary also says the reporter proposes the same three edits and a test
> like this one, as a first contribution to sktime.

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with 'sktime @ git+https://github.com/sktime/sktime@eeb1f3207a6c5061a4b5c201f8204acde85e8341' --with pandas==3.1.2 --with statsmodels==0.15.0 python check_patch.py

It runs `reproduce.py` on `main` (`eeb1f3207a6c`), then on a copy with `patch.diff` applied.

| Dataset | Columns in `y` | `n_dimensions` before | After |
|---|---|---|---|
| `Macroeconomic` (the report) | 12 | **14** | 12 |
| The other seven that need no download | 1 | 1 | 1 |

**The project's own tests** nearest the code (Python 3.13, Linux, no network):

| | Passed | Failed | Skipped | Expected failure |
|---|---|---|---|---|
| Before | 626 | 32 | 13 | 4 |
| After | 641 | 35 | 13 | 4 |

No existing test changed outcome. `python compare.py` recounts this from `outcomes.json`.

- The 18 extra results are the new test, run once per dataset case: 15 pass, 3 fail.
- **Those 3 fail because their data must be downloaded**: `ForecastingData` (two cases) and `Solar` with
  `return_full_df=True`. They fail the same way without the fix, and `test_tag_is_univariate` already fails on the same
  three here. With made-up data in place of the download the comparison holds for all three (`downloads_simulated.py`).
- The 32 earlier failures also come from missing downloads.
- Without the fix the new test fails on `Macroeconomic` with `assert 12 == 14`.

## Cause and fix

The `statsmodels` table has 14 columns. The loader turns `year` and `quarter` into the time index and drops them, so `y`
has 12. sktime documents `n_dimensions` as the number of columns in `y`, so the tag was wrong, not the data.

The patch changes 14 to 12 in three places: the tag, the docstring of `Macroeconomic` and the docstring of
`load_macroeconomic`. It adds `test_tag_n_dimensions` next to the other `test_tag_*` tests, so every case those tests
load is now checked. That leaves out `M5Dataset` and all but 2 of the 56 `ForecastingData` names. No test compared this
tag with the data before.

A second agent's 14 other checks (`python check_patch.py review_inputs.py`): the 8 on `Macroeconomic`, such as the class
tag, a clone, the registry lookup and the two docstrings, were wrong before and right after. The 6 on other datasets
were right both times.

## What this does not show

- **The three download cases against the real servers.** Your CI will be the first to run them. The solar case assumes that
  the server sends only the columns the loader names; if it sends more, the new test fails there and the `Solar` tag is
  what needs a look.
- When the solar server cannot be reached, the loader returns a stored single column, so the new test fails for `Solar`
  with `return_full_df=True` (`assert 1 == 3`). `test_tag_is_univariate` already fails there in the same way.
- `ForecastingData("m3_other_dataset")` is tagged as not univariate but keeps the default `n_dimensions` of 1. Its data
  must be downloaded, so we do not know which tag is wrong, and left it alone.
- The whole test suite. We ran `sktime/datasets`, `sktime/registry`, the ARDL and VARMAX tests, and the general object
  tests for `Macroeconomic`; `result.json` has the commands. `M5Dataset` is excluded from these tests by its own tag.
- One platform and one Python version; the report is from Windows and Python 3.15.
- Code outside sktime that reads the tag and expects 14 would now get 12.
- We read the issue through a page-reading model's summary, not word for word.
- A second AI agent re-ran everything in a fresh clone, got the same outcome for every test id, left the patch unchanged
  and corrected this note. No person has reviewed it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

- The pull request template asks an LLM to start its text with the header
  "LLM generated content, by (your model name)". Here: **LLM generated content, by Claude Opus 5.6**.
- The title must start with a tag, here `[BUG]`, and the text should say `Fixes #12582`.
- It asks contributors to add themselves to `.all-contributorsrc`. **Not done**: that is for the person who sends it.
- `ruff` at the version in the `pre-commit` file reports nothing on the three files. `pre-commit` itself was not run.
- **The reporter offered to send a fix**, so ask on the issue first (see the top of this note).
