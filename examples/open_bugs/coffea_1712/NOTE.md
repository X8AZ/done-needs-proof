# coffea #1712: preprocessing writes steps that start after the last entry

An AI (Claude) wrote this patch, its test and this note. A second AI agent re-ran these checks in a fresh clone and tried 15
more cases (`review_inputs.py`: 11 wrong before the patch, none after). No person has reviewed it yet, and nothing has
been sent.

## Check it in two minutes

At commit `e9946b81`, with coffea installed in editable mode with its `dask` and `dask-awkward` extras:

```
python reproduce.py                             # exit 1, six WRONG lines; the first ends its steps with [15, 13]
git apply patch.diff
python reproduce.py                             # exit 0, no WRONG lines
python -m pytest tests/test_dataset_tools_parquet.py -k stop_at_num    # 2 passed; without the fix, both fail
```

| Tests, same machine and environment | Before | After |
|---|---|---|
| `tests/test_dataset_tools*.py`, no dask client | 231 passed | 233 passed |
| The preprocessing tests that need a dask client | 43 passed | 43 passed |
| Five other test files near this code | 27 passed | 27 passed |

Nothing failed or was skipped in either run. Compared by test id, no outcome changed; the 2 extra passes are the new
test. `result.json` has the exact commands.

## What was wrong

For 13 entries at step size 2, the code aims for 6 steps, then rounds the step size up to 3. Five steps of 3 already
cover the file, but the loop still made six, and the sixth was `[15, 13]`. `preprocess` then fails with a
`ValidationError`.

The patch changes one line in each of `get_steps` and `get_parquet_form_uuid_steps`: the number of steps is now worked
out from the rounded step size. The steps that remain are the same as before.

`reproduce.py` also tries every step size from 1 to one more than the number of entries, for files of 1 to 40 entries.
Before the patch, 23 of those 860 pairs gave a bad list of steps; after it, none did, for ROOT and for parquet.

## Worth knowing

- **It now matches the processor.** `FileMeta.chunks` in `processor/executor.py` rounds the same way but stops at the last
  entry. The two gave the same steps for all 405 size pairs compared; before the patch, 53 differed.
- **Empty steps go too.** For 9 entries at step size 2 the old code ended with `[9, 9]`, which passes validation and gives
  an empty chunk. Of the 23 bad lists above, 4 were like this and 19 were rejected. Files like those 4 will now have one
  step fewer.
- **It needs many small steps.** By the arithmetic, it can only happen when a file has more steps than each step has
  entries. Large step sizes will rarely meet it.
- **Saved filesets are not repaired.** Steps already stored in a file stay as they are until they are recalculated.

## What this does not show

- The whole test suite was not run: it had reached 8% after 9 minutes on this busy machine. `test_local_executors.py`
  was also too slow to compare, and `test_nanoevents.py` was not run.
- Only Python 3.12 on Linux was used.
- The issue was read as a summary, not in the reporter's own words. That summary says the reporter may send a fix
  too, so check the issue before sending this one.

## What the project asks of a patch

`CONTRIBUTING.md` asks for a pull request that describes the problem and names the issue, with `pre-commit run
--all-files` and `pytest` run first. Of the pre-commit hooks only ruff was run, at the project's pinned version
(0.17.6); it passes on both changed files. No policy on AI-written patches was found in the repository.

`claims.json` holds four claims for this project's `done_check.py`. To run them, copy it and `reproduce.py` into the
root of the patched checkout and commit there; all four passed that way. Do not add `--committed`: that grades a copy, while
the editable install still loads the original folder, so all four then fail.
