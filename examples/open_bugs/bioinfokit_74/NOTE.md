# bioinfokit #74: the paired t-test counts incomplete pairs

**Check it in two minutes** (needs `uv` and `git`; downloads the released bioinfokit 2.1.4):

    uv run --no-project --python 3.12 --with bioinfokit==2.1.4 python check_patch.py

It runs `reproduce.py` on 2.1.4 as released, then on a copy with `patch.diff` applied, and compares with SciPy's
`ttest_rel(..., nan_policy="omit")`:

| Data | | Before | After | SciPy |
|---|---|---|---|---|
| the report: 12 rows, 6 complete pairs | df | 11 | 5 | 5 |
| | 95% interval | 0.0078 to 0.9922 | -0.0748 to 1.0748 | -0.0748 to 1.0748 |
| 12 rows, 9 complete pairs, gaps in both columns | df | 11 | 8 | 8 |
| | 95% interval | -0.5270 to 1.1936 | -0.5680 to 1.2347 | -0.5680 to 1.2347 |
| the report without the incomplete rows | df | 5 | 5 | 5 |
| | 95% interval | -0.0748 to 1.0748 | -0.0748 to 1.0748 | -0.0748 to 1.0748 |

t and p were already right. On the report's data p is 0.0756, yet the old interval left out zero.

## Cause and fix

One line in `stat.ttest`, `test_type=3`. The sample size and df came from the length of the differences with the missing
ones still in. The patch drops them first, as the one-sample test a few lines above already does:

    -            a_val = df['diff_betw_res'].to_numpy()
    +            a_val = df['diff_betw_res'].dropna().to_numpy()

It also adds one test, `test_ttest_paired_missing`: data with gaps must print the same table as its complete pairs. It
fails without the fix and passes with it.

## The project's own tests

The project has one test file with 4 tests. **None of them covers the t-test, so they say little about this patch.**
They download data, and our machine blocks `reneshbedre.github.io`. So we ran them twice (commit `d7df2c9c10cd`, Python
3.12, Linux):

| | Before | After |
|---|---|---|
| as they are | 0 passed, 4 failed (download blocked) | 1 passed (the new test), the same 4 failed |
| with the table for three of them served from a local copy | 3 passed, 1 failed | 4 passed, the same 1 failed |

The one left, `test_genfam`, was never graded: we did not fetch its data. Please run it on your side. No existing test
changed outcome. `python compare.py` recounts this.

## What to know before merging

- "Sample size" in the printed table changes too: it is now the number of complete pairs.
- With only one complete pair, or none, the results are NaN as before, but df now shows 0 or -1 instead of rows minus one.
- We compared 13 shapes of data before and after (`other_inputs_before.txt`, `other_inputs_after.txt`). The 6 without
  gaps did not change.
- `ztest` with `test_type=1` has a related fault, already reported as issue #73 and **not fixed here**: a gap in a column
  the test does not use lowers the sample size, which changes Z, p and the interval.
- `VERSIONLOG.md` is not touched, because its entries belong to a release.

## What this does not show

- One platform and one Python version.
- The patch was written from a summary of the issue. The reviewer below then read the issue page through a page-reading
  model: the report suggests the same remedy, using the differences without gaps for the whole table.
- No person has reviewed this.

## Second review

A second AI agent, which did not write the patch, repeated the runs above in a fresh clone and environment and got the
same outcomes. It then tried 20 more inputs and 1000 random frames (`review_inputs.py`, `review_inputs_before.txt`,
`review_inputs_after.txt`). The random frames' size, df, t, p and interval differed from SciPy's in 936 before the patch and
in none after. In the 20, the mean, t and p in `.result` never changed. It found no fault in the patch, and no pull
request for this issue on 28 December 2026.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no contribution guide and no rule on AI-written patches in the repository (MIT licence). The last commit is
from May 2024, so there may be no reply.
