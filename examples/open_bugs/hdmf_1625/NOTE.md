# hdmf #1625: a negative index into a ragged column fails for the first row

**Check it in two minutes** (needs `uv` and `git`; downloads the hdmf 6.3.0 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with hdmf==6.3.0 python check_patch.py

It runs the report's lookups on 6.3.0 as released, then on a copy with `patch.diff` applied:

| Lookup | Before | After |
|---|---|---|
| `make_table(1)["x"][-1]` | IndexError | `[0]` |
| `make_table(2)["x"][-2]` | IndexError | `[0]` |
| `make_table(1)[-1]` | IndexError | the row, with `x` = `[0]` |
| `make_table(2)["x"][-1]` | `[0, 1]` | the same |
| `make_table(2)["x"][-3]`, no such row | IndexError | the same |

**The project's own tests** (whole `tests` folder, commit `e987dd84bcb9`, Python 3.13, Linux):

| | Passed | Failed | Skipped | Expected failure |
|---|---|---|---|---|
| Before | 1975 | 0 | 82 | 1 |
| After | 1976 | 0 | 82 | 1 |

No test changed outcome. The one extra pass is the new test, which fails without the fix. PyNWB 4.3.0's unit and
integration tests on unpatched and patched hdmf: 846 passed, 0 failed, 14 skipped both times. `python compare.py`
recounts both from `outcomes.json` and `pynwb_outcomes.json`.

## Cause and fix

As the report says, `VectorIndex.__get_slice` in `src/hdmf/common/table.py` reads the start of a row from
`self.data[arg - 1]` unless `arg == 0`. For the first row, counted from the end, that is one position before the
beginning of the list.

The patch (3 lines added, 1 removed) also starts at 0 when `arg` is minus the number of rows. The only lookup that
changes is that one, which always raised before.

The report suggests adding `len(self)` to a negative index instead. Done without a range check, that would turn index
-3 on two rows into -1, and return the last row where an error is due.

## What else was tried

`other_inputs.txt` holds 22 kinds of lookup on tables of four rows: lists of rows, numpy integers, whole rows, doubly
ragged columns, an empty first row, ragged references to another table, `AlignedDynamicTable`, and an index held in a
list, a numpy array, a zarr array or an HDF5 file. Before, the first row fails in 21 of them; after, all are right.
`check_patch.py other_inputs.py` re-runs this (its first lines give the command).

## What to know before merging

- **PyNWB 4.3.0 already works around this** in `Units.get_unit_spike_times`, the call the report mentions, so that call
  works with or without the patch. PyNWB 4.2.0 does not: there `get_unit_spike_times(-2)` on two units raises before
  the patch and works after.
- **Speed.** Reading the length of an HDF5 dataset is slow, so the patch does it only for negative indices. A first
  version did it always, and made reading 20,000 rows from HDF5 about 1.5 times slower; the final one showed no
  difference.

## What this does not show

- One Python version, one numpy version, one platform. The report was made on Windows with Python 3.12.
- Skipped tests are not passes: 66 of the 82 need LinkML, which was not installed. The example gallery runs without
  errors before and after.
- Of Zarr, only an in-memory array as index was tried, not a file. hdmf-zarr's own tests were not run.
- The report names the faulty line, so the cause was not found independently. It was read through a page-reading model.
- We did not check whether someone has already opened a pull request. **The reporter offered to send one**, so ask in
  the issue first.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person has reviewed it, and nothing has been sent
to the project.

A search of the contributing guide and the pull request templates found nothing about AI-written patches. The project
asks for a pull request to `dev` that uses its template and "Fix #1625", describes the problem and the solution, and is
clean under `ruff`. `ruff check src tests` reports nothing, nor does `codespell` on the two changed files. It also asks
for a `CHANGELOG.md` line, which is **not in the patch** because entries carry a pull request number.
