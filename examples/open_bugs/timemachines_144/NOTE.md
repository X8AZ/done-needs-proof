# timemachines #144: `wald` skips every float32 or integer numpy value

**Check it** (needs `uv` and `git`; took about 50 s here on a busy machine):

    uv run --no-project --python 3.13 --with 'timemachines @ git+https://github.com/microprediction/timemachines@54e22a5cc1739f1ad3a7905139b5e43381fbe6e4' --with skaters==0.17.0 --with numpy==2.5.5 python check_patch.py

It runs `reproduce.py` with `main` (`54e22a5cc173`), then with a copy that has `patch.diff` applied.

| Stream | Before | After |
|---|---|---|
| The report: 8 ticks of `float32`, `int32` or `int64` | **8 of 8 skipped**, no p-value | 0 skipped, a p-value |
| 300 ticks of noise, then an outlier, as `float16`, `float32`, `longdouble`, `int16/32/64`, `uint8/64` | **301 of 301 skipped, no alarm** | 0 skipped, alarm at 1e-4, same p-values as Python floats |
| The same as `np.float64` | right | right |
| NaN, infinities, `None`, strings, lists, dates (14 inputs) | skipped | skipped |
| Python floats, with and without gaps; ints; jumps to 1e300 | right | p-values and forecasts exactly the same |

**The project's own tests** (the whole suite): 40 passed before, 41 after, none failed or skipped. The extra pass is the
new test, which fails without the fix. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

The check for missing values in `mahalanobis` asked for `isinstance(y, (int, float))`. `np.float64` is a `float`;
`np.float32` and numpy's integers are neither, so every tick counted as missing. Nothing is raised: `state["skipped"]`
is the only sign.

The patch asks `math.isfinite(y)` and treats a `TypeError` or `ValueError` as missing, which is the test `skaters` uses in
its own parade. It then converts `y` to a Python float, so nothing after it runs in 32 bits. It changes 11 lines in
`src/timemachines/heads/mahalanobis.py` (9 added, 2 removed) and adds one test. numpy is not a dependency, so the test
uses a small stand-in class and runs in the project's CI, which does not ask for numpy.

## For the maintainer to know

- Everything `math.isfinite` accepts now counts as an observation, so also 0-d arrays, `np.bool_`, `Decimal` and
  `Fraction`. `np.complex64` is accepted too: its imaginary part is dropped, with numpy's `ComplexWarning`.
- `np.float64` input is now converted as well, so forecasts and p-values can change in the last digits.
  In one separate run the p-values moved by at most 7e-14, relative. Python ints above 2**53 are rounded to a float.
- An int too large for a float (`10**400`) raises `OverflowError`, as before. A `Fraction` that large was skipped and now
  raises too.
- The JavaScript twin was not touched; its check is on JavaScript numbers.
- No changelog entry: the file has no section for unreleased changes.

## What this does not show

- The streams are made-up noise with `k=2` and the default engine. No real data was tried, nor torch or pandas values.
- One platform (Linux). The project's tests ran on Python 3.13 only; `check_patch.py` also gave the right result on Python
  3.10 with skaters 0.12.1 and numpy 1.26.4.
- The issue was read through a summary by a page-reading model, not word for word. It says the issue suggests a direction
  for the fix, but not which, so this patch may differ from it.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

No policy on AI-written contributions, and no contribution guide, was found in the repository. Its workflow runs the tests
on Python 3.10 to 3.13 for every pull request. The issue was opened by the maintainer, who may already plan a fix.
