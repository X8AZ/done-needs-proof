# arviz-devs/arviz: recipe notes (2026-12-27)

Recipe: `trial/recipes/arviz_devs_arviz.py`. The numbers re-count from `trial/tasks/arviz_devs_arviz.tasks.jsonl`,
`.rejected.jsonl` and `.testids.jsonl.gz`.

**Result (2026-12-28): 9 of 9 candidates tried, 8 validated, 1 rejected.** 0 flaky. Median 101 s per validated bug at
`--jobs 1` beside other validations; the two plotting bugs took 682 and 1,085 s. All nine were run on one machine with
the committed recipe. The four bugs validated earlier on another machine gave identical test ids and environment keys.

- Rejected: a288d50634 ("pylint 4.x related fixes"), `no_fail_to_pass`: its 35 changed tests already pass on the parent.
- 6470f96972 was first rejected because of the environment. With its three sibling packages pinned to their last
  commit before the fix (`_pin_git`) it validates (1 fail-to-pass, 5 pass-to-pass).
- `python -m trial.selftest --task arviz-devs__arviz-0b65760f1a`: 4 of 4 checks pass.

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
uv's cache; each environment has only 0.5 to 1.2 MB of its own, so deleting one frees almost nothing. All nine
are kept on the validating machine.

6470f96972 needs a clone of three sibling repositories from github.com on the rig's side. Its pins hold local
file paths, so its environment key will differ between machines with different scratch folders.
