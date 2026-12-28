# harpy #302: `bin_counts` fails on labels with at most 255 instances

**Check it** (needs `uv` and `git`; took 3 min 15 s here on a busy machine, installing included):

    uv run --no-project --python 3.12 --with 'harpy-analysis @ git+https://github.com/saeyslab/harpy@5759046d8edecf1813c06a9512380940ca1f8e02' --with numpy==2.5.5 --with anndata==0.13.5 --with spatialdata==0.9.1 python check_patch.py

It runs 13 cases on `main` (`5759046d8ede`), then on a copy with `patch.diff` applied. The first is the issue's example.

| Labels | Before | After |
|---|---|---|
| The issue's example: 6 grid squares, `uint8` | `TypeError` | ids 1, 2 as `uint16` |
| `int8` | `TypeError` | ids 1, 2 as `int16` |
| 16-, 32- and 64-bit, signed or not | works | same ids, same type |
| `uint8`, then `uint64` appended to the table | `TypeError` | `uint64` |
| `uint8` appended to a `uint64` or `int64` table | works | same ids, same type |

**The project's own tests** (nine files, listed in `result.json`; not the whole suite):

| | Passed | Failed | Errors |
|---|---|---|---|
| Before | 229 | 0 | 31 |
| After | 231 | 0 | 31 |

No test changed outcome. The two extra passes are the new test, which fails without the fix. The 31 errors are tests that
download example data, which this machine blocks. One of them is `test_bin_counts`, the test on real Visium HD data, so
please run that one. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`bin_counts` stored the ids in the type of the labels, and SpatialData accepts no 8-bit ids. The patch widens 8-bit ids
to 16 bits before the table is made: four lines in `src/harpy/table/_allocation.py`, two of them comment, plus one test.

Why not `uint64`, as `aggregate_points` uses, or `int64`? Appending would break. pandas turns a mix of `uint64` and
`int64` ids into floats, which SpatialData also rejects. Today `uint8` labels can be appended to either kind of table,
and with 16 bits they still can.

## For the maintainers to decide

- **One id type for all tables?** Appending `int64` labels to a `uint64` table, or the reverse, fails before and after
  this patch, for the reason above. A single type everywhere would solve both problems, but it changes existing tables.
- **A comment that is now out of date.** `test_bin_counts_assigns_points_to_the_pixel_that_contains_them` uses 400
  squares "so that the labels are not uint8, which bin_counts rejects". It still passes and was left alone.
- **One type changes.** `uint8` labels appended to an `int16` table now give `int32` ids instead of `int16`.

## What this does not show

- One Python version on one platform (3.12, Linux). Most of the suite was not run, including `test_table/test_io`.
- The cases use two spots and tables in memory. The issue's example was also run once on a store on disk, with the
  patch, and read back correctly; that run left no file.
- Only `bin_counts` was checked. The issue says `aggregate_points` and `aggregate_image` accept the same labels; other
  functions that make tables were not tried with 8-bit labels.
- The issue was read only as a page-reading model's summary. It says the report suggests a fix, but not which, so this
  patch may differ from it.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

No policy on AI-written contributions was found in the repository. It does carry instructions for coding agents
(`agents.md`), which ask for focused tests only and for `pre-commit` on the changed files. `ruff`, at the project's
pinned version, reports nothing on the two files; the other hooks were not run. `docs/contributing.md` asks for the hooks
to be installed and says continuous integration runs the tests on every pull request.
