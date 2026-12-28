# squidpy #1400: `gr.ripley` modes F and G find structure in random points

**Check it in two minutes** (needs `uv` and `git`; took 2 min 15 s here, installing included):

    uv run --no-project --python 3.13 --with 'squidpy @ git+https://github.com/scverse/squidpy@9a25c6687c19be800b69658afa3a03de4423b234' --with numpy==2.5.5 --with scipy==1.18.1 --with scikit-learn==1.10.0 python -W ignore check_patch.py

It runs the report's example (2000 random points) on `main` (`9a25c6687c19`), then on a copy with `patch.diff` applied.
Random points should fall inside the range of the simulations. At distance 1, and over all 7 bins:

| Mode, `n_neigh=2` (the default) | Observed | Simulated before | Simulated after | Bins outside before | after |
|---|---|---|---|---|---|
| F | 0.150 | 0.228 to 0.295 | 0.131 to 0.171 | 5 | 0 |
| G | 0.165 | 0.241 to 0.287 | 0.138 to 0.167 | 4 | 0 |

With `n_neigh=1` nothing changes.

**The project's own tests** (graph, utils, validators and every file that mentions `ripley`; not the whole suite):

| | Passed | Failed | Errors | Expected failures |
|---|---|---|---|---|
| Before | 620 | 0 | 5 | 1 |
| After | 624 | 0 | 5 | 1 |

No test changed outcome. The four extra passes are the new test, whose two `n_neigh=2` cases fail without the fix. The 5
errors are tests that download data, which this machine blocks. `python compare.py` recounts this from `outcomes.json`.
The existing `ripley` tests check shapes and seeds, not values, so they could not have caught this bug.

## Cause and fix

The observed curve used the distances to the `n_neigh` nearest neighbours. The simulated curves always used one
neighbour. The patch makes the simulations use `n_neigh` too: two lines in `src/squidpy/gr/_ripley.py`, plus one test.

A wider check (`calibration.py`, output in `calibration.txt`): 40 datasets of 200 points per cluster, 5 bins each. The
range of 99 simulations should miss about 4 of 200 bins by chance.

| Bins outside, `n_neigh=2` | Before | After |
|---|---|---|
| F, random points | 128 of 200 | 1 of 200 |
| G, random points | 141 of 200 | 12 of 200 |
| F, clumped points | 141 of 200 | 115 of 200 |
| G, clumped points | 137 of 200 | 109 of 200 |

So real clumping is still found. G stays above 4 with `n_neigh=1` as well (14 of 200, before and after). A likely reason,
not tested: the observed G is measured from the other clusters' points only, the simulated G from all points.

## For the maintainers to decide

- **The default.** With `n_neigh=2` the curve pools first and second neighbours, so it is still not the textbook F. The
  report compares it with the closed form: 0.266 at distance 1, against 0.150 with `n_neigh=2` and 0.254 with
  `n_neigh=1`. This patch does not change that. Making the default 1 would, but it changes every user's observed curves.
- **A second cause of the same symptom, not fixed here.** `n_observations` (default 1000) sets how many points each
  simulation has, whatever the cluster's size. If the two differ, random points still look structured: with 200 points
  and `n_observations=400`, 151 of 200 bins were outside, before and after, even with `n_neigh=1`. The report's example
  avoids this by setting `n_observations` to the cluster's size.
- **Stored results change.** With `n_neigh` above 1, the simulated curves and p-values for F and G will differ from
  earlier versions. Observed curves, and mode L, do not change.

## What this does not show

- One Python version on one platform (3.13, Linux). The image, experimental, reading, tools, datasets and other plotting
  tests were not run, nor was `tests/utils/test_parallelize.py`, where an earlier baseline ran out of time.
- `calibration.py` covers one cluster size, one kind of clumping and `n_neigh` 1 and 2.
- The issue was read only as a page-reading model's summary, not word for word.
- No second reviewer, AI or human, has checked this patch.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

[scverse's AI policy](https://github.com/scverse/scverse.github.io/blob/main/content/about/ai_policy/_index.md) welcomes
AI-assisted code but says "a human must review it", that the sender is responsible for it, and that AI-written or
speculative parts of the pull request text must be clearly marked. It asks for short code and accurate descriptions.
The pull request template asks for a description (shown in the docs), how it was tested, and the issue it closes.
`ruff`, at the project's pinned version, reports nothing on the two files.
