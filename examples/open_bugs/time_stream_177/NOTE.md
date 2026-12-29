# time-stream #177: a rolling sum over a dry day is -4.4e-16 instead of 0

> **REJECTED on review, 29 December 2026: do not send this.** Someone has already sent a fix:
> [#181](https://github.com/NERC-CEH/time-stream/pull/181), "Clip rolling sums so a window of zeros sums to exactly zero
> (fixes #177)", opened on 18 October 2026. The maintainer who filed the issue closed it on 14 December without merging
> it, and the page shows no reason. It was also written with Claude Code, and it offered to cover the rolling mean too.
> The issue is still open and does not link to it. The review stopped there: it did not re-run the reproduction or the
> tests, or try extra inputs. The pull request was read through a page-reading model; its code was not read or run.

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with polars==2.2.0 --with numpy --with scipy --with isoperiod python check_patch.py

It fetches `develop` at `f745d4bf54f5` (4.2.0), runs the report's example, applies `patch.diff` and runs it again:

| The report's year of rainfall, 24-hour window | Before | After |
|---|---|---|
| `sum`: negative results | 196 | 0 |
| `sum`: maximum over the last dry day | -4.440892098500626e-16 | 0.0 |
| `mean`: maximum over the last dry day | -4.6e-18 | 0.0 |
| `mean_sum`: maximum over the last dry day | -4.4e-16 | 0.0 |

The report is about `sum`. `mean` and `mean_sum` have the same fault, so the patch covers all three.
Seven values are enough to see it: a 3-hour sum of `[1.3, 2.1, 0.6, 0, 0, 0, 0]` ends in -4.4e-16.

**The project's own tests**, the whole suite including the docstring examples:

| | Before | After |
|---|---|---|
| Python 3.13, polars 2.2.0 (your `uv.lock`) | 1598 passed, 0 failed, 0 skipped | 1601 passed, 0 failed, 0 skipped |
| Python 3.12, polars 1.43.2 (your oldest supported) | 1598 passed, 0 failed, 0 skipped | 1601 passed, 0 failed, 0 skipped |

No test changed outcome. The three extra passes are the new test, once per function; all three fail without the fix.
`python compare.py` recounts this from the outcome of every test.

## Cause and fix

The reporter's explanation fits: Polars carries a running total from one window to the next, and a rounding error stays in
it after the rain has left the window. Polars does the same without time-stream.

The patch adds a small helper in `aggregation.py`: where every value in the window is zero, the result is the window's
minimum, which is 0. Otherwise it is Polars' result, as before. 34 lines added, 3 removed, 11 of them the test.

## What to know before merging

- **Only windows of zeros are corrected.** Other windows keep Polars' rounding error, at most 8.9e-16 on the 64-bit
  rainfall data tried. The report also expects that non-negative values never give a negative sum. That held for values
  from 1e-6 to 1e6, but not for 1e-20 to 1e20 in one series: 12 windows there are negative before and after
  (add `--more` to the command above).
- Summing each window afresh would avoid the carried-over error. The one way tried copies every window, which for long
  windows on long series would need many gigabytes (30 days over ten years of 15-minute data: about 8 GB, by arithmetic).
- It costs some time. On 700,000 rows a 24-hour rolling sum went from 0.11 s to 0.19 s, and a 365-day one from 0.07 s
  to 0.34 s (measured once, on a busy machine).
- Nulls and NaN are handled as before, and eight column types give the same output before and after (`other_types.py`).

## What this does not show

- Anything on Windows or macOS. The documentation was not built. `ruff` and `pyright` at your locked versions report
  nothing on the changed files; `make qa` as a whole was not run.
- The reporter's version, 3.0.0, was not run. We worked from a summary of the issue, not the page itself.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. No person has reviewed it, and nothing
has been sent to the project.

`CONTRIBUTING.md` says nothing about AI-written code. It asks for a branch off `develop`, tests, `make qa` and a pull
request to `develop` with one approving review. The pull request template asks for the issue number, an overview and
the main changes. Release notes are written at release time, so the patch does not touch `CHANGELOG/`.
