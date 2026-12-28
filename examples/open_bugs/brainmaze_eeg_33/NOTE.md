# brainmaze-eeg #33: `channel_data_rate_thresholding` drops a channel exactly at the threshold and changes its input

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled). In this folder:

    uv run --no-project --python 3.12 --with 'brainmaze-eeg @ git+https://github.com/bnelair/brainmaze-eeg@abe58a9a875c182730b8e217117f26277a0bfd55' --with numpy==2.5.5 --with scipy==1.18.1 --with pandas==3.1.2 --with scikit-learn==1.10.0 --with brainmaze-utils==3.0.0 python check_patch.py

It runs these cases at commit `abe58a9a875c` (`main`), then on a copy with `patch.diff` applied:

| | Expected | Before | After |
|---|---|---|---|
| The report: 8 of 10 samples valid, threshold 0.8 | kept | **dropped** | kept |
| The report: the caller's array afterwards | unchanged | **filled with NaN** | unchanged |
| 7 of 10 valid, threshold 0.8 | dropped | dropped | dropped |
| 1 of 10 valid, default threshold (0.1) | kept | **dropped** | kept |
| Nothing missing, threshold 1.0 | kept | **dropped** | kept |

**The project's own tests** (the whole suite, one run before and one after; Python 3.12, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 1275 | 0 | 5 |
| After | 1276 | 0 | 5 |

No existing test changed outcome. The one new test fails without the fix. The 5 skipped are
`test_janca_matches_live_eeg_forge`, which needs a clone of another project; they do not touch this function.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

The function compared with `<=`, although its docstring says "if the channel data rate is below the threshold". It also
wrote the NaNs straight into the array it was given. The patch compares with `<` and works on a copy, as
`mask_segments_with_nans` in the same file does: 4 lines added and 2 removed in `brainmaze_eeg/preprocessing.py`, and one
test of 21 lines.

**Why not only change `<=` to `<`?** The old code computed the data rate as 1 minus the share of NaNs. That rounds:
`1 - 9/10` is slightly less than 0.1, so a channel exactly at the default threshold would still be dropped. The patch
divides the number of valid samples by the number of samples instead.

`other_inputs.py` (add it to the end of the command above) tries every count of valid samples in channels of 10, 100 and
1000 samples, with the threshold set to exactly that share. Of 1107 such channels, 875 were dropped before and none after;
changing only the sign would still drop 228. Channels one sample below or above the threshold were right both times.

## What to weigh before merging

- **Code that ignores the return value will stop working, without an error.** Calling the function and then using the
  original array worked before, because that array was changed. No other code in this repository or in `brainmaze-utils`
  3.0.0 calls the function; we cannot see your users' code.
- Results change for channels exactly at the threshold. `RELEASING.md` says changed numerical results count as breaking.
- Each call now copies the array, which needs that much more memory.

## What this does not show

- One platform, one Python version, one set of package versions. The oldest versions the project supports were not tried.
- No real recordings were used, only made-up arrays.
- The docstring calls the parameter `dr_threshold` and "drop rate"; the real name is `threshold_data_rate`. Left as it is.
- We read the issue through a page-reading model, not word for word. By that summary the author says a maintainer confirmed
  that `<` is intended; we did not see the maintainer say it. The issue also proposes a fix, which we have not seen.
- On 2026-12-28 no pull request for it was found, but only the first page of the list was read. The author appears to
  belong to the team and may fix it at any time, so check again before sending.
- No person has reviewed this, and no second agent has yet.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule on AI-written patches in the repository. The README asks for a branch from `dev` named
`developer_identifier/feature_name`, a pull request into `dev`, review by a maintainer, and no change to the version number.
`dev` was last changed in December 2025 and is behind `main`. It has the same two faults and the patch applies there (checked
with `git apply --check` at `e4c7f826f0c3`), but we ran the tests on `main` only. Ask which branch they want.
