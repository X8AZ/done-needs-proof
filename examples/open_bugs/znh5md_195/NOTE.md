# ZnH5MD #195: with `store="time"`, `step` and `time` miss the last batch

**Check it** (needs `uv`, `git` and github.com; takes seconds once the packages are downloaded):

    uv run --no-project --python 3.11 --with znh5md==0.4.8 --with ase==3.25.0 --with h5py==3.14.0 --with numpy==1.26.4 --with mdanalysis==2.9.0 python check_patch.py

It fetches `main` (`29117a587562`), runs the report's example, applies `patch.diff` and runs it again. (The installed
0.4.8 only supplies the package metadata that `import znh5md` asks for; the fetched copy is the one that runs.)

| Written with `store="time"` | Before: value / step / time | After |
|---|---|---|
| 3 batches of 10 frames (the report), all four groups | 30 / **20** / **20** | 30 / 30 / 30 |
| 5 frames appended one by one | 5 / **4** / **4** | 5 / 5 / 5 |
| the same 5 frames, read with MDAnalysis 2.9.0 | **4 frames**, no error | 5 frames |

So a reader that goes by `step` drops the last batch without saying so. ZnH5MD's own reader does not use `step` or `time`.

**The project's own tests** (`pytest`, all of `tests/`): 515 passed and 1 skipped before, 516 passed and 1 skipped after,
none failed. No test changed outcome; the extra one is the new test, which fails without the fix. `python compare.py`
recounts this from `outcomes.json`. The 40 tests marked `benchmark` are left out by the project's settings and were not run.

## Cause and fix

`extend_group` in `znh5md/interface/write.py` resized `step` and `time` to `ref_length`, the number of frames in the
file before the batch was added. The patch uses the length of `value` after the batch is written: 6 lines added, 4 removed,
plus one test (24 lines) in `tests/test_extend.py`. The report already names this cause and suggests this fix and such a
test; the patch was written without seeing that and came out the same.

## For the maintainer to know

- **A silent loss can become an error.** If a value (say `info["val"]`) is in the first batch but not in the last, ZnH5MD
  leaves that value short. MDAnalysis reads every observable at every frame, so on such a file (2 frames, then 3) it
  used to stop quietly after 2 frames and now raises `IndexError` at the third. The same error already came up without
  the patch once two batches in a row lacked the value. The next batch that has the value fills the gap.
- **Files already written** stay short until something is added. The next batch written with `store="time"` rewrites
  `step` and `time` in full, so it repairs every group it touches (tried).
- **Not fixed: a file started with `store="time"` and extended without it.** `"linear"` is the default, so reopening a
  file as `IO("file.h5")` and extending it still leaves `step` and `time` behind (2 frames, then 3: 5 / 2 / 2). The other
  way round, linear and then time, still stops with `TypeError: Only chunked datasets can be resized`. Whether to follow
  what is in the file or refuse is a design choice, so the patch leaves both alone.

## Other inputs tried

`check_patch.py --more` runs these before and after. Right after the patch: different numbers of atoms per batch, a value
that first appears in a later batch, a value missing from a middle or the last batch, text values,
`variable_shape=False`, and an open file handle. `store="linear"` is unchanged.

`check_patch.py --review` runs 13 more, chosen by a second agent. Right after the patch: energy, forces and velocities;
chunks with gzip; `include=["position"]`; a vector per frame; a whole-number timestep; 1 then 1000 frames; two particle
groups in turn; `file_factory`; empty batches; and the two missing-value cases above. Two behave as they did before:
`pbc_group=False` fails on the second batch (`ValueError`, name already exists), and a file whose own steps are
0, 10, 20 is renumbered 1, 2, 3, ... when a batch is added.

## What this does not show

- Small made-up files. One reader (MDAnalysis) was tried; others were not. It refuses files with velocities, before and
  after, because it does not know the unit `Angstrom/fs`.
- `step` is still 1, 2, 3, ... and `time` is still `step` x `timestep`, using the `timestep` of the last writer for the
  whole file. The patch does not change that.
- Tests ran on Python 3.11 with the versions in `uv.lock`, on Linux. The CI also uses 3.10, 3.12 and 3.13.
- The issue was read through a page-reading model, not word for word.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. A second agent of the same model re-ran everything in
a fresh clone, tried to break the patch and corrected this note. No person has reviewed it, and nothing has been sent to
the project. The report itself says that Claude wrote it and its author checked it.

The README says "Any contributions are welcome"; the repository has no contributing guide and no rule on AI-written
patches. Its pre-commit file asks for `ruff` and `codespell`: both report nothing on the two changed files.
