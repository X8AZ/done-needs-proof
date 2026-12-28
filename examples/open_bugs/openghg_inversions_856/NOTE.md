# openghg_inversions #856: registering the same coordinates twice fails when a value is missing

**Check it in two or three minutes** (needs `uv` and `git`; run it in this folder; installs the project at commit `58ba4d0bd10d`
and its dependencies, about 1 GB):

    uv run --no-project --python 3.12 \
      --with 'openghg_inversions @ git+https://github.com/openghg/openghg_inversions@58ba4d0bd10d35c6cf42cf10a5e2734f52488226' \
      --with numpy==2.2.6 --with pandas==2.3.3 --with xarray==2025.9.1 --with pymc==6.3.2 python check_patch.py

In a checkout with the project's environment, `python reproduce.py` alone does the same for the code as it is there.

| Second registration | Before | After |
|---|---|---|
| The issue's example: the same `[0.9, nan]` | **values differ** | accepted |
| The same `[0.9, 0.8]` (the issue's control) | accepted | accepted |
| The same date and `NaT`; the same name and `nan` | **values differ** | accepted |
| The same single `nan` shared by all states | **values must agree** | accepted |
| Two arrays with these coordinates in one model (`add_model_data`) | **values differ** | accepted |
| `nan` moved, a number changed, `nan` filled in or added | refused | refused |
| Another shape, another length | refused | refused |

**The project's own tests** (Linux, Python 3.12, your `uv.lock`): the default suite without `tests/typing`.

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 6005 | 0 | 14 |
| After | 6006 | 0 | 14 |

No test changed outcome. The one new pass is the new test, which fails without the fix. `python compare.py` recounts this
from the outcome of every test, in `outcomes.json`.

## Cause and fix

`_coords_equal` in `models/coords.py` compares values with `np.array_equal`, and there `nan` is never equal to itself.

The patch leaves out the places where both sides are missing and compares the rest as before: 6 lines added and 2
removed, plus one test and the release note that `AGENTS.md` asks for (`newsfragments/856.bugfix.md`).

The shorter `np.array_equal(..., equal_nan=True)` does not work: it raises an error on text, which this function then
reads as "different". With it, 22 of 57 tests in three coordinate test files fail.

`other_inputs.py` compares the old and new answer on 1,035 pairs of 45 kinds of values (numbers, text, dates, objects,
several shapes). Nothing that was equal stops being equal. 21 pairs become equal, all with missing values.
`review_inputs.py` holds 29 more registrations from a second AI agent: before the patch 15 give the wrong answer, with it none.

## For the maintainer to decide

- `openspec/specs/rhime-model-composition/spec.md` lists this bug as a "known implementation limitation" and says that
  accepting unchanged missing values is "not current supported behavior". With the patch that paragraph is out of date, and
  so is its copy in the open change `register-and-persist-prior-parameters`. The patch leaves both alone, because `AGENTS.md`
  asks for a developer's agreement before a specification is changed.
- Kinds of missing value are not told apart: `None` and `nan` in the same place now count as equal. So do two arrays with
  nothing but missing values, even if one holds numbers and the other dates. A complex number with `nan` in one part counts
  as missing, so a change in its other part is not seen.
- The same function also compares dimension coordinates given as plain arrays, so a repeated `nan` label there is now
  accepted too. As a pandas index it already was.

## What this does not show

- That anyone was hit by this in a real inversion. The issue says no such case is known, and we ran none.
- Python 3.13, the optional `jax` extra, the extra checks with the Numba linker, tests marked slow, and OpenGHG's
  development version were not run. The 14 skipped tests need real country files (8) or the `jax` extra (5), or do not
  apply (1).
- We worked from a machine-made summary of the issue page and its script, not the page itself.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. A second AI agent re-ran the checks, tried
to break the patch, and changed one line of it: the first version refused repeated structured arrays, which were accepted
before. No person has reviewed it yet, and nothing has been sent to the project.

The project says nothing about AI-written patches from outsiders that we could find; its `AGENTS.md` gives coding agents
rules, and we followed those on docstrings, tests and release notes. It asks for tox as the final check, which we did not
run. The issue's author is a maintainer and calls it low priority, so ask there before sending a pull request, and check
that nobody has fixed it since 28 December 2026.
