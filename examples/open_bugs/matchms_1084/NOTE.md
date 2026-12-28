# matchms #1084: `reduce_to_number_of_peaks(n_max=0)` empties every spectrum in a `SpectraCollection`

**Check it in two minutes** (needs `uv` and `git`; about 1 GB of wheels the first time, nothing is compiled):

    uv run --no-project --python 3.13 --with 'matchms @ git+https://github.com/matchms/matchms@025630587d917434cd641d1fd2cebf4adb36e368' --with numpy==2.4.6 python check_patch.py

It runs `reproduce.py` on `master` (`025630587d91`), then on a copy with `patch.diff` applied. The data is the report's:
a collection of two spectra with three peaks each.

| Call on the collection | A single spectrum | Before | After |
|---|---|---|---|
| `n_max=0` (the report) | `ValueError` | **peak counts `[0, 0]`** | the same `ValueError` |
| `n_max=0` in `SpectraProcessor.process_collection` | `ValueError` | **`[0, 0]`** | the same `ValueError` |
| `matchms filter run` with `n_max=0` | - | **exit 0, writes a file without peaks** | exit 1, no file |
| `n_max=-1` | `ValueError: n_max must be ...` | another `ValueError`, about `k_per_row` | the same `ValueError` |
| `n_required=-1` | `ValueError` | accepted, `[3, 3]` | the same `ValueError` |
| `n_max=1`, `n_max=2`, defaults | 1, 2, 3 peaks | the same | the same |

With `clone=False`, `n_max=0` also emptied the caller's own collection. Now that collection is left as it was.

**The project's own tests** (`tests/` and `integration-tests/`; Python 3.13, versions from `uv.lock`, Linux, no network):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 4069 | 5 | 2 |
| After | 4073 | 5 | 2 |

No test changed outcome. The four extra passes are the new test: two bad values, each on a spectrum and on a collection.
Without the fix, the two collection cases fail. `python compare.py` recounts this from `outcomes.json`.

- The five failures, the same before and after, need the network: four look up PubChem, one calls the USI service.
- The lookup waits up to an hour between its retries, so both runs used a small plugin that skips the waiting.
- The two skipped files need `chemap`, an optional package that was not installed.

## Cause and fix

The filter has one function for a spectrum and one for a collection. Only the first checked `n_max` and `n_required`.

The patch moves those two checks, unchanged, into `_validate_number_of_peaks_parameters` and calls it from both
functions. `select_by_mz`, `select_by_relative_intensity` and `require_minimum_number_of_high_peaks` are already built
this way. It changes one source file, and adds one parametrized test and one changelog line.

## What to know before merging

- **Calls that used to work on a collection and now raise:** `n_max` below 1, `n_required` below 0, and two kinds of value
  that were accepted by accident and that a single spectrum refuses with the same error:
  - text, such as `n_max="2"`: `TypeError`. A workflow file with `n_max: 1e3` is a case, because PyYAML reads `1e3` as text;
  - an array with one `n_max` or `n_required` per spectrum: `ValueError` about the truth value of an array. This worked
    on a collection, but is not documented and has no test. If you want to keep it, the check needs `np.any(...)`.
- On the command line, `matchms filter run` reports "An unexpected internal error occurred" and does not name `n_max`. It
  does that for every filter that refuses a value (`select_by_mz` with `mz_from` above `mz_to`, for example).
- `n_max=0` together with an `n_required` that no spectrum meets returned `None`; it now raises.
- **A similar difference remains.** `ratio_desired=0` empties a collection but leaves a single spectrum unchanged. The
  report does not mention it and the documentation does not say which is right, so the patch leaves it alone.

## What this does not show

- Before this patch no test passed a bad `n_max` or `n_required`, so the unchanged results show that nothing else broke,
  not that the fix is right. The table above and the new test show that.
- One platform and one Python version.
- We read the issue through a page-reading model, not word for word. The patch was written from a summary that did not
  record a suggested fix. The reviewer's reading has one: the same two checks for collections, and a test of a bad value for
  both. The patch does that.
- No person has reviewed this. A second AI agent re-ran everything in a fresh clone, tried 25 more inputs
  (`python check_patch.py review_inputs.py` in the environment above, output in `review_inputs.txt`), left the patch as
  it was and corrected this note.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule on AI-written patches in `CONTRIBUTING.md` or `AGENTS.md`; the second holds instructions for coding
agents. They ask for:

- an issue first, and "some kind of consensus" on it before work starts. **Not done:** #1084 is the issue, but we saw
  no reply from a maintainer on 28 December 2026. **The reporter offered to send a fix**, so ask there first;
- a small change with a test and a line in `CHANGELOG.md`. Done;
- tests and linter passing. `ruff` reports nothing on the two changed Python files, at the locked version and at the
  `pre-commit` version. `pre-commit` itself was not run, and the tests have the five network failures above.
