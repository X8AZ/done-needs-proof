# PyFENG #237: `BsmDisp.theta` has the wrong sign and size

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with 'pyfeng @ git+https://github.com/quants-net/PyFENG@c3e2e21fdcb0a54e2f82186524a98321f1802b5c' --with numpy==2.3.5 --with scipy==1.16.3 --with mathpf==0.7.9 --with statsmodels==0.15.0 python check_patch.py

It runs the report's two cases on `main` (`c3e2e21fdcb0`), then on a copy with `patch.diff` applied. The expected value
is minus the slope in time of a price formula written without PyFENG:

| Case | Expected theta | `theta` before | `theta` after |
|---|---|---|---|
| Call, K=100, beta 0.5, r 0.05, q 0.10 | -1.202253 | **+1.262386** | -1.202253 |
| Put, K=90, beta 0.25, r 0.05, q 0.01 | -2.166017 | **+4.082243** | -2.166017 |

**The project's own tests** (all of `tests/`, Python 3.13, numpy 2.5.5, scipy 1.18.1, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 135 | 6 | 0 |
| After | 136 | 6 | 0 |

No test changed outcome: the same six fail before and after, with the same messages, and none of them uses `BsmDisp`.
The extra pass is the new test, which fails without the fix. `python compare.py` recounts this from `outcomes.json`.
No existing test calls `BsmDisp.theta`, so this shows that nothing else broke, not that the fix is right.

## Cause and fix

`BsmDisp.theta` displaced the spot and strike and then called `Bsm.theta`. That goes wrong in two ways:

1. `Bsm.theta` calls `self.price`, `self.delta` and `self.vega`. On a `BsmDisp` object those displace the inputs a
   second time.
2. `Bsm.theta` holds the strike fixed, but the displaced strike contains the forward of the pivot, which moves with time
   to expiry.

Both must be mended. For the call and the put above, mending only the first gives +0.52 and +0.85. Mending only the
second, by adding the moving-strike term to the old result, gives -0.46 and +1.07. The report proposes that term, or a
theta worked out directly from the displaced price; this patch does the latter.

The patch replaces the body of `BsmDisp.theta` with a closed formula built from the class's own `price`, `cdf` and
`vega`: four lines of code and a docstring in `pyfeng/bsm.py`. It adds one test to `tests/test_bsm_norm.py`. `Bsm.theta`
is unchanged.

A wider check: `other_inputs.py` compares `theta` with a finite difference of `price` over 17,280 combinations of beta,
pivot, rates, strike, expiry, volatility, call/put and `is_fwd` (output in `other_inputs.txt`). After the patch all agree
to 1e-6. Before it, 12,129 did not. The bug also affects `is_fwd=True`, which the summary of the report does not
mention.

A second agent tried 19 more inputs against a price formula in 40-digit arithmetic: one hour to 30 years to expiry,
volatility 1% to 150%, beta 0.01 to 2.5, a negative pivot, a negative strike, arrays. 18 were wrong before the patch and
none after. To repeat it, add `--with mpmath==1.4.1` to the command above and `review_inputs.py` at its end.

Nothing else in the package calls `BsmDisp.theta`: `american.py` uses `theta`, but only on a plain `Bsm`.

## Seen on the way, not fixed here

- `Bsm.impvol` raises `TypeError` for plain scalar inputs. This is why `test_bsm_iv_greeks` fails, and it stops that
  test before it reaches its check of `Bsm.theta`.
- `pyfeng/util.py` imports `statsmodels`, which is missing from the dependencies in `pyproject.toml`. A clean install
  cannot import `pyfeng`, so the command above adds it.

## What this does not show

- One Python version on one platform. The full suite was not run with the report's numpy 2.3.5 and scipy 1.16.3; the
  command above and `tests/test_bsm_norm.py` were.
- `beta` of zero or below is not a usable model here: zero divides by zero in `price` too, and -0.5 gives a negative
  call price. An expiry of zero still raises `ZeroDivisionError`, as `Bsm.theta` does.
- The issue was read only through a page-reading model's summaries, so its suggested fix is described from one of them.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. A second agent (same model) that did not write them
repeated every check in a fresh clone, with the same outcome for every test. It changed one docstring line in the patch
(`self.vega` was missing) and no code. Nothing has been sent to the project.

On 28 December 2026 the issue was open with no comments and no linked pull request. The one open pull request, #235,
changes `asian.py` only. **Check again before sending.**

The project has no contributing guide and says nothing about AI-written patches. The licence is GPL-3.0. The only
workflow in the repository publishes releases, so no tests would run on a pull request: a maintainer has to run them.
