# apollon #31: `bandpass_filter` filters along the wrong axis and blows up at low cut-offs

**Check it** (needs `uv`, `git` and github.com; under a minute, nothing is compiled):

    uv run --no-project --python 3.13 --with numpy==2.6.0 --with scipy==1.18.1 --with matplotlib==3.11.2 python check_patch.py

It fetches `master` (`759fa5c0c932`), runs the report's example, applies `patch.diff` and runs it again.

| 44.1 kHz | Before | After |
|---|---|---|
| (n, 1) noise, 100-1000 Hz | **only multiplied by `b[0]`** | same as the 1-D result |
| 1-D noise, 20-60 Hz, largest output in 1 s | **3.5e+186** | 0.14 |
| 40 Hz tone, 20-60 Hz, gain | **not a number** | 1 |

**More settings** (the same command with `--more`): 90 combinations of sample rate, band and order, each compared with the
textbook Butterworth formula, computed without scipy's filter functions. Before, 51 are within 0.001 of it. After, all 90
are, with a largest error of 1e-10.

**The project's own tests** (all of `tests/`, before and after, no test changed outcome):

| | Before | After |
|---|---|---|
| Python 3.11, numpy 1.23.5 | 82 passed, 9 failed, 1 error | 84 passed, 9 failed, 1 error |
| Python 3.12, numpy 2.6.0 | 65 passed, 8 failed, 3 errors | 67 passed, 8 failed, 3 errors |

The two extra are the new tests; both fail without the fix. The failures and errors are the same tests before and after,
and they are not passes. `python compare.py` recounts this from `outcomes.json`.

**These runs have the time limit of `hypothesis` switched off**, on both sides. In the first run, with it on,
`TestSamplePca::test_x` passed before and failed after on Python 3.11, because it took 371 ms and the limit is 200 ms. It
does not use the filter, and it also hit the limit on the unpatched code when repeated. That first run is in
`outcomes.json` too.

## Cause and fix

- `lfilter` works along the last axis, but `AudioFile.read` returns `(n_frames, n_channels)`. The filter now runs along
  the first axis.
- The `(b, a)` coefficients of a narrow, low band are too sensitive to rounding. For 20-60 Hz a pole ends up outside the
  unit circle. The filter now uses second-order sections (`sosfilt`), which do not have this problem.

The patch adds 6 lines and removes 5 in `filter.py`, including one `freqz` call whose result was never used, and adds a
test file of 32 lines.

## For the maintainer to know

- **An array of shape `(n_channels, n_frames)` worked before and will now be filtered across channels.** The docstring
  only promised 1-D input; it now states the shape.
- `coef_bw_bandpass` is unchanged, so its `(b, a)` are still unstable for low bands. `bandpass_filter` no longer uses it.
- An empty array now raises a `ValueError` from scipy. Before, it came back empty.

## What this does not show

- Nothing was run on a real recording, only on noise, tones and impulses.
- One platform (Linux), and not the project's Python 3.9 and 3.10. `mypy` was not run.
- The issue was read through a page-reading model, not word for word. It proposes a fix that was not passed on, so this
  patch may differ from it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person has reviewed it, and nothing has been sent to
the project.

`CONTRIBUTING.md` has no rule on AI-written patches. It asks for docstrings on every function and in every module, and for
type annotations. The changed function keeps both. The new test file has a short module docstring but, like the project's
other tests, no docstrings on its functions.
