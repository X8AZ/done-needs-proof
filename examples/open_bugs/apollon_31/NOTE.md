# apollon #31: `bandpass_filter` filters along the wrong axis and blows up at low cut-offs

**`patch.diff` is for `0.2.0-dev`** (`62fbe6ba938f`, 22 September 2026), the branch the issue's own commit link is on.
`patch_master.diff` is the same fix for the release branch `master` (`759fa5c0c932`, 2024). Each applies only to its own
branch.

**Check it** (needs `uv`, `git` and github.com; under a minute, nothing is compiled):

    uv run --no-project --python 3.13 --with numpy==2.6.0 --with scipy==1.18.1 python check_patch.py

It fetches `0.2.0-dev`, runs the report's example, applies `patch.diff` and runs it again. For `master`, add
`--with matplotlib==3.11.2` before `python` and `--master` at the end. Both branches give these figures:

| 44.1 kHz | Before | After |
|---|---|---|
| (n, 1) noise, 100-1000 Hz | **only multiplied by `b[0]`** | same as the 1-D result |
| 1-D noise, 20-60 Hz, largest output in 1 s | **3.5e+186** | 0.14 |
| 40 Hz tone, 20-60 Hz, gain | **not a number** | 1 |

**More settings** (`--more`): 90 combinations of sample rate, band and order, each compared with the textbook Butterworth
formula, computed without scipy's filter functions. Before, 51 are within 0.001 of it. After, all 90 are, with a largest
error of 1e-10. **The reviewer's 12 other checks** (`--review`): 3 right before, 12 after.

**The project's own tests** (all of `tests/`, before and after, no existing test changed outcome):

| | Before | After |
|---|---|---|
| `0.2.0-dev`, Python 3.12, numpy 2.6.0 | 308 passed, 1 failed | 311 passed, 1 failed |
| `master`, Python 3.11, numpy 1.23.5 | 82 passed, 9 failed, 1 error | 84 passed, 9 failed, 1 error |
| `master`, Python 3.12, numpy 2.6.0 | 65 passed, 8 failed, 3 errors | 67 passed, 8 failed, 3 errors |

The extra tests are the new ones; all fail without the fix. The failures and errors are the same tests before and after,
and they are not passes. `python compare.py` recounts this from `outcomes.json`.

These runs have the time limit of `hypothesis` switched off, on both sides. With it on, `0.2.0-dev` gives the same counts.
On `master` with Python 3.11, `TestSamplePca::test_x` passed before and failed after, because it took 371 ms and the limit
is 200 ms. It does not use the filter, and it also hit the limit on the unpatched code when repeated.

On `0.2.0-dev`, `mypy --strict src/apollon` reports the same 3 errors before and after, none in `filter.py`, and `pylint`
gives `filter.py` 10/10 both times (Python 3.12; mypy 2.5.0 and pylint 3.3.9, not the versions in `poetry.lock`).

## Cause and fix

- `lfilter` works along the last axis, but `AudioFile.read` returns `(n_frames, n_channels)`. The filter now runs along
  the first axis.
- The `(b, a)` coefficients of a narrow, low band are too sensitive to rounding. For 20-60 Hz a pole ends up outside the
  unit circle. The filter now uses second-order sections (`sosfilt`), which do not have this problem.

`patch.diff` adds 15 lines and removes 14 in `filter.py`, and adds 3 tests to `tests/signal/test_filter.py`.

## For the maintainer to know

- **On `0.2.0-dev`, `coef_bw_bandpass` now returns second-order sections, not `(b, a)`**, as the issue proposes. Code outside
  the project that unpacks two values will break; nothing else in the project calls it.
- On `master` it still returns `(b, a)`, still unstable for low bands, and nothing in the project calls it any more.
- **An array of shape `(n_channels, n_frames)` worked before and will now be filtered across channels.** The docstring
  only promised 1-D input; it now says which axis is filtered.
- An empty array now raises a `ValueError` from scipy, with a message about reshaping. Before, it came back empty.

## What this does not show

- Nothing was run on a real recording, only on noise, tones, impulses and constants.
- One platform (Linux). `0.2.0-dev` was tested on Python 3.12 only, `master` not on 3.9 and 3.10. `mypy` was not run on
  `master`.
- The issue was read through a page-reading model, not word for word.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the `master` patch without being told what the issue proposes. A second agent, also Claude
Opus 5.6, reviewed it, found that it does not apply to `0.2.0-dev`, and wrote `patch.diff` after reading a summary of the
proposal. No other agent has reviewed `patch.diff`. No person has reviewed either patch, and nothing has been sent to the
project.

`CONTRIBUTING.md` has no rule on AI-written patches. `0.2.0-dev` has a `CLAUDE.md`, a guide for AI agents, which says that
backward compatibility is not a goal at version 0.2, asks for docstrings and strict types, and asks that a commit message
state any break in the API. The two bold points above are such breaks.
