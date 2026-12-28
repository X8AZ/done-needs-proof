# allocation #101: `StreamingRiskParity` gives a name another name's risk budget

**Check it** (needs `uv` and `git`):

    uv run --quiet --no-project --python 3.13 --with 'allocation @ git+https://github.com/microprediction/allocation@f4a4de3fa50bbb82cca3b2299465689a77627294' --with numpy==2.5.5 --with winning==1.7.1 python check_patch.py

It runs `reproduce.py` with `main` (`f4a4de3fa50b`), then with a copy that has `patch.diff` applied.

| Case | Before | After |
|---|---|---|
| The report: budgets 0.1, 0.2, 0.3, 0.4 for A to D, then A leaves | B, C, D get **0.2412, 0.3411, 0.4177** | 0.2748, 0.3366, 0.3886, as the report expects |
| The report: E and F join, with no budget | **`IndexError`** | `ValueError: no budget for ['E', 'F']; pass budgets as a dict {id: budget}.` |
| 20 random streams of 8 names that come and go: largest gap between a name's share of risk and its share of the budgets | **88 points** | 0.00 points |
| An array with a NaN or a negative budget | silently **equal weights** | `ValueError: budgets of [...] must be finite, non-negative and not all zero.` |
| No budgets, names come and go; array budgets, names fixed (one stream each) | | exactly the same |

The third row does not rely on the solver: it computes each share as `w_i (C w)_i / (w' C w)` from the weights. The
fourth row is in `review_inputs.py`, 11 more inputs run by `check_patch.py review_inputs.py`: all 11 are wrong before,
none after (5 of them pass a dict, which was not accepted before).

**The project's own tests** (the whole suite): 339 passed and 4 skipped before, 344 passed and 4 skipped after, none
failed. The 5 extra passes are the cases of the 2 new tests; all 5 fail without the fix. The 4 skips need `skfolio`, which
was not installed. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`_recompute` passed `self.budgets` straight to `risk_parity_weights`, which reads it by position. The positions are the
sorted names present at that step, so they shift when a name leaves or joins.

The patch (`allocation/keyed.py`, 36 lines in, 4 out, and one test file) ties budgets to names:

- `budgets` can now be a dict `{id: budget}`, as `clusters` and `expected_returns` already can in this file.
- An array still works. It is matched once, in sorted order, to the names in the observation that gives the first
  portfolio, and those names keep their budgets, also when they leave and return.
- Budgets are checked before the observation is used, so after an error the caller can drop the name and carry on.
  NaN, negative and all-zero budgets are refused, as the issue asks.

## For the maintainer to decide

- **Arrays are treated more loosely than the issue suggests.** It asks for `{asset_id: budget}`, which the patch adds,
  and says that if arrays stay they should need an explicit list of names and refuse any change of names. The patch
  takes the names from the first portfolio's observation and lets them leave and return.
- **Some code that ran will now stop with an error.** If the number of names in that first observation differs from the
  length of the array, it is a `ValueError`. An array that was too long used to be cut short silently.
- An active name without a budget is an error too. `expected_returns` uses 0 for a missing name; here that would
  quietly leave the name out, so the patch does not.
- An array is only as safe as that first observation: if one name has been swapped for another by then, the count
  matches and the budgets go to the wrong names. A dict avoids this.
- A pandas Series is still read as an array: its labels are ignored, as before.
- The batch `RiskParity` was not touched; it has no names.

## What this does not show

- All data here are made up, and one platform was used (Linux, Python 3.13; the project's CI runs 3.10 to 3.12).
- The issue was read through summaries by a page-reading model, not word for word.
- No person has reviewed this. A second Claude agent, which did not write the first version, re-ran everything and
  added the checks on bad budgets; its findings are under `review` in `result.json`.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the tests and this note. Nothing has been sent to the project.

The repository has no contribution guide and says nothing about AI-written patches in the files we looked at, so ask
first and say an AI wrote it. The issue was opened by the maintainer, who may already plan a fix.
