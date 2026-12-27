# mwaskom/seaborn: recipe notes (2026-12-27)

Recipe: `trial/recipes/mwaskom_seaborn.py`. Every number below re-counts from
`trial/tasks/mwaskom_seaborn.tasks.jsonl`, `trial/tasks/mwaskom_seaborn.testids.jsonl.gz`,
`/srv/dnp-trial/envs/mwaskom_seaborn/*/env.json`, or the logs in
`/tmp/claude-0/s/518496990074/scratchpad/jobs/job1/seaborn_notes/`.

## What the codebase needs

- Pure Python, built with flit_core. No compiler, no build step, no data files. The editable install is the
  rig's default (`install` is not overridden).
- Python 3.12 for the whole window. Dependencies: numpy, pandas, matplotlib, plus the `stats` extra (scipy,
  statsmodels) so the tests that need them run instead of skipping, plus pytest. Late commits pin pytest in a
  `[dependency-groups] test` table (`pytest==9.1.1`); the recipe takes that pin when it exists.
- pytest: `-o addopts= --continue-on-collection-errors`, `MPLBACKEND=Agg` (as the project's CI sets it).

## Proof: all 3 candidates (the codebase has only 3)

| Task | Fix date | Source files | F2P | P2P | Flaky | Skipped | Seconds | Environment |
|---|---|---|---|---|---|---|---|---|
| mwaskom__seaborn-5023f2ee88 | 2025-01-26 | 2 | 165 | 619 | 0 | 0 | 715.7 | 12e11fe5a9b2 |
| mwaskom__seaborn-886c4a2c34 | 2026-07-05 | 1 | 1 | 119 | 0 | 0 | 285.0 | 9cdc6dc24d90 |
| mwaskom__seaborn-92d1a7e1b3 | 2026-07-05 | 1 | 1 | 258 | 0 | 1 | 313.1 | 9cdc6dc24d90 |

- Yield: 3 validated of 3 tried, 0 rejected.
- Seconds are whole-candidate wall time at `--jobs 1` while the machine's load average was 14 to 33 on 4 CPUs
  (seven other jobs). The one run made at load about 2.5 (first attempt at 5023f2ee88, before
  `--continue-on-collection-errors`) took 278.0 s: 13 s environment, 117 s and 142 s for the two fix runs of
  784 tests, 3 s for a parent run that stopped at collection. Setup of a tree takes 1 to 2 s.
- The one skip is `test_cumulative_requires_scipy`, "Test requires scipy's absence". It is correct to skip it
  with scipy installed.
- `python -m trial.selftest --task mwaskom__seaborn-886c4a2c34` (stand-in agents, no model): 4 of 4 checks
  pass; unfixed tree not resolved, real fix resolved, grading about 73 s per run. It had to be started through
  `seaborn_notes/selftest_wrapper.py` because of the rig problem below.

## Environments

2 for the 24 months: one per UTC day that has a candidate (`ENV_STEP_DAYS = 1`).

| Key | As of | Size (`env.json` bytes) | Build seconds | Tasks |
|---|---|---|---|---|
| 12e11fe5a9b2 | 2025-01-26 | 430.1 MB | 13.2 | 1 |
| 9cdc6dc24d90 | 2026-07-05 | 432.9 MB | 48.9 | 2 |

Most of each is hard links into uv's cache. A window longer than a day is not safe: a resolution dated before
the commit that introduced `pytest==9.1.1` may not find that release.

## Things the coordinator should know

1. **5023f2ee88 is validated by the rig's rule but is not a bug with a failing test.** The commit is
   "Address some upcoming deprecations". All 165 fail-to-pass ids are in `tests/test_base.py` and their parent
   outcome is `not_collected`: the fix's version of that file imports `get_converter` from `seaborn._compat`,
   a helper the fix adds. No test ran and failed on the parent; all 619 tests of the other changed file pass
   before and after. An agent can only "resolve" it by adding a private function with that exact name. The rig
   has no rejection reason for "fail-to-pass only through a collection error"; I did not change the rig. I
   would leave this task out, which leaves seaborn with 2 usable bugs, both dated 2026-07-05, both 1 source
   file.
2. **Without `--continue-on-collection-errors` the same task counted 784 fail-to-pass and 0 pass-to-pass**,
   because pytest stops the whole session when one file cannot be imported. The first-run record is kept in
   `seaborn_notes/tasks_run1_before_continue_on_collection_errors.jsonl`. Other recipes with multi-file
   candidates probably have the same inflation; the flag is not in `_base.PYTEST_ARGS`.
3. **Rig problem, not fixed by me:** `describe._store` raises `KeyError` when a codebase has no
   `<codebase>.descriptions.jsonl` yet (missing file and empty cache compare equal), so
   `python -m trial.selftest --task ...` fails for any codebase that has not been through `describe`.
4. The first validation attempt was deferred: the shared proxy answered 429 for `pypi.org`
   (`validate_seaborn_1.log`). It worked on the next attempt, run with `UV_HTTP_RETRIES=12
   UV_CONCURRENT_DOWNLOADS=2`; I cannot say whether those settings or the timing made the difference.
5. Not tested: any real agent; `tests/test_utils.py` (its `load_dataset` tests need the network and are not
   among the changed test files of any candidate).

## Full validation

Everything is already decided, so this prints "0 to do now":

```
python -m trial.validate seaborn --jobs 1
```

To redo it from nothing, delete the two `trial/tasks/mwaskom_seaborn.*` files first. Measured: 1,314 s
(22 minutes) for the 3 candidates at `--jobs 1` under the load described above; about 10 minutes expected on a
quiet machine (estimate, from the one low-load run). The environments are already built.
