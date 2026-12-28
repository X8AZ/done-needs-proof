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

**Projects that build on hdmf**, same environment before and after: PyNWB's unit and integration tests, 846 passed, 0
failed, 14 skipped both times; hdmf-zarr 0.14.1's tests, 623 passed, 0 failed, 12 skipped both times. No test changed
outcome (`python compare.py` recounts this too, from `downstream_outcomes.json`).

## Cause and fix

When a spec gives no dtype, or `numeric`, `ObjectMapper.__check_edgecases` took the dtype of a list from its first
element, and the backend cast the rest to it. The fix is in `src/hdmf/build/objectmapper.py` (38 lines added, 1
removed). If the first element is a number, it now looks at the types of all elements, nested lists included:

- numbers of different types: the common type numpy gives them;
- numbers and strings: `ValueError`;
- numbers all of one type, or a list that starts with something else, such as `np.timedelta64`: as before.

## What to know before merging

`other_inputs.txt` and `review_inputs.txt` show each of these before and after, on HDF5 and on Zarr.

- **Some code that ran will now raise.** `[1, "2"]` was stored as `[1, 2]`. The report asks for the values kept *or* an
  error. We chose an error for strings; a warning first would be gentler, and that is your call. The error also hits
  lists that were stored as meant: `[1.5, "nan"]` used to become `[1.5, nan]`.
- **Attributes are affected too.** For an attribute whose spec says `numeric`, `[1, "a"]` was kept as it is in a Zarr
  file and now raises. HDF5 already refused it. `[1, 2.7]` was and is stored correctly on both.
- **Some columns get a wider type although no value was lost.** `[np.float32(1.5), 2]` was float32 and is now float64,
  as in `np.array`. On Zarr, `[1.5, np.longdouble(2.5)]` was stored as float64 and now raises, because Zarr has no such
  type.
- **Whole numbers above 2^53 mixed with decimals are rounded.** `[2**53 + 1, 2.5]` used to lose the `.5`; now the first
  number is off by one. No float64 or int64 column holds both. `np.array` does the same, also without a warning.
- **int64 mixed with uint64 is left as it was**, because numpy's common type for them is float64, which can round.
- **`None` is not handled.** `[True, None]` is still stored as `[True, False]`, and `[1, None]` still raises.
- **Strings before numbers are not handled.** `["a", 1]` still raises on HDF5 and is still stored as `["a", "1"]` on Zarr.
- **Other number types are not handled.** `[1, Decimal("2.7")]` and `[1, Fraction(5, 2)]` are still stored as `[1, 2]`,
  without a warning.
- **It takes longer.** Inferring the type of 1,000,000 floats went from about 0.13 s to 0.40 s (three runs each, busy
  machine).

## What this does not show

- Files already written stay wrong. Nothing here finds or repairs them.
- Only the mapper is fixed. A `DatasetBuilder` made by hand without a dtype still uses the first element
  (`HDF5IO.get_type`), and `DataChunkIterator(iter([1, 2.7]), buffer_size=1)` is still stored as `[1, 2]`. Lists for
  specs that do name a dtype were not looked at.
- Skipped tests are not passes: 66 of the 82 need LinkML, which was not installed. The example gallery
  runs without errors before and after, except the term set example, which also needs LinkML.
- One Python version, one numpy version, one platform.
- The fix was written from a page-reading model's account of the report, not the reporter's own words. The report
  names the faulty line, so the cause was not found independently.
- We did not check whether someone else has already opened a pull request for this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. A second AI agent that did not write it re-ran
everything and tried 29 more inputs. It found that the first version of the patch treated `np.timedelta64` as a number,
which turned `[1.5, np.timedelta64(5, "s")]` into an error, and corrected that. No person has reviewed it, and nothing
has been sent to the project.

A search of the README, `docs/CONTRIBUTING.rst`, `docs/source/` and `.github/` found nothing about AI-written patches.
The project asks for a pull request to `dev` that uses its template and "Fix #1646", describes the problem and the
solution, and is clean under `ruff`. `ruff check src tests` reports nothing, nor does `codespell` on the two changed
files. It also asks for a `CHANGELOG.md` line, which is **not in the patch** because entries carry a pull request number.
