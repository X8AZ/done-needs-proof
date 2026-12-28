# Lmo #406: `GMMResult.j_test` reports the wrong tail, and AIC picks the wrong model

**Check it in two minutes** (needs `uv` and `git`; pure Python, nothing is compiled):

    uv run --no-project --python 3.13 --with 'lmo @ git+https://github.com/jorenham/Lmo@e632879bcc4f9c1903029847341088e8bc12d91a' --with numpy==2.5.3 --with scipy==1.18.1 python check_patch.py

It fits 500 Weibull values with a normal and a Weibull model, as in the report. First on `master` (`e632879bcc4f`),
then on a copy with `patch.diff` applied:

| Model | J | `chi2.sf(J, 2)` | p-value before | p-value after | AICc before | AICc after |
|---|---|---|---|---|---|---|
| normal (wrong) | 56.6 | 0.000 | 1.000 | 0.000 | **4.0** | 60.6 |
| Weibull (right) | 5.6 | 0.061 | 0.939 | 0.061 | 6.2 | **11.7** |

Smaller AICc is better (bold), so before the patch the wrong model won.

**The project's own tests** (plain `pytest`, doctests included, with the versions in `uv.lock`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 348 | 0 | 0 |
| After | 349 | 0 | 0 |

No test changed outcome. The one extra pass is the new test, which fails without the fix. `python compare.py` recounts
this from the outcome of every test, in `outcomes.json`. No existing test covers `l_fit` or `GMMResult`, so this shows
that nothing else broke, not that the fix is right.

## Cause and fix

The report already names both the cause and this fix: `chdtr` gives the chance of a J at most as large as the one seen,
and the test needs `chdtrc`, the chance of one at least as large, as `lmo/diagnostic.py` already uses. What this adds is
a regression test and the checks here. It changes two lines in
`lmo/inference/_l_gmm.py` and adds one test in a new file, `tests/test_inference.py`. AIC and AICc use this p-value,
so they need no change of their own.

A check that does not rely on the formula: a 5% test should rarely reject a true model and nearly always reject a bad
one. In `calibration.py` (output in `calibration.txt`), the patched p-value rejected a true normal model in 11 of 400
fits and a wrong one in 20 of 20. The current p-value rejected the wrong one in 0 of 20.

A second check (`review_inputs.py`, output in `review_inputs.txt`) drew 20 samples from each of a normal, a Gumbel and a
logistic model and let AICc choose among the three: 56 of 60 right with the patch, 0 of 60 before.

## What to know before merging

- **AIC can now be infinite.** For a very bad fit the p-value underflows to 0. Example: 5000 exponential values fitted
  with a normal gave J = 2372, AIC `inf`, and numpy's "divide by zero encountered in log" warning. A model with a
  finite AIC still wins, but two such bad models tie. With `n_extra=2`, J = 1400 is still finite and 1500 is not. The
  patch leaves this alone.
- **Every stored p-value, AIC and AICc from `GMMResult` changes.** The old p-values are 1 minus the new ones.
- **A separate bug, not fixed here:** `l_fit` ignores `random_state=0`, because it uses
  `random_state or self.random_state`. The report's example uses 0, so its J values change a little on every run. The
  script and the test use 1.
- **Another one, not fixed here:** a parameter held fixed (such as `floc=0`) is still counted as fitted, so the J-test
  uses too few degrees of freedom. With `floc=0` the patched 5% test rejected a true normal model in 21 of 200 fits; with
  one more degree of freedom it was 8 of 200.

## What this does not show

- One Python version on one platform. The full suite was run only with the locked numpy 2.2.4 and scipy 1.15.2.
- `calibration.py` covers one true model, one sample size and `n_extra=2`. 11 of 400 is below the 20 expected. Three more
  true models in `review_inputs.py` gave 13, 8 and 8 of 200, with 10 expected.
- The patch is for `master`. It does not apply as it is to the released 0.14.2, which has the same line.
- The issue was read only through a page-reading model's summaries, not word for word.
- A second AI agent (same model) re-ran everything in a fresh clone and left the patch unchanged. No person has reviewed
  it. On 2026-12-28 the issue was open, with no comments and no pull request for it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

`docs/contributing.md` says nothing about AI-written patches. It welcomes any contribution, says tests run with
`uv run pytest`, and asks contributors not to bump the version. The project's CI also runs linters and a strict type
check: `ruff`, `codespell` and `basedpyright` report nothing on the files touched.
