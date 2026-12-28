# mne-bids #1759: `anonymize_dataset` fails on split FIF files

**Check it in two minutes** (needs `uv` and `git`; downloads the mne-bids 0.21.0 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with mne-bids==0.21.0 --with mne==1.13.2 --with numpy==2.5.5 python check_patch.py

It writes a made-up MEG recording and its empty-room recording, each split in two files, and anonymizes the dataset:

| | Result |
|---|---|
| 0.21.0 as released | `ValueError: Passing a BIDSPath fname with fname.split='02' is unsafe ...` |
| With `patch.diff` | one whole recording and one whole empty-room recording, same samples, dates moved back |

The report's own script gave the same error on `main` (`b5903efaf825`), and works with the patch. To try the report's
file, add `reproduce.py path/to/MNE-testing-data/MEG/sample/sample_audvis_trunc_raw.fif` to the end of the command.

**The project's own tests** (all of `mne_bids`, with the validator, same commit, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 568 | 1 | 3 |
| After | 568 | 1 | 3 |

No test changed outcome. The one failure, `test_open_lock_readonly_parent_falls_back`, needs a folder that cannot be
written to, and our machine runs as root. `python compare.py` recounts the table from `outcomes.json`.

## Cause and fix

`anonymize_dataset` handled each split file as its own recording and kept `split` in the output path. The patch reads
only the first split, which loads all parts, and writes with `split=None`, as the report suggests: 9 lines added and 4
removed, all in that function.

Three of the changes are not in the report. Without them the error is gone but the copy is wrong, with no message:

- the MEG sidecar names an empty-room file that does not exist;
- `InstitutionName` and the other fields that should be carried over are lost;
- the trigger codes in `events.tsv` are renumbered.

The test extends the existing `test_split_size_write`, so there is no new test name. It fails without the patch, and
also when any one of those three changes is taken out.

## What to know before merging

- **The copy may be split differently from the input.** It is written with the default split size, so small files that
  were split come out as one. With the default lowered to 10 MB, the copy was split again and every check still passed.
- **If `split-01` is missing**, the remaining parts are now skipped without a message. Before, they stopped with the
  error in the report.
- **Seen nearby, not changed.** If one trial type has two different trigger codes in `events.tsv`, `anonymize_dataset`
  stops with a bare `AssertionError`. It does so for unsplit files too, with or without this patch.

## What this does not show

- One platform, one Python (3.13), one MNE-Python version (1.13.2). The example gallery was not run.
- No real recording over 2 GB was tried; the splits were made with a small split size.
- BIDS validator 3.1.1 gave only warnings on the output, the same four kinds as on the input. That was one file.
- Someone asked to work on this issue on 21 December 2026. Our record of 28 December names no pull request, but it
  comes from a page summary. Look again before sending.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nobody else has reviewed it, and nothing has been sent
to the project.

The project's `AGENTS.md` allows AI help with conditions that matter here:

- The person who submits must review and understand the change, and disclose the AI use in the pull request description.
- "Do not paste agent-written text into issues, PRs or, comments." **So this note must not be pasted there**; the
  description has to be in the submitter's own words.
- No AI co-author line in the commit.
- The title starts with `[MRG]`, and `doc/whats_new.rst` gets a line under "Bug fixes". That line is **not in the
  patch**: it needs the author's name. First-time contributors are also added to `doc/authors.rst`, `CITATION.cff` and
  the authors list at the top of that version.
- `ruff check` and `ruff format` report nothing. The full `pre-commit` run was not done.
