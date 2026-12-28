# mne-bids #1762: `MiscChannelCount` leaves out bio channels

**Check it in two minutes** (needs `uv` and `git`; downloads the mne-bids 0.21.0 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with mne-bids==0.21.0 --with mne==1.13.2 --with numpy==2.5.5 --with pybv==0.9.0 --with edfio==0.4.18 python check_patch.py

It writes a small made-up recording to BIDS, first with 0.21.0 as released, then with `patch.diff` applied:

| 3 EEG, 1 bio, 2 misc channels | `MiscChannelCount` in `*_eeg.json` | MISC rows in `channels.tsv` |
|---|---|---|
| Before | 2 | 3 |
| After | 3 | 3 |

The report's own file gives the same numbers (22 EEG, 1 bio, 2 misc). With the MNE testing data, add
`reproduce.py path/to/NihonKohden/MB0400FU.EEG` to the end of the command. On the dataset written from that file, BIDS
validator 3.1.1 gave `MISC_CHANNEL_COUNT_MISMATCH` before the patch and not after; its other warnings did not change.

**The project's own tests** (all of `mne_bids`, with the validator, commit `b5903efaf825`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 568 | 1 | 3 |
| After | 568 | 1 | 3 |

No test changed outcome. The one failure, `test_open_lock_readonly_parent_falls_back`, needs a folder that cannot be
written to, and our machine runs as root. `python compare.py` recounts the table from `outcomes.json`.

## Cause and fix

`channels.tsv` lists MNE's `bio` channels as MISC, because BIDS has no bio type. The sidecar counted only `misc`
channels. The patch adds the bio channels to that count: 4 lines added and 1 removed in `mne_bids/write.py`.

The test is 13 lines in the existing `test_eegieeg`, so there is no new test name. It compares all six channel counts
with `channels.tsv` for six file formats. Without the fix it fails for NihonKohden (2 instead of 3) and passes for the
other five.

## What to know before merging

- **All data types change, not only EEG.** iEEG, MEG and EMG recordings with bio channels had the same wrong count. Add
  `other_inputs.py` to the end of the command to see seven made-up recordings: five wrong before, none after.
- **Files already written keep the old count** until they are written again.
- **The count is not derived from the shared mapping.** The report expects both files to use one mapping. `misc` and
  `bio` are the only types mapped to MISC today, so adding them up gives the same result with a smaller change. If
  another type is mapped to MISC later, the count needs it too; the test notices only if one of its files has that type.

## What this does not show

- One platform, one Python version and one MNE version (1.13.2). The project also supports the previous MNE release.
- NIRS recordings were not tried with bio channels. The count is computed in the same place for them.
- The example gallery was not run.
- We read the issue through a page-reading model's summary, not word for word.
- We did not check whether a pull request for this already exists.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person has reviewed it, and nothing has been sent to
the project.

The project's `AGENTS.md` allows AI help with conditions that matter here:

- The person who submits must review and understand the change, and disclose the AI use in the pull request description.
- "Do not paste agent-written text into issues, PRs or, comments." **So this note must not be pasted there**; the
  description has to be in the submitter's own words.
- No AI co-author line in the commit.
- The title starts with `[MRG]`, the description says "closes #1762", and `doc/whats_new.rst` gets a line under "Bug
  fixes". That line is **not in the patch**: it needs a pull request number and the author's name. First-time
  contributors are also added to `doc/authors.rst` and `CITATION.cff`.
- `ruff check` reports nothing, and `ruff format` leaves both changed files alone. The full `pre-commit` run was not done.
