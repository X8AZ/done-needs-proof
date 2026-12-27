# pymc-devs/pymc: recipe notes (2026-12-27)

**Status: not proven.** One of 41 candidates has been validated here. Work stopped when validation moved to
another machine. Recipe: `trial/recipes/pymc_devs_pymc.py`; its docstring gives the reason for each setting.
Numbers re-count from `trial/tasks/pymc_devs_pymc.*`; the logs named below are in the private folder
`jobs/job1/pymc_notes/` of the session's scratch and are not in the repository.

## What was run

- **Dependencies resolve for all 41 candidates** (`resolve_all.out`): 25 distinct environments. pymc moves its
  pytensor pin every few weeks, so few bugs can share. 12 of the 41 share `a88626a390cb` (October 2026).
  Only `a9b83c020f75` has been built: 80.3 s, 962,724,296 bytes.
- **Validated: 1 of 1 tried** (`validate_1.log`): `53e0774685` (2025-02-24, 1 source file), 2 fail-to-pass,
  49 pass-to-pass, 0 flaky, 0 skipped, 4 failing at the fix commit. No rejections.
- Time: 1,206.6 s. Parent run 546.5 s, first fix run 530.8 s, second fix run 42.8 s. The first run in each tree
  compiles C from an empty cache; the second fix run reuses it. The machine was shared with other jobs.

## Open defect: pytensor cannot link to a BLAS

The 4 tests that fail at the fix commit fail because of the environment, not the bug: `test_scan` and three
`test_custom_dist_multivariate_logp` cases in `tests/distributions/test_custom.py`. pytensor warns "could not link
to a BLAS installation" and the warning is raised as an error. They fail in all three reference runs, so they drop
out of both id sets (this machine has the runtime `libblas.so.3` but no development link), but a bug whose own new test meets this warning would be wrongly rejected as `no_fail_to_pass`.

**Fix this before validating the rest.** Likely repair, not tried: install a system BLAS with its development link
(`apt-get install libopenblas-dev`) and, if pytensor does not find it by itself, set
`PYTENSOR_FLAGS=blas__ldflags=-lopenblas` in the recipe's `ENV`. Then run
`python -m trial.validate pymc --jobs 1 --only 53e0774685` with its existing record removed (a decided candidate is
not run again) and check that `failing_at_fix_count` falls from 4 to 0. The committed record was made before this repair.

## Not tested

- Any candidate with pytensor 2.28 or later, including all of pytensor 3.x (numba instead of C).
- `bca2b1e02b`, whose pytensor is a git commit chosen by date; it resolves but has never been built.
- The jax / alternative-backends environments, multi-file fixes, and the rig's self-test on a pymc task.

## Full validation

`python -m trial.validate pymc --jobs 1` from the repository root; it resumes and does the 40 left.
At the one measured time that is about 800 minutes; one bug is too few to trust that figure, and later pytensor
versions may be much faster or slower. 25 environments at the one measured size are about 24 GB if all are kept
(less where uv's cache is shared), so on a small disk run in date batches with `--only` and delete each batch's
environments afterwards.
