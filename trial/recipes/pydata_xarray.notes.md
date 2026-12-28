# pydata/xarray: recipe notes (2026-12-27)

Recipe: `trial/recipes/pydata_xarray.py`. The numbers re-count from `trial/tasks/pydata_xarray.tasks.jsonl`,
`.rejected.jsonl` and `.testids.jsonl.gz`.

**Status.** Full validation finished on 2026-12-28 at 03:21 UTC on machine m2: 272 of 272 candidates decided, 226
validated, 46 rejected. The recipe was repaired twice on the way (last section).

| Rejected because | Bugs | |
|---|---|---|
| `no_fail_to_pass` | 44 | nothing fails before the fix and passes after it |
| `fix_run_collected_nothing` | 1 | 71cfb13ac7: its only test file skips itself |
| `fix_run_incomplete` | 1 | f25637d9cf: the test process crashed (segmentation fault) in two separate tries |

- Seconds per validated bug: median 93, longest 1375 (3 or 4 jobs at once, beside other work).
- 1 flaky id in all, in 15ed8e5256.
- 27 environments, 15 GB on disk together with this machine's other codebase.

## Bug reports, final prompts

99 of the 226 bugs have an original report; 18 of those pass the judge and 81 fail (40 missing, 28 leak and missing,
13 leak). 161 reports were written. 47 bugs are left out: 29 the writer declined, 16 the judge says no wording could be
fair, 1 judge_rejected (516ec07ef2), 1 not_a_bug_report. So 179 bugs have a report.

74 version 2 rows made with the prompts before the final ones are marked `superseded` (old status in `status_before`).
Without that, `describe.pick` returned the older report of a bug the final prompts had left out; it did so for
e75bcf95b8 and 94302f80bd.

## First proof on the first machine: 6 validated of 7 decided

| Task | Fix date | Source files | F2P | P2P | Flaky | Skipped | Seconds | Environment |
|---|---|---|---|---|---|---|---|---|
| e28f1714bc | 2025-01-29 | 1 | 6 | 1032 | 0 | 209 | 338.1 | 44927a83afc8 |
| 7e4b43b55d | 2026-02-06 | 1 | 2 | 511 | 0 | 2 | 138.9 | f966a62cad16 |
| a635d86b7d | 2026-04-13 | 2 | 2 | 1046 | 0 | 20 | 310.9 | a2773674c2aa |
| abdc46498d | 2026-08-14 | 2 | 3 | 218 | 0 | 3 | 402.1 | 8e25dd4a9530 |
| 4b0ab62db6 | 2026-10-07 | 1 | 1 | 29 | 0 | 0 | 142.2 | b54eafce2fe3 |
| 6e744ed3d3 | 2026-12-17 | 3 | 1 | 698 | 0 | 35 | 363.9 | 57fdc6ebc70c |

- Rejected: c3a398e856 (2026-06-03), `no_fail_to_pass`: every changed test already passes on the parent, with
  1049 passing before and after. A property of the bug, not of the environment.
- Interrupted, not decided: 15f9b9b785. Not started: 1e1938fa76, c0dc71b170, 4d05aa84fb, 58f26f99ed.
- **Gap in the spread:** nothing between 2025-01-29 and 2026-02-06 is decided here.
- Seconds are whole-candidate wall time at `--jobs 1` on a busy shared machine, including the environment build.

## Cross-check on a second machine

Machine m2 validated the same six again (commit a704a09 on `claude/trial-m2`). Same environment keys, and the
same fail-to-pass, pass-to-pass, flaky and skipped ids for all six. The free text of the skip/xfail reasons
differs for four of them. m2 took 39 to 136 s a bug (620.7 s for the six).

## Skips

The 209 skips of e28f1714bc are the tests' own parameter combinations ("dim not in this test", "numpy does not
support this"), not missing packages. Missing optional packages that do cause skips: iris (13 each in
6e744ed3d3 and a635d86b7d), polars (3 in 6e744ed3d3), cupy (1 and 2). The `skipped` count also includes xfails.

## Environments

- One per 30-day window. The 272 candidates fall in 25 windows, so expect at least 25 environments; a change
  in a commit's own dependency list inside a window adds another.
- Each is 961 to 1050 MB by `env.json`, but files are hard links into uv's cache: only about 1 MB each is not
  shared with the cache, so deleting one frees almost nothing until the cache is pruned.
- The six above are kept (5.2 GB by `du`). The two behind the rejected and the interrupted candidate were deleted.

## A rig behaviour to know about

`validate.py` writes the test-id file only at the end of a run. The interrupted run had left ids for 1 of its 6
tasks, and that file went into the extra machines' starting point (cb4edb9). It is rebuilt here from the saved
grader records with `validate.write_testids`; no test was re-run for it. Any other codebase whose run was cut
off can have the same gap.

## Recipe repairs of 2026-12-28 (machine m2)

Both repair the environment or the choice of test files, touch no file frozen with the plan, and were made before any
trial run. Each is a rule that applies to every bug it fits.

1. **Shared base tests (`test_targets`).** A fix that changes only `xarray/tests/backends/base.py` had no test file to
   run (`no_test_targets`): its classes are run through the backend test files. The recipe now runs the test files in
   that folder that import one of its `...Base` classes. It fits three bugs: ddbd474109, 59f86bf77c, 116c7e6a0c.
   The test files of every bug validated before the change are the same as before.
2. **Package date (`exclude_newer`).** From late September 2025 xarray requires `numba>=0.62`, whose final release is
   later than the start of its 30-day window (2025-09-09), so nothing could be installed (`env_build_failed`). Commits
   of that window with that requirement now use 2025-09-28T19:08:48Z, the earliest fix date among them. It fits five
   bugs: 20d3773471, c131fbf1bb, a440558158, cbe04e61ab, c703ce4ef3. No other bug's date moved.
