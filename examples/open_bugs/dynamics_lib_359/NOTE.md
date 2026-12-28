# dynamics-lib #359: `evaluate` ignores the units of a component's parameters

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled from source; allow longer for the first download):

    uv run --quiet --no-project --python 3.12 --no-build --with easyscience==3.0.2 --with numpy==2.5.5 --with scipy==1.18.1 --with scipp==26.11.0 --with plopp==26.11.0 --with matplotlib==3.11.2 --with h5py==3.16.0 --with sympy==1.14.0 --with ipython==9.19.1 --with ipywidgets==8.1.9 python check_patch.py

It runs the report's example on the default branch (`df75b40e3ce8`), then again with `patch.diff` applied:

| `Gaussian(area=1.0, width=1.0, x_unit='meV')` at x = 0 | Before | After |
|---|---|---|
| area 1 meV | 0.39894228 | 0.39894228 |
| the same area as 1000 ueV | 398.9422804 | 0.39894228 |

**The project's own tests**, the whole `tests/` folder (Python 3.12, numpy 2.5.5, scipp 26.11.0, easyscience 3.0.2, Linux):

| | Before | After |
|---|---|---|
| default branch (`df75b40e3ce8`) | 2598 passed, 0 failed, 0 skipped | 2602 passed, 0 failed, 0 skipped |
| `develop` (`cbdf50b6b5f9`) | 2600 passed, 0 failed, 0 skipped | 2604 passed, 0 failed, 0 skipped |

No test changed outcome. The four extra passes are the cases of the one new test; all four fail without the fix.
`python compare.py` recounts this from the recorded outcomes.

## Cause and fix

`evaluate` compared the unit of x with `x_unit`. When they agreed, or x had no unit, it told the component to skip all
unit handling. That is only right while every parameter is still in the unit `x_unit` implies, and
`parameter.convert_unit()` breaks that. With x in another unit the same component gave the right answer.

The patch always passes the unit of x on (`x_unit` for a plain array), so the conversion code that was already there
runs: one line in `model_component.py`, plus comments and docstrings. A second line, in `exponential.py`, does the same
for `Exponential.amplitude`, whose unit was ignored for every x.

A wider check: add `other_inputs.py` to the end of the command above. It converts, one at a time, the parameters with a
unit of eight components, and three in a collection, and evaluates with x plain, in meV and in ueV. The curve changed
in 49 of 75 checks before the patch and in none after.

## What a maintainer should weigh

- **It costs time.** The skipped step was there on purpose, for speed. One `evaluate` of a Gaussian on 200 points went
  from about 9-12 to about 32 microseconds (`timing.txt`, busy machine). The project's diffusion-model fitting test
  showed no difference beyond the noise.
- **One new error.** A parameter whose unit cannot be converted to the one needed, such as a width made dependent on
  `w*w`, was used as a bare number. `evaluate` now raises `UnitError`.

## What this does not show

- **`Convolution` still has the same fault, and this patch does not fix it.** Its analytical path reads parameter values
  directly. `not_fixed.py` shows a peak of 0.509737 become 0.000637 when a width is written in ueV, with or without the
  patch. The report is about `evaluate`, so this was left alone.
- `Polynomial` was not changed: its coefficients carry no unit. `ExpressionComponent` handles units in its own way and
  was not checked beyond the project's tests.
- The tutorial notebooks were not run and the docs were not built. One platform, one Python version; the project also
  supports 3.13 and 3.14.
- One integration test downloads two data files, which our network blocks. We gave it the same files from the clone;
  their checksums match the ones in the test.
- We read the issue only as a page-reading model's summary. It says the issue suggests a fix, but not which, so compare.
- No person has reviewed this, and no second agent has yet.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule on AI-assisted patches in `CONTRIBUTING.md`. What it asks of a bug fix:

- a branch from `develop` and a pull request to `develop`, not `master`: `patch.diff` applies to both;
- docstrings and unit tests updated: done;
- the `[scope] bug` label and a clear title: for whoever sends it;
- `pixi run check` passing: **not run**, as we did not use pixi. Run separately: `ruff check` and `pydoclint` on the
  changed files, `ruff format --check`, `format-docstring` and the unit tests, all clean. `ruff check` on everything
  gives 12 `RUF101` notices in files or lines we did not touch, the same 12 without the patch. The licence, notebook,
  prettier and `pyproject` checks were not run.

The reporter is a maintainer and may fix this at any time, so look at the issue and at `develop` again before sending.
