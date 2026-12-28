# pynwb #2220: the documented order of 3-D `waveforms` in `Units.add_unit` is wrong

**Check it in two minutes** (needs `uv` and `git`; downloads the pynwb 4.3.0 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with pynwb==4.3.0 python check_patch.py

It builds one unit (2 spikes, 4 electrodes, 7 samples) in the order the documentation gives, and looks at what pynwb
stored. First on 4.3.0 as released, then on a copy with `patch.diff` applied:

| | Documented order | Stored |
|---|---|---|
| Before | (spikes, samples, electrodes) | 14 waveforms of 4 samples, each mixing all 4 electrodes. No error. |
| After | (spikes, electrodes, samples) | 8 waveforms of 7 samples, one electrode each |

**The project's own tests** (unit, integration, back_compat and validation folders, commit `ad05f8c5342f`,
Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 882 | 0 | 22 |
| After | 883 | 0 | 22 |

No test changed outcome. The one extra pass is the new test. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

The text said the third dimension is electrodes. `add_unit` stores one index level per spike and one per electrode, so
the second dimension is electrodes and the third is samples, as the NWB schema describes. **No behaviour changes:**

- `src/pynwb/misc.py`: one description now gives the shape `(num_spikes, num_electrodes, num_samples)`.
- `TestUnitsIO`: "elec" and "spike" labels swapped to match, and the first unit now has 3 spikes of waveforms for its
  3 spike times (it had 2).
- One new test checks the two indexes, the stored shape and the description after a write and read. Without the fix
  only its last line, on the description, fails. The layout was already right and is now pinned.

## What to know before merging

- **Written files change slightly.** This text is also stored as the `waveforms` column's description, so new files
  carry the new wording. Files already written keep the old, wrong one.
- **Data written by following the old text stays swapped.** Nothing here finds or repairs it.
- **The same swapped labels remain in three other fixtures**, left alone to keep the patch small: `test_add_waveforms`
  in `tests/unit/test_misc.py`, and the custom-unit and time-before-peak fixtures in
  `tests/integration/hdf5/test_misc.py`.
- **2-D input looks like a separate problem.** `add_unit` accepts it, but a (5, 7) array is stored as 35 single numbers
  in one dimension, while the schema asks for (waveforms, samples). The patch does not touch this.
- The report also suggests, as optional, a warning when the electrode count does not match the waveforms. Not done.

## What this does not show

- Skipped tests are not passes. The optional zarr, termset and streaming packages were not installed, the example
  gallery was not run, and `tests/read_dandi` needs the network.
- One Python version on one platform.
- The fix was written from two machine summaries of the issue, not the reporter's own words.
- We did not look for an existing pull request. **Check that before sending.**

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person or second agent has reviewed it, and nothing
has been sent to the project.

A search of the README, `docs/CONTRIBUTING.rst`, `docs/source/` and `.github/` found nothing about AI-written patches.
The project asks for a pull request to `dev` with "Fix #2220", a clear description, no other open pull request for the
same change, and clean `ruff check .` and `codespell` runs. `ruff` reports nothing on `src` and `tests`, nor `codespell` on
the two changed files. It also asks for a `CHANGELOG.md` line, which is **not in the patch** because entries carry a
pull request number and an author.
