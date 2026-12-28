# hdmf #1646: a list column with mixed types is silently cast to the type of its first element

**Check it in two minutes** (needs `uv` and `git`; downloads the hdmf 6.3.0 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with hdmf==6.3.0 python check_patch.py

It adds the report's values to a `DynamicTable` with `add_row`, writes an HDF5 file and reads it back. First on 6.3.0
as released, then on a copy with `patch.diff` applied:

| List | Stored before | Stored after |
|---|---|---|
| `[1, 2.7]` | `[1, 2]`, int64 | `[1.0, 2.7]`, float64 |
| `[True, 1.5]` | `[True, True]`, bool | `[1.0, 1.5]`, float64 |
| `[True, "yes", False, "no"]` | `[True, True, False, True]`, bool | nothing: an error says the list contains both numbers and strings |
| `[2.7, 1]` and `[1, 2]` | correct | unchanged |

**The project's own tests** (whole `tests` folder, commit `e987dd84bcb9`, Python 3.13, Linux):

| | Passed | Failed | Skipped | Expected failure |
|---|---|---|---|---|
| Before | 1975 | 0 | 82 | 1 |
| After | 1976 | 0 | 82 | 1 |

No test changed outcome. The one extra pass is the new test, which fails without the fix. `python compare.py` recounts
this from `outcomes.json`.

## Cause and fix

When a spec gives no dtype, or `numeric`, `ObjectMapper.__check_edgecases` took the dtype of a list from its first
element, and the backend cast the rest to it. The fix is in `src/hdmf/build/objectmapper.py` (35 lines added, 1
removed). If the first element is a number, it now looks at the types of all elements, nested lists included:

- numbers of different types: the common type numpy gives them;
- numbers and strings: `ValueError`;
- numbers all of one type, or a list that starts with something else: as before.

## What to know before merging

`other_inputs.txt` shows each of these before and after, on HDF5 and on Zarr.

- **Some code that ran will now raise.** `[1, "2"]` was stored as `[1, 2]`. The report asks for the values kept *or* an
  error. We chose an error for strings; a warning first would be gentler, and that is your call.
- **Some columns get a wider type although no value was lost.** `[np.float32(1.5), 2]` was float32 and is now float64,
  as in `np.array`.
- **Whole numbers above 2^53 mixed with decimals are rounded.** `[2**53 + 1, 2.5]` used to lose the `.5`; now the first
  number is off by one. No float64 or int64 column holds both. `np.array` does the same, also without a warning.
- **int64 mixed with uint64 is left as it was**, because numpy's common type for them is float64, which can round.
- **`None` is not handled.** `[True, None]` is still stored as `[True, False]`, and `[1, None]` still raises.
- **Strings before numbers are not handled.** `["a", 1]` still raises on HDF5 and is still stored as `["a", "1"]` on Zarr.
- **It takes longer.** Inferring the type of 1,000,000 floats went from 0.15 s to 0.34 s (one run each, busy machine).

## What this does not show

- Files already written stay wrong. Nothing here finds or repairs them.
- Only the mapper is fixed. A `DatasetBuilder` made by hand without a dtype still uses the first element
  (`HDF5IO.get_type`). Lists for specs that do name a dtype were not looked at.
- Skipped tests are not passes: 66 of the 82 need LinkML, which was not installed. The example gallery was not run.
- One Python version, one numpy version, one platform.
- PyNWB's unit and integration tests also ran on the patched hdmf: 846 passed, 0 failed, 14 skipped. The run without
  the patch that we compare with came from another environment, without hdmf-zarr; seven Zarr tests differ for that
  reason (`result.json`, `downstream`).
- The fix was written from a page-reading model's account of the report, not the reporter's own words. The report
  names the faulty line, so the cause was not found independently.
- We did not check whether someone else has already opened a pull request for this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person has reviewed it, and nothing has been sent to
the project.

A search of the README, `docs/CONTRIBUTING.rst`, `docs/source/` and `.github/` found nothing about AI-written patches.
The project asks for a pull request to `dev` that uses its template and "Fix #1646", describes the problem and the
solution, and is clean under `ruff`. `ruff check src tests` reports nothing, nor does `codespell` on the two changed
files. It also asks for a `CHANGELOG.md` line, which is **not in the patch** because entries carry a pull request number.
