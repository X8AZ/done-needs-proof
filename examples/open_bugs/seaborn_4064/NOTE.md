# seaborn #4064: facets and colours get another group's data with pandas 3.0

> **REJECTED on review, 28 December 2026: do not send this.** Two open pull requests already make exactly this change.
> [#3966](https://github.com/mwaskom/seaborn/pull/3966) (commit of 17 July) changes the call in `_base.py`, and
> [#4101](https://github.com/mwaskom/seaborn/pull/4101) (26 December, "related to #4064 and #3966") the one in
> `_core/plot.py`. Together, comments aside, they are the same code as `patch.diff`.
> [#3971](https://github.com/mwaskom/seaborn/pull/3971) fixes the first call another way. None had a review when read. A
> fourth pull request would cost the maintainer time and add only two tests.
>
> The patch itself works. A second agent re-ran the whole suite from a fresh clone, got the same outcome for every test,
> and tried 38 more cases: 26 wrong before, 0 after (`review_inputs.py`, `review_inputs.txt`). Details are in
> `result.json` under `review`.

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with seaborn==0.13.2 --with pandas==3.0.6 python check_patch.py

It runs the report's example on seaborn 0.13.2, then on a copy with `patch.diff` applied. The default branch gives the
same results. In this data A2 and B2 always go with Y=2:

| Plot | Facet or line | Before | After |
|---|---|---|---|
| `displot(col="X2")` | B2 | Y=2 | Y=2 |
| `displot(col="X2", hue="X1")`, the report | B2 | **Y=1** | Y=2 |
| `displot(col="X2", row="X1")` | A2, B2 | **Y=1** | Y=2 |
| `objects.Plot(color="X1", linestyle="X2")` | A2 | **Y=1** | Y=2 |

**The cause is in pandas, and pandas 3.1.0 no longer has it.** Upgrading pandas also cures the report. The patch is for
people on pandas 3.0.0 to 3.0.6, which seaborn supports (`pandas>=2.2`) and where the wrong plot comes without a warning.

It is easy to hit. Add `other_inputs.py` to the command above to draw 21 plots of seaborn's own `tips` data: with pandas
3.0.6, 11 are wrong before, including `displot(tips, x="total_bill", col="time", hue="sex")`, and none after. "Wrong"
means different from the same plot with the categories given as strings.

**The project's own tests** (commit `c1cb28783585`, Linux):

| | Before | After |
|---|---|---|
| all of `tests/`, pandas 3.0.6 | 2364 passed, 0 failed, 13 skipped, 6 expected failures | 2366 passed, the rest the same |
| nearest tests, pandas 3.1.2 | 1122 passed, 0 failed, 2 skipped, 6 expected failures | 1124 passed, the rest the same |
| nearest tests, oldest supported versions (pandas 2.2.2) | 1122 passed, 0 failed, 2 skipped, 6 expected failures | 1124 passed, the rest the same |

No test changed outcome; the two extra passes are the new tests. `python compare.py` recounts this from the outcome of
every test. "Nearest" is `test_base.py`, `test_distributions.py`, `test_relational.py` and `_core/`.

## Cause and fix

In pandas 3.0, `df.groupby([a, b], sort=False, observed=False).get_group(key)` can return the rows of a different group
when `a` or `b` is categorical and its category order is not the order of first appearance. `pandas_only.py` shows it
without seaborn: 226 of 460 groups are wrong on each release from 3.0.0 to 3.0.6, and none on the seven earlier and
later releases tried (`pandas_only.txt`). With `observed=True` none is wrong on any of them.

seaborn makes this call in two places: `VectorPlotter.iter_data`, and the matching loop of the objects interface in
`_core/plot.py`. Both go through the levels themselves and already handle a combination with no data, so they do not
need pandas to list the unobserved ones. The patch changes `observed=False` to `observed=True` in both, with a comment,
and adds one test for each: 36 lines added, 2 removed.

## What to know before merging

- **Your CI would not notice if this fix were undone.** It installs the newest pandas, now 3.1, and the oldest, not 3.0.
  The new tests fail without the fix only on pandas 3.0.
- The alternative is to exclude pandas 3.0 in `pyproject.toml`. That needs no code, but forces an upgrade on users.
- `GroupBy.agg` and `GroupBy.apply` in `_core/groupby.py` also use `observed=False`. They do not call `get_group`, gave
  the right sums on 60 random tables with pandas 3.0.6 (`unchanged_calls.py`), and are unchanged.

## What this does not show

- The reporter's pandas version. We worked from a summary of the issue, which gives only seaborn 0.13.2. That it was 3.0
  is our inference: the reported plot appears there and on no other version we tried.
- Anything on Windows or macOS. The type check (`ty`) and the documentation build were not run. `ruff` at the project's
  pinned version reports nothing.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the tests and this note. Nothing has been sent to the project.

`.github/CONTRIBUTING.md` says nothing about AI-written code or about how to submit a fix. The README asks for `make test`
and `make lint` to be run; we ran the same tools directly. Another user offered on the issue to work on it.
