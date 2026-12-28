# SimPEG #1872: unit vectors given to `Simulation3DIntegral.M` lose the field strength

**Check it in two minutes** (needs `uv` and `git`; downloads simpeg 0.26.0, compiles nothing):

    uv run --no-project --python 3.13 --with simpeg==0.26.0 python check_patch.py

It runs `reproduce.py`, based on the report's script, on 0.26.0 as released, then on a copy with `patch.diff` applied.
One 10 m cube seen from 100 m away, `bx` and `bz` in nT:

| | Before | After | Point dipole |
|---|---|---|---|
| `M` not set | -0.286, -0.183 | -0.286, -0.183 | -0.286, -0.183 |
| `M` = unit vector down | -5.73e-06, -3.66e-06 | -0.286, -0.183 | -0.286, -0.183 |
| `M` = unit vector east | 3.18e-07, 5.73e-06 | 0.0159, 0.286 | 0.0159, 0.286 |

**The project's own tests** (13 test files, commit `82c5ff829f83`, Python 3.13, Linux):

| | Passed | Failed | Skipped | Expected failures |
|---|---|---|---|---|
| Before | 620 | 0 | 4 | 104 |
| After | 623 | 0 | 4 | 104 |

No test changed outcome. The three extra passes are the new regression test, which fails without the fix.
`python compare.py` recounts this from `outcomes.json`. **This is not the full suite**: see below.

## Cause and fix

The setter stores the unit vectors as given, but the simulation uses `M` as the inducing field in nT. The patch
multiplies by the field strength in the setter. It changes one line and adds one test.

Three things in the project say unit vectors are what the setter should take:

- Its docstring: "Create magnetization matrix from unit vector orientation".
- The gallery example `plot_inv_mag_nonLinear_Amplitude.py`, which sets unit vectors and says that the "inducing field
  strength will be applied" by the simulation.
- Release 0.17.0, whose setter multiplied by the field strength. 0.18.0 stopped doing so.

As a second check, random unit vectors on 27 cells now give the same data as the equivalent `model_type="vector"`
simulation, which the patch does not touch (`other_inputs.py`).

## What to decide before merging

- **Is this the fix you want?** The other way is to document `M` as a field in nT. According to our summary of the
  issue, the reporter is waiting for that choice and offered a pull request. The report also says that issue #1804, on a
  separate magnetization simulation, may bear on it; we did not read #1804.
- **Workarounds will break.** Since 0.18.0, code that passes `M` in nT got the right answer. With the patch its result
  is too large by the field strength.
- **`M` reads back in nT.** Setting `M` to a value read from `M` multiplies it by the field strength.
- **`M` must be set after the survey.** Setting it on a simulation that has no survey yet now raises `AttributeError`;
  before, it was accepted. The `model_type="vector"` branch of the setter already raises there. If the survey is replaced
  after setting `M`, the old field strength is kept, as already happens when `M` is left at its default and has been used.
- **The gallery example changes, for the better.** Its synthetic data peak at 98.6 nT with the patch and 0.002 nT without,
  under 5 nT of added noise. It runs to the end both ways; the recovered model's correlation with the true block goes from
  0.01 to 0.41 (one noise seed, `review_gallery.py`).

## What this does not show

- **`engine="choclo"` ignores `M` completely**, before and after this patch, with no warning. That is a separate
  problem.
- **`M` set after data have been computed once is ignored**, also with no warning, before and after this patch.
- Only the magnetic and shared potential-field tests were run, plus one dask test. Our machine was too busy for the rest:
  the equivalent-source, gravity and differential-equation tests, two dask magnetic tests, and everything outside
  `tests/pf` and `tests/dask`. `result.json` lists them. Of the tests in `tests/pf` and `tests/dask`, only the two named
  `test_mag_nonLinear_Amplitude` set `M`, and both were run.
- Those two tests passed even with the bug, so their passing says little about the fix.
- Skipped tests are not passes. One Python version on one platform.
- The fix was written from a summary of the issue, not the page itself.
- A second AI agent (same model) re-ran the 13 files in a fresh clone, got the same outcome for every test, tried 18 more
  inputs (`review_inputs.py`) and left the patch unchanged. No person has reviewed it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

At this commit the contribution guide says nothing about AI-written patches. Our screening found an open pull request
that would add an AI policy ([#1869](https://github.com/simpeg/simpeg/pull/1869)); read it before sending anything. The
guide asks for a tightly scoped change, tests for all new code, passing tests, and a mention of
`@simpeg/simpeg-developers` when it is ready for review. `black`, `ruff` and `flake8` with the project's settings
report nothing on the two files.
