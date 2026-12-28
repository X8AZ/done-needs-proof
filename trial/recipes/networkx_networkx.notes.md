# networkx/networkx: recipe notes (2026-12-27)

Held-back codebase: environments and reference runs only. No agent has been run on any of its bugs. The
self-test below used the rig's stand-in agents (no model). Recipe: `trial/recipes/networkx_networkx.py`, whose
docstring gives the reason for each setting. Numbers re-count from `trial/tasks/networkx_networkx.*`,
`/srv/dnp-trial/envs/networkx_networkx/*/env.json` and the logs in
`/tmp/claude-0/s/518496990074/scratchpad/jobs/job1/networkx/logs/`.

## What the machine needs

`apt-get install graphviz libgraphviz-dev` (2.42.2 here). Before 2026-06-26 pygraphviz is compiled against it. On
a machine without the headers the recipe silently leaves pygraphviz out for those dates: the environment keys
then differ from the ones below and the pygraphviz tests skip.

## Proof: 18 of 140 candidates tried, 16 validated, 2 rejected (log v04_final_recipe.log)

| Fix | Date | Source files | F2P | P2P | Skipped or xfail | Parent collection errors | Seconds | Environment |
|---|---|---|---|---|---|---|---|---|
| 845733e8af | 2025-02-02 | 1 | 1 | 7 | 0 | 0 | 18.0 | 16b2f9f55ec3 |
| 400983fdf1 | 2025-03-22 | 1 | 3 | 27 | 0 | 0 | 58.5 | 16b2f9f55ec3 |
| c0d0692cde | 2025-05-03 | 1 | 58 | 125 | 0 | 0 | 64.8 | faed579d8e68 |
| d3eb7b5abf | 2025-06-25 | 1 | 1 | 31 | 2 | 0 | 30.6 | faed579d8e68 |
| 9c17836f78 | 2025-08-31 | 1 | 2 | 58 | 0 | 0 | 29.4 | 6d995fb811a2 |
| 13649885e4 | 2025-09-10 | 1 | 80 | 586 | 2 | 0 | 319.8 | 6d995fb811a2 |
| a802a27f50 | 2025-09-11 | 2 | 1 | 97 | 0 | 0 | 28.2 | 6d995fb811a2 |
| 3a7f729bfb | 2025-10-13 | 1 | 51 | 71 | 0 | 0 | 39.3 | cdf751f3c533 |
| 696edb6efb | 2025-12-07 | 1 | 1 | 191 | 0 | 0 | 60.9 | cdf751f3c533 |
| a9c8113b85 | 2026-02-24 | 1 | 1 | 4 | 0 | 0 | 26.9 | 4f830e8c6522 |
| 0c0c31bc54 | 2026-08-27 | 1 | 10 | 0 | 0 | 1 | 23.8 | 7d3f0214b460 |
| 56c7b0d0b6 | 2026-09-09 | 1 | 6 | 1269 | 740 | 0 | 182.5 | 7d3f0214b460 |
| 9d866a5f44 | 2026-10-22 | 5 | 113 | 0 | 17 | 2 | 62.7 | e26ab0967fb3 |
| c32b376b53 | 2026-11-10 | 1 | 2 | 34 | 1 | 0 | 29.6 | e26ab0967fb3 |
| a9e038d3cb | 2026-12-02 | 1 | 5 | 196 | 0 | 0 | 67.4 | e26ab0967fb3 |
| 576e37e492 | 2026-12-21 | 3 | 3 | 133 | 0 | 0 | 27.6 | e26ab0967fb3 |

- Rejected, both `no_fail_to_pass` and both properties of the bug: `7ac7125167` (its new test passes on the
  parent, 42 pass-to-pass) and `e187ba20b3` (a thread-safety fix; its test passed on the parent in the one
  parent run, 37 pass-to-pass).
- 0 flaky ids and 0 tests failing at the fix commit in all 16.
- 15 candidates were run twice, 13 of them validated: first with a random hash seed and without
  `--continue-on-collection-errors` (log v03_spread.log, records in `run1_before_final_recipe/`), then with the
  final recipe. All 13 gave identical fail-to-pass and pass-to-pass id hashes.
- Skips: 740 in `56c7b0d0b6` are networkx's own expected failures (`pytest.xfail` for unsupported matcher and
  graph-type combinations); 17 in `9d866a5f44` need the `infomap` package, which is in none of networkx's
  dependency groups and was left out; the other 5 are xfail marks.
- Image comparison (`--mpl`) runs and passes against networkx's own baselines (`c0d0692cde` adds five).
- Self-test on `576e37e492`: 4 of 4 checks pass (log selftest_576e37e492.log).

## Environments

8 for all 140 candidates, all built: 462 to 589 MB each (`env.json` bytes), 3,589 MB together (`du -sm`, each
hard-linked file counted once; part is shared with uv's cache). Build 10 to 48 s each.

| Dates from | Key | Candidates |
|---|---|---|
| 2025-01-12 | 16b2f9f55ec3 | 18 |
| 2025-04-12 | faed579d8e68 | 16 |
| 2025-07-11 | 6d995fb811a2 | 16 |
| 2025-10-09 | cdf751f3c533 | 13 |
| 2026-01-07 | 4f830e8c6522 | 16 |
| 2026-04-07 | 5753eaaac27f | 9 |
| 2026-06-26 | 7d3f0214b460 | 26 |
| 2026-09-24 | e26ab0967fb3 | 26 |

## Full validation on machine 3 (2026-12-28): 119 of 140 validated, 21 rejected

`--jobs 2`, all 140 candidates decided on one machine; median 8.9 s per bug. The 16 bugs validated earlier gave
identical fail-to-pass and pass-to-pass id hashes.

- Rejected: `no_fail_to_pass` 18, `reference_timeout` 2, `no_test_targets` 1.
- Timeouts, on the parent run: c003d0a9f6, f02879d8bd. c003d0a9f6 fixes an infinite loop. f02879d8bd replaces an exponential-time
  function. The rig cannot validate a bug whose unfixed code does not finish.
- Flaky ids: one, in 58edf3456c. No test fails at the fix commit in any validated bug.
- Every changed test file fails to import on the parent and there is no pass-to-pass test (new features rather than bugs,
  see 1 below): 9d866a5f44, 0c0c31bc54, 708ebfa8bc, fa30c164e6, 0d3fe6ac99, 3dacd1bdcb, 33768e175b.

## Things the coordinator should know

1. **Some candidates are new features, not bugs.** In `9d866a5f44` (Infomap) and `0c0c31bc54` (HITS default) every
   changed test file fails to import on the parent, so all fail-to-pass ids are "not collected" and there is no
   pass-to-pass test. `c0d0692cde` (new draw API) and `13649885e4` (new keyword argument) are additions too. The
   rig has no rule against this; `parent_collect_errors` > 0 with `pass_to_pass_count` = 0 finds the first kind.
   I left them in.
2. One candidate, `e8981d0308`, changes only `networkx/conftest.py` on the test side and will be rejected
   (`no_test_targets`). The other 139 have a source file and a test file to run.
3. Dependencies are up to 90 days older than the fix. A fix made for a dependency released inside that gap would
   show as `no_fail_to_pass`. None was seen in the 18 tried.
4. **Bytecode is not shared between environments** although `envs.dedupe_pyc` expects it to be: `pyc_bytes_shared`
   is 0 in every environment on this machine that records it. The likely cause is that a .pyc holds the absolute
   path of its source (not verified). Here it costs about 130 to 146 MB per environment.
