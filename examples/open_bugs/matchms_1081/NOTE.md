# matchms #1081: retention times in minutes are read as if they were seconds

> **REJECTED on review, 28 December 2026: do not send `patch.diff`.** It fixes the value in memory but not in files.
> Load an mzML file in minutes, run `add_retention_time` on the `Spectrum`, save as MGF, MSP, JSON or mzML with default
> options and load it again: `retention_time` is 5.9905 again, not 359.43. The saved file even holds both numbers
> (`RETENTION_TIME=359.43` and `SCAN_START_TIME=5.9905`), and the loader takes the second. Before the patch the value was
> wrong but the same everywhere; now it changes by a factor of 60 when a file is saved and loaded.
>
> The cause is the place. The unit is lost wherever the value leaves pyteomics' number type, so it has to be converted
> where the file is read. `first_version.diff` does that, and it is the first of the two fixes the reporter proposes. It
> gives the right value for every input tried here except hours. On the whole suite it fails one test,
> `test_load_from_mzml_2`, which expects 5.9905; the reporter says so in the issue too. That value would have to change
> with it, and that is for the maintainers to decide.
>
> **Ask before sending any fix.** The reporter offered to write it, nobody has answered, and in
> [#725](https://github.com/matchms/matchms/issues/725) a commenter doubted that matchms should handle units at all.
> The open pull request [#1063](https://github.com/matchms/matchms/pull/1063) changes the same function as `patch.diff`.
>
> A second agent re-ran everything below from a fresh clone and got the same outcomes, then tried 13 other inputs
> (`review_inputs.py`; `python review_proof.py`, in the same `uv run`,
> shows them for both patches). Details are in `result.json` under `review`.

**Check it in two minutes** (needs `uv` and `git`; about 1 GB of wheels the first time, nothing is compiled):

    uv run --no-project --python 3.13 --with 'matchms @ git+https://github.com/matchms/matchms@025630587d917434cd641d1fd2cebf4adb36e368' --with numpy==2.4.6 python check_patch.py

It runs `reproduce.py` on `master` (`025630587d91`), then on a copy with `patch.diff` applied. The script writes one scan
to three files that all say the same time (5.9905 min, the value in the report, is 359.43 s) and reads them back.

| `retention_time` after `add_retention_time` | Before | After |
|---|---|---|
| mzML, stored in minutes (the report) | **5.9905** | 359.43 |
| mzML, stored in seconds | 359.43 | 359.43 |
| mzXML | **5.9905** | 359.43 |
| `matchms filter run`, file in minutes | **5.9905** | 359.43 |

The first three rows are the same for a `Spectrum` and for a `SpectraCollection`. Before, `require_retention_time` with
`minimum_rt=300` threw this scan away; now it keeps it.

**The project's own tests** (`tests/` and `integration-tests/`; Python 3.13, versions from `uv.lock`, Linux, no network):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 4069 | 5 | 2 |
| After | 4081 | 5 | 2 |

No test changed outcome. The twelve extra passes are the new test, on three files already in `tests/testdata`. Without
the fix, eight of the twelve fail; the other four are the file in seconds. `python compare.py` recounts the table from
`outcomes.json`.

- The five failures, the same before and after, need the network: four look up PubChem, one calls the USI service.
- The PubChem lookup waits between its retries, so both runs used a small plugin that skips the waiting.
- The two skipped files need `chemap`, an optional package that was not installed.

## Cause and fix

Pyteomics returns the time as a number that carries its unit. matchms dropped the unit in two places: where
`add_retention.py` turns the value into a plain float, and where a `SpectraCollection` puts it in a table column.

The patch converts minutes to seconds in those two places: 16 lines added and 1 removed in two source files, plus one
test and one changelog line.

## What to know before merging

- **mzXML changes too, and the report does not mention it.** Pyteomics gives every mzXML time in minutes, so
  `retention_time` from mzXML files is now 60 times larger. Anyone who worked around this, with limits in minutes in
  `require_retention_time` or with `save_as_mzml(..., retention_time_unit="minute")`, must remove the workaround.
- **`scan_start_time` differs between the two containers.** On a `Spectrum` it stays as stored (5.9905). In a
  `SpectraCollection` it is now in seconds, because the column cannot say which unit it has.
- **Saved files are not fixed** (see the top for files saved *after* the filter). If `Spectrum` objects from an mzML file
  in minutes are saved as JSON, MGF or MSP *before* `add_retention_time` runs, the file holds `scan_start_time` 5.9905 without a unit, and the filter still gives 5.9905
  after reloading. `matchms spectra convert` is not affected: it uses a collection, and now writes 359.43.
- **There is a simpler fix, and it is your choice.** `first_version.diff` converts in the loader. It closes that path as
  well, but it changes `scan_start_time` itself, and your `test_load_from_mzml_2` expects 5.9905 for a file in minutes.
  We did not change your test, so we did not use it. On the whole suite the reviewer got 4068
  passed, 6 failed, 2 skipped: the five network failures and that test.

## What this does not show

- **The final patch was not written blind.** The first version was written with the tests hidden. It failed the test
  above, and the final version was written after reading that test and its neighbours.
- One platform and one Python version. The effect on the speed of building a large collection was not measured.
- We read the issue through a page-reading model's summary, not word for word. The two fixes the
  reporter proposes: convert in the loader, or keep the number and log a warning.
- No person has reviewed this. A second AI agent did, and rejected it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule on AI-written patches in `CONTRIBUTING.md` or `AGENTS.md`; the second holds instructions for coding
agents. They ask for:

- an issue first, and "some kind of consensus" on it before work starts. **Not done:** #1081 is the issue, and it has no
  comments (28 December). **The reporter offered to send a fix**, so ask there first;
- a small change with a test and a line in `CHANGELOG.md`. Done;
- tests and linter passing. `ruff` reports nothing on the three changed Python files, at the locked version and at the
  `pre-commit` version. `pre-commit` itself was not run, and the tests have the five network failures above.
