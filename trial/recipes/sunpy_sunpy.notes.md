# sunpy/sunpy: recipe notes (2026-12-28)

Held-back codebase: environments and reference runs only. No agent has been run on any of its bugs; the
self-test used the rig's stand-in agents. Numbers re-count from `trial/tasks/sunpy_sunpy.*`.

**Result: 73 of 73 candidates tried, 55 validated, 18 rejected.** 0 flaky ids; 0 tests fail at the fix commit in
the validated bugs. Median 39 s per validated bug (`--jobs 2`, machine shared with other validations).
`python -m trial.selftest --task sunpy__sunpy-291b40de6b`: 4 of 4 checks pass.

| Rejected for | Count | Why |
|---|---|---|
| `no_fail_to_pass` | 15 | 14: the changed tests that can run offline already pass on the parent (in `f9d41132c3` all 18 need the internet and are skipped). `8245bdbbde`: its one new test also fails at the fix; the next commit is "Fix test" |
| `no_test_targets` | 1 | `187b3b173e` changes only a test helper |
| `fix_run_collected_nothing` | 1 | `b42f4d5de8`: its test file holds no pytest test |
| `fix_run_collection_error` | 1 | `a592964f4a`: its test imports `METISMap` from a module that does not have it |

## Two environment faults found and repaired

1. **Expired leap-second file.** Dependencies are as old as the fix but the clock is today's, so astropy warns that
   its bundled leap-second table has expired, once per process. sunpy turns warnings into errors, so the first
   test that used a time failed. In the proof set this hit 5 of 11 bugs and wrongly rejected `c993a87a99`. The recipe
   lets that one warning through. **Any codebase that uses astropy times and errors on warnings can have this.**
2. **A package only the fix needs.** `1d3e5ba5de` starts to depend on ndcube, but the rig resolves the parent's
   list. The recipe adds packages named only by the fix (also `asdf-standard` for `053face630`). An agent on those
   two bugs can therefore see that the package is installed.

## Known limits

- Figure tests are run but their images are not compared: the reference hashes hold only for the exact versions of
  sunpy's separate figure job. A fix visible only in the picture cannot validate (`b39b523ab5`).
- Tests marked `remote_data` are skipped.
- 8 validated bugs have no pass-to-pass test, so a regression in the changed file would not be seen there.
