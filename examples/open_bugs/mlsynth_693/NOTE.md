# mlsynth #693: `GEOX` given a plain dict fails with an unrelated `AttributeError`

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled from source; allow longer for the first download):

    uv run --quiet --no-project --python 3.12 --no-build --with numpy==2.5.5 --with pandas==3.1.2 --with scipy==1.18.1 --with numba==0.68.1 --with matplotlib==3.11.2 --with scikit-learn==1.10.0 --with scikit-optimize==0.10.2 --with statsmodels==0.15.0 --with cvxpy==1.10.0 --with ecos==2.0.14 --with pydantic==2.14.4 --with pyarrow==27.0.0 --with PyYAML==6.0.5 --with threadpoolctl==3.8.0 python check_patch.py

It runs the report's example on `main` (`49713e75a958`), then again with `patch.diff` applied:

| | Before | After |
|---|---|---|
| `GEOX(GEOXConfig(**cfg)).fit()` | `['u1', 'u4']` | `['u1', 'u4']` |
| `GEOX(cfg).fit()` | `AttributeError: 'dict' object has no attribute 'inference'` | `['u1', 'u4']` |

**The project's own tests** (Python 3.12, numpy 2.5.5, pandas 3.1.2, cvxpy 1.10.0, Linux), 24 files: every
`test_geox*.py`, and nine on specification files, configs, results, design comparison and code `GEOX` shares:

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 1084 | 0 | 16 |
| After | 1085 | 0 | 16 |

No test changed outcome. The extra pass is the new test, which fails without the fix with the reported error.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`GEOX.__init__` stored whatever it was given, so a dict got as far as `config.inference` inside `fit()`. Every other
module in `mlsynth/estimators` has a branch for a dict. The patch gives `GEOX` the one that `PANGEO`, `SYNDES` and
`SPOTSYNTH` have: build the `GEOXConfig`, and turn pydantic's `ValidationError` into `MlsynthConfigError`. In
`mlsynth/estimators/geox.py` it adds 15 lines and removes 3. It also adds one test and a changelog entry.

This repairs `load_spec` for `GEOX` too. It hands every estimator a dict, so a `GEOX` read from a file failed in the same
way. The existing test of `load_spec` for every estimator did not notice, because it does not call `fit()`.

A wider check: add `other_inputs.py` to the end of the command above. Five bad dicts and an empty one (misspelled or
missing field, wrong type, value out of range, column not in the panel) were accepted before; now each is refused when
`GEOX` is built, with `MlsynthConfigError`, or `MlsynthDataError` for the missing column. A dict and a `GEOXConfig` give
the same design and power table with the default engine and with `augsynth`. The caller's dict is not changed.

## What changes for users

- A bad dict raises when `GEOX` is built, not in `fit()`.
- After `GEOX(cfg)`, `.config` is a `GEOXConfig`, no longer the dict. A `GEOXConfig` is kept as the same object.

## What this does not show

- The rest of the test suite was not run: by the project's own timings it takes 13,612 seconds in one process. The
  benchmark cases were not run and the docs were not built. No numerical code changed.
- Of the 16 skipped tests, 9 need `numpyro` and 5 the SCIP solver, which were not installed; 2 do not apply to their
  parameter. A skipped test is not a passed test. So `GEOX` with the `mvbbsc` engine was not tested.
- One platform and one Python version (3.12). The project's CI uses 3.11 and also runs 3.10 and 3.13.
- Other wrong types, such as `GEOX(None)`, are still accepted when built and fail in `fit()`. `TBR` refuses them; the
  issue is about dicts, so this patch does not.
- `save_spec` refuses a `GEOX` instance, before and after the patch. That is a separate matter and was left alone.
- We read the issue only as a page-reading model's summary. It says the issue suggests a fix but not what it is, so this
  one was written without seeing it and may differ.
- No second agent and no person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule on AI-assisted patches. The README says fixes are always welcome, and `CLAUDE.md` holds the project's own
instructions for AI agents. What the project asks of a bug fix:

- a test that fails without the fix, and no docstring that still states the old behaviour: done;
- a `hypothesis` property and an entry in `tools/mutation/targets.toml` for each defect the change could bring back:
  **not done**, to keep the patch small. By hand, the new test does fail when the error class is wrong and when the dict
  is not validated;
- the full suite, and the pull request template filled in: **not done**.

The project's owner opened this issue and merges often, so look at the issue and at `main` again before sending.
