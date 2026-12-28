# arviz-devs/arviz: recipe notes (2026-12-27)

Recipe: `trial/recipes/arviz_devs_arviz.py`. The numbers re-count from `trial/tasks/arviz_devs_arviz.tasks.jsonl`,
`.rejected.jsonl` and `.testids.jsonl.gz`.

**Status: not finished.** Work stopped at 6 decided candidates of 9 because arviz was handed to an extra cloud
machine (m5, branch `claude/trial-m5`). One of the six decisions is stale and must be re-run (next section).
Nothing was validated after the handover.

## Re-run this one: 6470f96972

It was rejected at 19:01 UTC with `fix_run_collection_error` (`cannot import name 'ecdf_pit' from
'arviz_stats.ecdf_utils'`). That was a fault of the environment, not a property of the bug. At that commit
(2026-02-04) arviz asks for arviz-base, arviz-plots and arviz-stats as bare git URLs, so the first recipe
installed today's main branches. The recipe was changed at 19:20 to pin each to its last commit before the fix
date (`_pin_git`). The new pins resolve, but **no environment was built from them and no test was run**, so the
repair is unproven. `validate.py` counts the bug as decided and skips it unless `--retry` is given.

## Proof so far: 4 validated, 2 rejected, 3 not decided

| Task | Fix date | Source files | Result | F2P | P2P | Flaky | Skipped | Seconds | Environment |
|---|---|---|---|---|---|---|---|---|---|
| 27b2052edb | 2025-02-02 | 1 | not started | | | | | | |
| 1b0b9cb050 | 2025-04-28 | 1 | not started | | | | | | |
| 2e4cfcfe6c | 2025-05-27 | 4 | interrupted | | | | | | f9d192634eb5 |
| 01c8b94543 | 2025-08-25 | 1 | validated | 1 | 24 | 0 | 1 | 619.3 | e1bbc3fb6060 |
| a288d50634 | 2025-10-16 | 2 | rejected, `no_fail_to_pass` | 0 | 35 | 0 | 12 | 221.6 | ac7baaf0cb5f |
| 1929eacabf | 2026-01-05 | 1 | validated | 2 | 4 | 0 | 0 | 28.4 | d2f5c52779e9 |
| 6470f96972 | 2026-02-04 | 1 | rejected, stale (above) | | | | | 35.1 | 935937cd6aa4 |
| 1ba9c795a2 | 2026-03-26 | 1 | validated | 2 | 7 | 0 | 0 | 24.3 | d096f14b53f1 |
| 0b65760f1a | 2026-10-10 | 1 | validated | 3 | 12 | 0 | 0 | 55.4 | 4f1e53bfe1ec |

- a288d50634 ("pylint 4.x related fixes") is a property of the bug: its changed tests already pass on the parent.
- All four validated bugs change one source file. No multi-file bug has been validated.
- The four were validated with recipe version 2665e8bd05f9; the committed recipe is ac26615bbd8d. The four have
  no git requirements, which is what the later change is about, but they were not re-run with it.
- 2e4cfcfe6c finished one parent run and one of its two fix runs before the machine stopped. Those two agree on
  4 tests that fail before and pass after (`test_plot_lm[True-lines-2d]` and `[True-hdi-2d]`, in bokeh and in
  matplotlib). This is a sign, not a validation: the second fix run is missing.
- Seconds are whole-candidate wall time at `--jobs 1` on a busy shared machine (load 25 to 30).

## Skips and tests that cannot pass here

- 01c8b94543: the one "skipped" id is an xfail test (`test_mcmc_inferred_dims_univariate`).
- a288d50634: 12 skips, "Numba only used in optimized method".
- 2e4cfcfe6c: 15 of its 1,002 tests (`test_plot_separation`, `test_plot_trace_legend`,
  `test_plot_ppc_transposed`) download example data and fail in the sandbox, which has no network. They failed
  the same way in both runs. Two attempts to fetch the files (`rugby.nc`, `classification10d.nc`) for the
  recipe got a 404; no data is installed. 27b2052edb changes the same matplotlib test file, so expect the same.
- Left out on purpose: torch, pyro-ppl, pystan, cmdstanpy, emcee (size, or a Stan toolchain).

## Environments

One per bug, so up to 9: the fix dates are far apart and no two share pins. By `env.json`: 311 to 320 MB for the
2026 commits, 1,107 to 1,169 MB for the 2025 ones (numba, jax, numpyro, bokeh). The files are hard links into
uv's cache; each environment has only 0.5 to 1.2 MB of its own, so deleting one frees almost nothing. The four
behind validated bugs are kept; the other three were deleted.

6470f96972 needs a clone of three sibling repositories from github.com on the rig's side. Its pins hold local
file paths, so its environment key will differ between machines with different scratch folders.

## Full validation (not started)

```
python -m trial.validate arviz --jobs 1 --retry fix_run_collection_error
```

This does the 3 undecided bugs and the stale one. Estimate: about 50 minutes at the load above, mostly
2e4cfcfe6c (its first parent run took 11 minutes and its first fix run 6) and the numpyro bug 1b0b9cb050. All 9 from nothing: about 65 minutes. Not measured on a quiet machine.
`python -m trial.selftest --task <id>` has not been run for any arviz bug.
