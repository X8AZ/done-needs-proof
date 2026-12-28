# pymc-devs/pymc: recipe notes (2026-12-28)

**Status: full validation in progress on one machine.** Recipe: `trial/recipes/pymc_devs_pymc.py`; its docstring
gives the reason for each setting. Numbers re-count from `trial/tasks/pymc_devs_pymc.*`.

## Memory: run at most 2 jobs on 15 GB, and check for kills

`tests/distributions/test_continuous.py` grows to about 6 GB in one pytest process. With `--jobs 3` on a 15 GB
machine the kernel killed three test runs. **A killed parent run is not caught by `trial/validate.py`:** it checks that
the two fix runs completed, not the parent run. Every test the parent run never reached then counts as "does not
pass on the parent", so the bug validates with false fail-to-pass ids and too few pass-to-pass ids. That was about to
happen to `b0e5091c70`; the run was stopped before it was recorded and the three bugs are being redone with 2 jobs.

Check after any validation, for any codebase: the last line of each `ref_parent_1.report.jsonl.gz` and
`ref_fix_*.report.jsonl.gz` in the grader folder must have `"kind": "session"`, and `dmesg | grep -i "out of memory"`
must be empty. Suggested repair in `validate.py` (not made here): treat an incomplete parent run like a fix one.

## Environment faults found and repaired

- **BLAS.** pytensor installed from PyPI finds no BLAS and warns, and pymc's tests turn warnings into errors.
  `apt-get install libopenblas-dev` is not enough by itself; the recipe's `ENV` also sets
  `PYTENSOR_FLAGS=blas__ldflags=-lopenblas`. With both, `53e0774685` goes from 4 failing tests at the fix commit to 0,
  and `603b487716`, wrongly rejected before, validates.
- **matplotlib** is missing from environments with arviz 1.x and is now installed; it cost 2 tests in `b45f042d3a`.
- All records were re-made after these repairs.
