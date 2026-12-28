> **REJECTED on review, 2026-12-28. Do not send.** Someone has already sent a fix: pull request
> https://github.com/Caltech-geoquake/PySeismoSoil/pull/175 is open, says "Fixes #102", and handles NumPy booleans and caps
> at or below the surface Vs. It also makes a numeric cap work for `z1` of 2.5 m or less, which this patch does not.
> The review stopped there: it did not re-run the reproduction or the tests, or try extra inputs.

# PySeismoSoil #102: `SVM()` reads `Vs_cap=np.True_` as 1 m/s and accepts a cap below the surface Vs

**Check it** (needs `uv` and `git`; took about 80 s here, most of it the first download):

    uv run --quiet --no-project --python 3.11 --with 'PySeismoSoil @ git+https://github.com/Caltech-geoquake/PySeismoSoil@c8e4f84a8b89a8a99d8dd0d311241efebc02f852' --with numpy==2.4.6 --with scipy==1.17.1 --with numba==0.68.1 --with matplotlib==3.11.2 --with PyWavelets==1.9.0 python check_patch.py

It runs `reproduce.py` with `main` (`c8e4f84a8b89`), then with a copy that has `patch.diff` applied. All cases use Vs30 = 256 m/s,
where the surface Vs is 187.9 m/s.

| Input | Before | After |
|---|---|---|
| The report: `Vs_cap=np.True_`, `z1=100` | **bedrock 1 m/s**, Vs falls with depth | bedrock 1000 m/s, same as `True` |
| The report: `Vs_cap=150.0` | **accepted**, 187.9 -> 135 -> 150 | `ValueError` naming `Vs_cap` and the surface Vs |
| The report: `Vs_cap=0` and `-500` | `ValueError` that does not mention `Vs_cap` | the same new `ValueError` |
| Not in the report: plain `Vs_cap=True` (the default), `z1=2` | `bedrock_Vs` is `True`; **`get_discretized_profile()` ends at 1 m/s** | 1000 m/s |
| Not in the report: `Vs_cap=np.False_` | `ValueError` | no cap, same as `False` |
| 3960 profiles with `True`, `False` or a cap from 400 to 2000 m/s | right | the same, bit for bit |

**The project's own tests** (all of `tests/`): 709 passed before, 716 after, none failed or skipped. The seven extra passes are
the cases of the two new tests; six of them fail without the fix, and the seventh (`True`, `z1=100`) was never broken.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

The code asks `Vs_cap is True`, which is false for a NumPy boolean, so `np.True_` went on as the number 1. That check also sat
only in the branch for `z1` above 2.5 m, which is why the default failed for shallower profiles. The patch turns any boolean
into 1000.0 or `False` once, at the top, and raises a `ValueError` if the cap is below the surface Vs. It changes
`PySeismoSoil/class_svm.py` (12 lines added, 5 removed) and adds 16 lines to `tests/test_class_svm.py`.

## For the maintainer to know

- **A smaller drop remains.** A cap just above the surface Vs still gives a profile that falls, because the ramp starts at
  `eta * Vs_cap`: `Vs_cap=200` goes 187.9 -> 180 -> 200. The report does not mention it, and whether to raise an error or to
  start the ramp at the surface Vs is your choice, so the patch leaves it.
- The report allowed either an error or a profile that stays under the cap. The patch raises the error, so code that passes
  such a cap today will stop.
- For `z1` of 2.5 m or less, the profile always ends at 1000 m/s whatever number the cap is. That is also unchanged.
- The patch has no `CHANGELOG.md` entry: entries carry a pull request number, and there is none.
- The issue contains a suggested fix. It was not read, so this one may differ.

## What this does not show

- One platform (Linux) and Python 3.11; the project also tests 3.12 and 3.13.
- The example notebooks were not run.
- The issue was read through a summary by a page-reading model, not word for word.
- A second agent checked only for an existing fix, and found one (see the top). Nobody has reviewed the patch by running it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the tests and this note. Nothing has been sent to the project.

`CONTRIBUTING.md` says nothing about AI-written contributions. It asks **every pull request to re-run all the example notebooks
and commit them** (`tox -e run-notebooks`), and a check fails otherwise. That has not been done and must be before this is sent.
It also asks for the pre-commit hooks: the linter, formatter and docstring hooks and `pydoclint` find nothing to change in the
changed files; the other hooks were not run. The report's author is a maintainer and may already plan a fix.
