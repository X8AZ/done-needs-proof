# coffea #1711: weighted `yieldhist()` stores the wrong variance

An AI (Claude) wrote this patch, its test and this note. No person has reviewed it yet, and nothing has been sent.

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
| Eight other test files | 56 passed | 56 passed |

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

## Worth knowing

- **`weighted=True` without weights now raises.** `selection.cutflow("a").yieldhist(weighted=True)` used to return 1 in
  every bin. It now gives an `AttributeError`, as it already did with a categorical axis.
- **Weights added after `cutflow()`.** The yields are fixed when `cutflow()` or `nminusone()` is called, but the new
  variances use the weights as they are when `yieldhist()` is called. If a weight is added in between, the two do not
  match. Avoiding this would mean storing the squared sums in `cutflow()` and `nminusone()`, a larger change.
- **It takes longer.** For 1,000,000 events and 10 cuts, `yieldhist()` went from under 0.01 s to 0.09 s in one run;
  `cutflow()` itself takes about 0.16 s.

`side_cases.py` shows all three.

## What this does not show

- The whole test suite was not run. `tests/test_jetmet_tools.py` was tried but needs `pyinstrument`, which was not
  installed.
- The 32 skipped tests are not passes. The project skips them as repeats of other cases.
- The dask path was not changed, and its variances were not checked here.
- Only Python 3.12 on Linux was used.
- The issue was read as a summary, not in the reporter's own words. That summary says the reporter offered to send a
  fix, so check the issue before sending this one.

## What the project asks of a patch

`CONTRIBUTING.md` asks for a pull request that describes the problem and names the issue, with `pre-commit run
--all-files` and `pytest` run first. Of the pre-commit hooks only ruff was run, at the project's pinned version (0.17.6);
it passes on both changed files. No policy on AI-written patches was found in the repository.

`claims.json` holds four claims for this project's `done_check.py`; all four passed. To run them, copy it and
`reproduce.py` into the root of the patched checkout and commit there. Do not add `--committed`: that grades a copy,
while an editable install still loads the original folder.
