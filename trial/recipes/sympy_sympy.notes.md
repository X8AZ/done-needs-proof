# sympy/sympy: recipe notes (2026-12-27)

Held-back codebase: environments and reference runs only; no agent was run on any of its bugs. Recipe:
`trial/recipes/sympy_sympy.py`; its docstring gives the reason for each setting. Numbers re-count from
`trial/tasks/sympy_sympy.{tasks,rejected}.jsonl`, `/srv/dnp-trial/envs/sympy_sympy/*/env.json` and the logs in
`/tmp/claude-0/s/518496990074/scratchpad/jobs/job1/sympy/logs/` (v01, v02, selftest_5900d4a853).

**Work stopped part way**, when the coordinator moved sympy to another machine: 15 candidates were picked, 11
decided, 4 never started.

## Proof: 11 of 434 candidates tried, 8 validated, 3 rejected

| Fix | Date | Source files | F2P | P2P | Skipped or xfail | Seconds | Environment |
|---|---|---|---|---|---|---|---|
| 42747cdfcc | 2026-03-09 | 1 | 1 | 12 | 0 | 59.5 | dd4099c296cc |
| 6c4d602aeb | 2026-08-03 | 5 | 2 | 429 | 1 | 394.5 | be073c3666db |
| 270367c9ae | 2026-09-03 | 2 | 4 | 66 | 7 | 74.7 | be073c3666db |
| 74917363a3 | 2026-09-03 | 1 | 2 | 59 | 0 | 614.4 | be073c3666db |
| bbd0c57686 | 2026-09-28 | 1 | 4 | 199 | 0 | 752.6 | be073c3666db |
| 6254b6c6b5 | 2026-11-23 | 4 | 8 | 84 | 0 | 53.1 | 9ca9e302b37b |
| 5900d4a853 | 2026-11-28 | 1 | 2 | 41 | 0 | 59.7 | 9ca9e302b37b |
| 1526a2d251 | 2026-12-24 | 1 | 13 | 11 | 0 | 71.9 | 9ca9e302b37b |

In all 8: 0 flaky ids, 0 tests failing at the fix, 0 collection errors on the parent.

Rejected:

- `d926da8bf1` (2024-12-28), `fix_run_collection_error`, a property of the commit: tensorproduct.py uses
  `_BraKind` without importing it, so `sympy.physics.quantum` cannot be imported at the fix commit.
- `f9a6c6dda7` (2025-12-14), `no_fail_to_pass`: moves mpmath imports; 169 tests pass before and after. Its
  environment has mpmath 1.3.0. Whether the parent fails with an mpmath 1.4 pre-release was not checked.
- `e54e0df288` (2026-06-15), `fix_run_collection_error`, **a property of this machine**: the pyglet test needs an
  X display. It is the only candidate that changes a pygletplot test. No virtual display was tried.

Skips: 6 tests want TensorFlow and 1 wants JAX (`270367c9ae`; the TensorFlow printer test that fix adds runs without
it and is fail-to-pass); 1 is an xfail mark.

Self-test with the rig's stand-in agents (no model) on `5900d4a853`: 4 of 4 checks pass.

## Not proven

- **Nothing before 2026-03 has validated.** The two older candidates decided were both rejected. Their
  environments built and their tests ran, but no fail-to-pass set from 2025 has been seen.
- **The 2025-06-01 environment has never been built** (66 candidates). It resolves; its install was running when
  work stopped and was deleted.
- Not started: `fe0229206b` (2025-03), `6599adc727` (2025-07, 4 files), `22799dc7ab` (2025-08, a slow Hypothesis
  test), `64f6d2cb04` (2025-10, 2 files). Run these first; they cover the gaps above.
- No Hypothesis test has run under the recipe's "ci" profile yet, so that setting is untested.
- Flint-only and gmpy2-only test variants do not run (python ground types, see the recipe). 12 candidates have a
  diff that mentions flint, gmpy or GROUND_TYPES; a fix to the flint path alone would show as `no_fail_to_pass`.
- 12 candidates change no test function (ruff clean-ups and the like) and will probably be `no_fail_to_pass`.

## Environments

6 for all 434 candidates; 5 built, 456 to 503 MB each (`env.json` bytes), 2,297 MB together (`du -sm`, hard links
counted once). Build 27 to 44 s each.

| Dates from | Key | Candidates |
|---|---|---|
| 2024-12-28 | 50a347481d5e | 56 |
| 2025-06-01 | 4c2a9c674016 (not built) | 66 |
| 2025-11-15 | 1c8257ec8810 | 63 |
| 2026-02-24 | dd4099c296cc | 38 |
| 2026-07-15 | be073c3666db | 105 |
| 2026-11-01 | 9ca9e302b37b | 106 |

## Full validation (not started)

`python -m trial.validate sympy --jobs 2` from the repository root; it resumes and does the 423 left.
Seconds per candidate at `--jobs 1`, environment builds included, machine load 22 to 38 on 4 CPUs: median 74.7, mean
220.8, largest 752.6. At that mean 423 candidates take about 1,560 minutes at `--jobs 1`; at the median, about 530.
The picks were not random and include two of the slowest files (test_integrals.py, and test_manual.py with its slow
tests), so the mean is probably high. One test process sampled had used 62 CPU seconds in 191 s of wall time, so
an idle machine should be about three times faster; that was not measured.

## Second machine (2026-12-27)

- The 8 validated bugs above were validated again from scratch: identical test-id hashes and environment keys in all 8.
  Seconds per bug at `--jobs 3` on 4 otherwise idle CPUs: 20.6 to 218.3.
- `e54e0df288` now validates (F2P 1, P2P 10). It needed `PYGLET_HEADLESS=1` (in the recipe) and the system packages
  `libegl1 libegl-mesa0 libglu1-mesa libgl1-mesa-dri`. Install these on any machine that grades it. Records made before
  this change carry the older `recipe_version`; only pyglet reads the variable.
- Of the four "run these first": `fe0229206b`, `6599adc727` and `64f6d2cb04` validate, so 2025 is covered.
  `22799dc7ab` is `no_fail_to_pass`: its 4 tests, run under the "ci" Hypothesis profile, pass on the parent too.
