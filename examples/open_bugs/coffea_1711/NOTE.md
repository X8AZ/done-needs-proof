# coffea #1711: weighted `yieldhist()` stores the wrong variance

An AI (Claude) wrote this patch, its test and this note. A second AI agent re-ran the checks below and tried to
break the patch. No person has reviewed it yet, and nothing has been sent.

## Check it in two minutes

At commit `e9946b81`, with coffea installed in editable mode with its `dask` and `dask-awkward` extras:

```
python reproduce.py                             # exit 1, 30 WRONG lines, all of them variances
git apply patch.diff
python reproduce.py                             # exit 0, no WRONG lines
python -m pytest tests/test_analysis_tools.py -k yieldhist_variances    # 4 passed; without the fix, all 4 fail
```

The issue's example, 100 events of weight 1 that all pass the cut:

| Variance in each bin | Before | After |
|---|---|---|
| `cutflow(...).yieldhist()`, both histograms | 10000 | 100 |
| `nminusone(...).yieldhist()` | 10000 | 100 |

| Tests, same machine and environment | Before | After |
|---|---|---|
| `tests/test_analysis_tools.py` | 108 passed, 32 skipped | 112 passed, 32 skipped |
| Nine other test files | 91 passed | 91 passed |

Nothing failed in either run. Compared by test id, no outcome changed; the 4 extra passes are the new test.
`outcomes.json` lists every test id, and `result.json` has the exact commands.

## What was wrong

When the arrays are in memory and no categorical axis is given, `yieldhist()` fills each bin once, with the yield already
summed. The histogram adds the square of every fill weight to the variance, so it stored (sum w)^2.

The patch leaves that fill alone and then sets the variances to the sum of the squared event weights, with the same mask,
weight modifier and scale. The yields do not change.

`reproduce.py` also checks 1000 random events, some with negative weights, with and without a common mask, a weight
modifier and a scale. The expected numbers are worked out from the event arrays. One case is also compared with coffea's
own fill for a categorical axis, which goes event by event and was already right.

`review_inputs.py` holds 19 more inputs from the second agent, among them empty cuts, NaN, masked and int8 weights, `Down`
modifiers and two chunks added together. 14 were wrong before; none are now.

## Worth knowing

- **`weighted=True` without weights now raises.** `selection.cutflow("a").yieldhist(weighted=True)` used to return 1 in
  every bin. It now gives an `AttributeError`, as it already did with a categorical axis; with a scale it already
  raised too.
- **Weights added after `cutflow()`.** The yields are fixed when `cutflow()` or `nminusone()` is called, but the new
  variances use the weights as they are when `yieldhist()` is called. If a weight is added in between, the two do not
  match. The categorical path already reads the weights that late, for yields and variances alike. Avoiding this would
  mean storing the squared sums in `cutflow()` and `nminusone()`, a larger change.
- **It takes longer.** For 1,000,000 events and 10 cuts, `yieldhist()` went from under 0.01 s to 0.09 s in one run;
  `cutflow()` itself takes about 0.16 s.

`side_cases.py` shows all three.

## What this does not show

- The whole test suite was not run, and 6 tests marked `dask_client` or `network` were left out of the nine files.
- The 32 skipped tests are not passes. The project skips them as repeats of other cases.
- The dask path was not changed. Its variances were right in the one case checked, which is in `review_inputs.py`.
- Only Python 3.12 on Linux was used.
- The issue was read as a summary, not in the reporter's own words. That summary says the reporter offered to send a
  fix. No pull request was open when it was screened on 28 December 2026; check again before sending this one.

## What the project asks of a patch

`CONTRIBUTING.md` asks for a pull request that describes the problem and names the issue, with `pre-commit run
--all-files` and `pytest` run first. Of the pre-commit hooks only ruff (0.17.6) and codespell (2.4.3) were run, at
the project's pinned versions; both pass on the two changed files. No policy on AI-written patches was found in the
repository.

`claims.json` holds five claims for this project's `done_check.py`; all five passed. To run them, copy it,
`reproduce.py` and `review_inputs.py` into the root of the patched checkout and commit there. Do not add `--committed`:
that grades a copy, while an editable install still loads the original folder.
