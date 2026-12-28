# dynamics-lib #359: `evaluate` ignores the units of a component's parameters

**The change to `evaluate` is the reporter's.** The issue proposes the same line, `eval_unit = detected_unit or
self.x_unit`, and names `Exponential`'s amplitude as a second place. **What this folder adds is that the line alone makes
`Convolution` worse.** `Convolution` adds up peaks it computes with `evaluate` and peaks it computes from raw parameter
values. Both ignored units, so their relative heights were right. With only the first kind fixed, the damped oscillator
in `review_inputs.py` drops from 0.5457 to 0.0353 of the height of the Lorentzian next to it, in a model with x in meV
and y in 1/ueV where nobody converted anything. The patch here fixes both kinds.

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
| default branch (`df75b40e3ce8`) | 2598 passed, 0 failed, 0 skipped | 2605 passed, 0 failed, 0 skipped |
| `develop` (`cbdf50b6b5f9`) | 2600 passed, 0 failed, 0 skipped | 2607 passed, 0 failed, 0 skipped |

No test changed outcome. The seven extra passes are the cases of the two new tests; all seven fail without the fix.
`python compare.py` recounts this from the recorded outcomes.

## Cause and fix

`evaluate` compared the unit of x with `x_unit`. When they agreed, or x had no unit, it told the component to skip all
unit handling. That is only right while every parameter is still in the unit `x_unit` implies, and
`parameter.convert_unit()` breaks that. With x in another unit the same component gave the right answer.

The patch has three parts:

- `model_component.py`, one line: `evaluate` always passes the unit of x on (`x_unit` for a plain array), so the
  conversion code that was already there runs.
- `exponential.py`, one line: the same for `Exponential.amplitude`, whose unit was ignored for every x.
- `convolution/`: a helper, `ConvolutionBase._component_value`, gives a parameter's value in the unit `evaluate` would
  use. The analytical formulas, the delta peaks and the width warnings now read values through it.

Two wider checks; add the file name to the end of the command above:

- `other_inputs.py` converts, one at a time, the parameters with a unit of eight components, and three in a collection,
  and evaluates with x plain, in meV and in ueV. The curve changed in 49 of 75 checks before the patch and in none after.
- `review_inputs.py`, 26 checks by a second agent: a list and a `DataArray` as x, a dependent width, a copy, a fit, a
  diffusion model, every kind of peak convolved with each resolution shape, detailed balance. 22 were wrong before and
  none after. With only the two single-line changes, 14 are wrong, two of which were right before.

## What a maintainer should weigh

- **It costs time.** The skipped step was there on purpose, for speed. One `evaluate` of a Gaussian on 200 points went
  from about 12 to about 31-41 microseconds; the issue reports 12 and 37. A `Convolution` of two peaks with a formula went
  from about 23-71 to about 55-146 (`timing.txt`, very noisy, busy machine). The project's diffusion-model fitting test
  showed no difference beyond the noise; that was timed before `convolution/` was changed.
- **Some curves change although nobody converted a parameter.** With x and y in different scales, such as `x_unit='meV'`
  and `y_unit='1/ueV'`, the area is stored as 1000 instead of 1, and `evaluate` with a plain x was 1000 times too large.
  It is now right. With both in the same scale nothing changes.
- **One new error.** A parameter whose unit cannot be converted to the one needed, such as a width made dependent on
  `w*w`, was used as a bare number. `evaluate` now raises `UnitError`.
- **It is wider than the report.** The `convolution/` part is not in the issue, but the parts belong together: either one
  alone gets the relative peak heights wrong.

## What this does not show

- `Polynomial` was not changed: its coefficients carry no unit. The issue says they need separate handling, and #358
  covers the unit they should have. `ExpressionComponent` handles units in its own way and was not checked beyond the
  project's tests.
- The tutorial notebooks were not run and the docs were not built. One platform, one Python version; the project also
  supports 3.13 and 3.14.
- One integration test downloads two data files, which our network blocks. We gave it the same files from the clone;
  their checksums match the ones in the test.
- We read the issue only through a page-reading model's summary, so compare its words with the first paragraph.
- No person has reviewed this. A second agent reviewed the first version, found the `Convolution` problem and wrote that
  part of the patch. No other agent has reviewed that part.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, two separate agents) wrote the patch, the tests and this note. Nothing has been sent to the project.

We found no rule on AI-assisted patches in `CONTRIBUTING.md`. What it asks of a bug fix:

- a branch from `develop` and a pull request to `develop`, not `master`: `patch.diff` applies to both;
- docstrings and unit tests updated: done;
- the `[scope] bug` label and a clear title: for whoever sends it;
- `pixi run check` passing: **not run**, as we did not use pixi. Run separately: `ruff check` and `pydoclint` on the
  changed files, `ruff format --check`, `format-docstring` and the unit tests, all clean. `ruff check` on everything
  gives 12 `RUF101` notices in files or lines we did not touch, the same 12 without the patch. The licence, notebook,
  prettier and `pyproject` checks were not run.

The reporter is a maintainer and may fix this at any time. On 28 December 2026 the issue was open with no linked pull
request, and no branch in the repository had changed that line. Look again before sending.
