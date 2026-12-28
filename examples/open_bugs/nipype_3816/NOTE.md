# nipype #3816: `safe_encode` on lists of NumPy values

**Check it in two minutes** (needs `uv` and `git`; downloads the nipype 1.12.0 wheel, compiles nothing):

    uv run --no-project --python 3.13 --with nipype==1.12.0 python check_patch.py

It runs `reproduce.py` on 1.12.0 as released, then on a copy with `patch.diff` applied:

| Value | Before | After |
|---|---|---|
| list of float64 | `[1.5]` | `[1.5]` |
| tuple of float32 (the report) | `TypeError` | `[1.5, 2.0]` |
| list of int64 | `TypeError` | `[1, 2]` |
| list of arrays | `TypeError` | `[[0, 1], [0, 1]]` |
| `ProvStore.add_results`, interface returning a float32 tuple | `TypeError` | recorded as `[1.5, 2.0]` |

**The project's own tests** (the whole package with docstring examples, commit `d58efc612122`, Python 3.13, Linux):

| | Passed | Failed | Skipped | Expected failures |
|---|---|---|---|---|
| Before | 2823 | 0 | 272 | 5 |
| After | 2824 | 0 | 272 | 5 |

No test changed outcome. The one extra pass is the new regression test, which fails without the fix.
`python compare.py` recounts this from the outcome of every test, in `outcomes.json`.

## Cause and fix

`safe_encode` passes the list to `simplejson`, which cannot write NumPy numbers or arrays. (float64 worked because it
is a subclass of Python's `float`.) The patch gives `json.dumps` a small `default` function that converts them. That
function runs only on values `simplejson` cannot write itself, so lists that worked before are recorded the same way.
It adds 10 lines of code, removes 1, and adds one test.

## What to know before merging

These cases are related and the patch leaves them alone:

- `[np.float32(1), None]`, arrays of unequal length in one list, and a dict holding a bare NumPy value do not raise.
  They are recorded as "Could not encode ..." with a warning, so the value is lost.
- A NumPy value on its own is recorded as a pickle.
- NaN in a list raises `ValueError` with simplejson 4.3.0, even for plain Python floats. A float32 list with a NaN
  used to stop with `TypeError` and now stops with that `ValueError`.
- Complex and datetime64 values in a list still raise `TypeError`.

float32 0.1 is written as 0.10000000149011612, the Python float with the same value.

## What this does not show

- Skipped tests are not passes. Most need tools we did not have; 170 need FSL.
- One Python version on one platform. fMRIPrep, where the bug was found, was not run.
- We worked from a summary of the issue, not the issue page. Read the page before sending anything.
- Nobody but the author has reviewed the patch.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

`CONTRIBUTING.md` and the pull request template say nothing about AI-written patches. They ask for a comment on the
issue first, a title starting with `FIX`, a test that exposes the bug, `make check-before-commit` before submitting,
and acceptance of the Apache 2 licence. The patch includes the test, and `black` at the project's pinned version
reports nothing on the two files. `make check-before-commit` was not run.
