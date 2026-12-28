# pkynetics #123: Friedman gives nan or wild values on slightly noisy curves

> **REJECTED on review, 28 December 2026: do not send this.** The maintainer, who also filed the issue, opened his own
> fix the same day: [#127](https://github.com/PPeitsch/pkynetics/pull/127), "fix: take the Friedman reaction rate from a
> local fit". It is still open. It also fits a parabola around each conversion level, over a window the caller can set
> (`conversion_window`), and it warns with a `UserWarning`.
>
> The review stopped there. A second agent read this folder and the pull request page, but did not re-run the
> reproduction, the tests or any extra input. The results below are the first agent's only.

**Check it in two minutes** (needs `uv` and `git`):

    uv run --quiet --no-project --python 3.12 --with numpy==2.6.0 --with scipy==1.18.1 --with pandas==3.1.2 --with matplotlib==3.11.2 --with statsmodels==0.15.0 --with chardet==7.8.0 --with pooch==1.9.0 python check_patch.py

It runs the report's curves on `main` (`235eb2c1479c`), then with `patch.diff` applied. The true value is 150 kJ/mol; the
table has the mean and range over conversion 0.2 to 0.8:

| Curve | Before | After | KAS, for comparison |
|---|---|---|---|
| First order, clean | 150.0 [149.8 to 150.2] | the same | 149.7 [149.5 to 149.9] |
| First order, noise 0.002 | **nan** | 149.9 [146.7 to 151.9] | 149.6 [148.3 to 151.0] |
| Avrami n=2, clean | 150.0 [149.8 to 150.2] | the same | 149.7 [149.6 to 149.9] |
| Avrami n=2, noise 0.002 | **138.0 [-17.7 to 288.2]** | 150.0 [148.3 to 152.1] | 149.7 [148.7 to 150.4] |

**The project's whole test suite:** 424 passed before, 425 after, none failed or skipped. No test changed outcome; the
extra pass is the new test, which fails without the fix. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

The rate at each conversion level came from the two points next to it. With a point every 0.05 K, noise of 0.002 is
larger than the change between them. Rates of zero or below were dropped, and with fewer than three left the level
became nan without a message.

Now the rate comes from a quadratic fit over a window around the level. The window reaches 50 times the noise measured on
the curve, and at most 0.05 of conversion, on each side. Without noise it shrinks to the same two points as before. Levels
that are still nan are logged as a warning. This is 68 lines added and 7 removed, about half of them docstrings and
comments, plus a test, a changelog entry and a paragraph in `friedman.rst`.

A simpler window of fixed width was tried first. It fixed the report's curves but spoiled clean two-step curves: the worst
error between the steps went from about 0.2 to over 25 kJ/mol. That is why the width follows the noise.

## Where it is still weak

From `other_inputs.txt`, worst error over all 50 levels in kJ/mol:

| Curve | Before | After |
|---|---|---|
| One step, every 0.5 K, noise 0.005 (first order) | nan | 15.1 |
| One step, every 0.5 K, noise 0.01 (first order) | nan | 40.1 |
| Two steps with a plateau between, every 0.05 K, clean | 0.2 | 0.2 |
| The same, noise 0.002 | nan | 36.4 (median 1.1) |
| The same, every 0.5 K, noise 0.002 | nan | **138.7** (median 1.1) |

**Between two steps a noisy curve can still give a badly wrong number, and nothing warns about it.** Before, some levels
of those curves were nan.

## For the maintainer to decide

- **The project's validation loop has not been done.** `AGENTS.md` asks for real data, plots and the maintainer's review
  before a change to a numerical method. This has synthetic data only and no plots. `validation.yaml` still says
  `pending` for Friedman.
- **The two settings, 50 and 0.05.** `settings_sweep.txt` sweeps both. Results hardly change from 40 to 100 times the
  noise. A maximum of 0.06 or 0.07 does better at noise 0.005 and above; from 0.08 it fails on curves sampled every 2 K.
- **Smoothing first.** `friedman_method_example.py` tells users to smooth measured data before calling this. That advice
  is unchanged. Smoothing hides the noise from the estimate, so the window is then narrower.

## What this does not show

- On clean curves sampled every 4 K or more, the results moved by up to 1.5 kJ/mol, where the error was already 17 or
  more. That was a side check and is not in the scripts here.
- The noise was independent from point to point. Drift or correlated noise was not tried.
- Python 3.12 on Linux only. black, isort and the docs build pass. mypy could not run with the project's Python 3.10
  setting, because it stops in numpy 2.6's own stubs; set to 3.12 it gives the same 2 errors before and after, in other files.
- The issue was read only as a summary. It suggests a fix that was not seen, so this one may differ.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person has reviewed them, and nothing has been sent to
the project. The reporter is the maintainer and may fix this first: **check the issue again before sending.**

No rule about AI-written patches was found in `CONTRIBUTING.md`; the repository has an `AGENTS.md` for AI agents. A pull
request should be small, target the default branch, update the changelog and pass black, isort, mypy, pytest and the docs
build. `AGENTS.md` asks for a title like `fix: estimate the Friedman rate over a noise-dependent window`. The contributor
certifies the Developer's Certificate of Origin, which a person has to do, and puts a lightning emoji at the start of the
pull request to show that they have read the guidelines. The licence is MIT.
