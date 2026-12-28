# lifelines #1766: `AalenAdditiveFitter.predict_median` is wrong when a curve goes back up

**Check it in two minutes** (needs `uv` and git; downloads lifelines 0.30.3):

    uv run --isolated --no-project --python 3.13 --with lifelines==0.30.3 --with numpy==2.5.5 python check_patch.py

It runs `reproduce.py` on 0.30.3 as released, then on a copy with `patch.diff` applied. The data is the report's: the
Rossi recidivism set that ships with lifelines, 432 people.

| Person | Before | After | First week their curve is at or under 0.5 |
|---|---|---|---|
| 42 | **43** | 40 | 40 |
| 188 | **inf** | 50 | 50 |
| 241 | **37** | 34 | 34 |
| the other 429 | right | right | |

With `numpy==2.3.2` two more are wrong before the patch (persons 140 and 175: 50 instead of 48), none after.

**The project's own tests** (all of `lifelines/tests`; commit `7a8fc34a013e`, Python 3.13, Linux):

| | Passed | Failed | Skipped | Expected failures | Unexpected passes |
|---|---|---|---|---|---|
| Before | 537 | 0 | 76 | 11 | 1 |
| After | 538 | 0 | 76 | 11 | 1 |

The one extra pass is the new test, which fails without the fix. No other test changed outcome. 75 of the skipped tests
need a display, so their two files were run again with one set: 73 passed and 4 failed, the same 4 with the same
messages before and after. `python compare.py` recounts all this from `outcomes.json`.

## Cause and fix

`qth_survival_time` finds the time with `searchsorted`, a binary search that needs a curve that never rises. It also
answers `inf` whenever the last value is above `q`, even if the curve was under `q` earlier. Curves from Aalen's additive
model can rise, because its hazard can be negative: on this data all 432 do somewhere.

The patch takes the first time the curve is at or under `q`, which is what the docstring of `qth_survival_times`
promises ("the first times the value was crossed"). It adds 4 lines to `lifelines/utils/__init__.py`, removes 2, and
adds one test.

## What to know before merging

- Curves that never rise give the same answer as before: no difference on 20000 random ones, nor on Kaplan-Meier, Cox and
  Weibull AFT curves (`other_inputs.py`).
- For the additive model, percentiles other than the median were wrong too: 206 of 8208 (2.5%) at the report's setting.
  On four other data sets that ship with lifelines, 0.3% to 11% were wrong before and none after: lung 95 of 835,
  larynx 18 of 450, gbsg2 241 of 3430, kidney transplant 15 of 4315 (`review_inputs.py`).
- Curves with NaN can change. A NaN is no longer counted as reached: `[1, 0.9, nan]` gave the time of the NaN and now
  gives `inf`. An empty curve gave an `IndexError` and now gives `inf`.
  A curve of pandas' `Float64` type with a missing value now gives a `TypeError`; before, it gave an error or `inf`,
  depending on where the gap was. No curve that lifelines made in `review_inputs.py` had a NaN.
- Holding the curve level where it rises (a running minimum) gives the same answers: 0 of 8208 differ.
- A short curve takes about 26 microseconds instead of 11.
- Open pull request #1715 is listed as changing the same lines for another reason. We did not open it, so we cannot say
  whether the two fit together.

## What this does not show

- That a rising curve is a good estimate. The patch gives the right answer for the curve lifelines predicts; it does not
  change the curve.
- Anything on other platforms and Python versions.
- That the docstring examples still pass. They were not run; the project's CI does not run them either.
- We worked from a summary of the issue page, not its own text. Person 241 is not in that summary.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. A second AI agent tried to break the
patch and left it unchanged. No person has reviewed it. Nothing has been sent to the project.

- **The reporter offered to send a fix themselves, so they come first.**
- `.github/CONTRIBUTING.md` and `docs/Contributing.rst` say nothing about AI-written patches. The sender should still
  say that this is one.
- The guide asks for an issue before the change (#1766 is that issue) and for formatting with `black`. A current `black`
  finds nothing new in the changed file; the project's pinned version, 22.8.0, was not run.
- `CHANGELOG.md` has no section for the next release, so the patch adds no entry.
