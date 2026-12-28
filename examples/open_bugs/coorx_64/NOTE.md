# coorx #64: `CompositeTransform.dims` reports its endpoints in the wrong order

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.12 --with 'coorx @ git+https://github.com/campagnola/coorx@0e219f364e632fb7951cca213530cffd4d798986' --with numpy==2.5.5 --with scipy==1.18.1 python check_patch.py

It runs these cases at commit `0e219f364e63`, then on a copy with `patch.diff` applied:

| | Expected | Before | After |
|---|---|---|---|
| The report's chain, 2D to 3D to 4D: `chain.dims` | (2, 4) | **(3, 3)** | (2, 4) |
| `chain.inverse.dims` | (4, 2) | **(3, 3)** | (4, 2) |
| `imap` on a chain with a user's own 2D to 3D step | [[1, 2]] | **AssertionError** | [[1, 2]] |
| `map` on a 3D to 4D to 3D chain inside `HomogeneousEmbeddedTransform` | [[1, 2]] | **TypeError** | [[1, 2]] |

So the wrong value is more than a wrong label: mapping checks points against `dims`, and valid calls raise.

**The project's own tests** (the whole suite, run twice; Python 3.12, Linux):

| | Passed | Failed | Skipped | Expected failures |
|---|---|---|---|---|
| Round 1, before | 567 | 1 | 1 | 1 |
| Round 1, after | 567 | 2 | 1 | 1 |
| Round 2, before | 566 | 2 | 1 | 1 |
| Round 2, after | 568 | 1 | 1 | 1 |

`python compare.py` recounts this from `outcomes.json`. The patch adds one test, `test_dims`, which fails without the fix.

- **One existing test changed outcome:** `test_registration_scales_linearly` in `test_callbacks.py`. It passed before and
  failed after in round 1, and did the opposite in round 2. It compares two wall-clock times, and our machine was
  overloaded. Run alone, 20 times each, it failed 6 times without the patch and 5 times with it. It never calls `dims`.
- **Failed in all four runs:** the notebook `test_image.ipynb`. Its figures came out twice the recorded size here.
- **Skipped:** `test_itk_compat`, because we did not install `itk` (1.4 GB). It tests `TTransform` only.

## Cause and fix

`dims` returned the input of the last transform and the output of the first. It now returns the input of the first and the
output of the last, as `systems` in the same class already does. One line changes in `coorx/composite.py`.

The two orders agree when every step keeps the same number of dimensions, so no existing test noticed.

A wider check: add `other_inputs.py` to the end of the command above. It builds 400 random chains and compares `dims` with
the size of the points they take and return. Where the number of dimensions changes along the chain, 235 of 286 were
wrong before and none after. The other 114 were right both times.

## What this does not show

- `imap` on the report's own chain still fails, now with `LinAlgError`: `AffineTransform` cannot invert a matrix that is
  not square. That is a separate limit.
- Code outside the project that worked around the old value, for example by swapping it, will now get the wrong answer.
- One platform and one Python version.
- We read the issue as a page-reading model's summary, not word for word. It says the issue already refers to a fix; we
  did not see that part. Our list of bugs also notes that the reporter writes most of the recent pull requests and may
  fix this at any time, so check the issue first.
- No second agent and no person has reviewed this yet.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The project has no rule on AI-written patches that we found; it keeps instructions for Claude Code in `CLAUDE.md`.
`CONTRIBUTING.md` welcomes pull requests but promises no reply time. It also carries the Allen Institute's contribution
agreement: whoever sends the patch certifies that they have the right to submit it, under the 2-Clause BSD licence. The
person sending an AI-written patch has to decide whether they can say that.

The patch has no changelog entry: version 3.0.0 is already released and `CHANGELOG.md` has no section for the next one.
