# randomcov #31: Matern `kernel_corr` returns NaN for tiny positive length scales

**Check it** (needs `uv` and `git`; took about 12 s here):

    uv run --quiet --no-project --python 3.11 --with 'randomcov @ git+https://github.com/microprediction/randomcov@e6dafcbf3f9d208d8af5afa6befe8dceddaa9447' --with numpy==2.4.6 --with scipy==1.17.1 --with scikit-learn==1.9.1 --with statsmodels==0.15.0 python check_patch.py

It runs `reproduce.py` with `main` (`e6dafcbf3f9d`), then with a copy that has `patch.diff` applied.

| Input | Before | After |
|---|---|---|
| The report: `n=5`, `length_scale=1e-309`, Matern | **20 NaN** | identity |
| The same with `nu="rbf"` (the report's control) | identity | identity |
| Matern at 1e-310, at 5e-324 (the smallest positive float), and at 1e-309 with `n=200, d=3` | **NaN** | identity |
| Matern at 1e-100, 1e-307, 1e-308 | identity | identity |
| Matern with drawn length scales, and with two sets of 41 scales between 1e-4 and 1e300 (5 seeds each, `n=60`); one rbf matrix | finite | the same, bit for bit |

**The project's own tests** (the whole suite): 121 passed before, 123 after, none failed or skipped. The two extra passes
are the two cases of the new test. Its Matern case fails without the fix; its rbf case is a control and passes either way.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

Below about 1e-308, `distance / length_scale` overflows to `inf`, and the Matern line then computes
`(1 + inf) * exp(-inf)`, which is `inf * 0`, NaN. The patch caps the scaled distance at 1000 before that line. `exp(-1000)` is
already exactly 0.0 in double precision, so the cap cannot change a result that was finite. It changes 4 lines in
`randomcov/corrgens/kernelcorr.py` (3 added, 1 removed) and adds one test to `tests/test_generators.py`.

## For the maintainer to know

- numpy's overflow warning from the division is still given, as it is for rbf. The invalid-value warning is gone.
- `length_scale=0` also gave NaN with Matern and now gives the identity, as rbf already did. It is still not rejected.
- Negative length scales are still accepted, and with Matern still give impossible values, as before.
- The issue contains a suggested fix. It was not read, so this patch may differ from it.

## What this does not show

- The report's downstream errors (`race_probabilities`, `min_variance_weights`) were not reproduced: those functions are not
  in this repository.
- One platform (Linux) and Python 3.11, the version the project's CI uses.
- The issue was read through a summary by a page-reading model, not word for word.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

No policy on AI-written contributions, and no contribution guide, was found in the repository. Its workflow runs flake8 and
the tests on Python 3.11 for every pull request; the flake8 check that can fail it gives 0 errors on the two changed files. The issue was opened by the maintainer, who may
already plan a fix.
