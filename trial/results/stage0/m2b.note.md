# pydata__xarray-54ac2fe225 on machine 2: not run

29 December 2026. The grader rebuild crashed, so neither of the two runs in `m2b.queue.jsonl` was started and
there is no `m2b.results.jsonl`. No agent has seen this bug on this machine.

## What happened
- Command: `python -m trial.validate xarray --only 54ac2fe225`, in a throwaway copy of the repository with only this
  bug's record removed (it was already decided here, so validate would have skipped it). The published record is unchanged.
- Result: rejected, `fix_run_incomplete`, return code -11 (segmentation fault), after 376 s.

| Reference run | 28 December, 02:45 UTC | 29 December, 03:57 UTC |
|---|---|---|
| before the fix | complete, 2839 tests | crashed, 2712 tests |
| with the fix, run 1 | complete, 2839 tests | complete, 2839 tests |
| with the fix, run 2 | complete, 2839 tests | crashed, 2712 tests |

- Both crashed runs stop after the same last reported test,
  `xarray/tests/test_backends.py::TestDask::test_save_mfdataset_compute_false_roundtrip`.
- One crash was with the fix and one without it, so the fix is not needed for the crash. It is intermittent: 2 of 6 runs here.
- The cause was not traced. The container restarted at 03:49 UTC, between the two sets of runs. The environment
  (`833ffaa7b579`) is the same one, and the isolation test passed after the restart.
- The rebuild was not repeated until it passed: a grader that crashes now and then could cut short a graded run.

## Other runs on this machine
- Of the 112 finished stage 0 runs, all 112 graded test runs ended normally, with pytest's closing summary line.
- In 2 of them the first graded test run was cut short and the rig graded again, as it is built to do. The reason for those
  two was not traced, so the same crash is possible. Bugs: pydata__xarray-5ce69b2b99 (environment `3d55eadabcae`), pydata__xarray-cf0d0eaf99 (environment `448efde4c888`).
- 13 validated bugs share this environment, counting this one. One of the others was in the finished queue. Any of them could
  meet the same crash in later stages.

## State left behind
- The grader of 28 December is back in place in the private folder, and the crashed rebuild is kept beside it.
- The environments are kept.
