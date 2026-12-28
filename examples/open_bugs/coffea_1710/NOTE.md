# coffea #1710: `ignore_missing=True` applies the last formula instead of 1

An AI (Claude) wrote this patch, its test and this note. A second AI agent re-ran the checks below and tried to
break the patch. No person has reviewed it yet, and nothing has been sent.

## Check it in two minutes

At commit `e9946b81`, in the root of the checkout, with coffea installed in editable mode with its `dask`,
`dask-awkward` and `graphed` extras (without `graphed`, two existing tests skip):

```
python reproduce.py                             # exit 1, 8 WRONG lines
git apply patch.diff
python reproduce.py                             # exit 0, no WRONG lines
python -m pytest tests/test_lookup_tools.py -k ignore_missing    # 2 passed; without the fix, both fail
```

| With `ignore_missing=True` | Before | After |
|---|---|---|
| The issue's example | `[2.0, 9.5]` | `[2.0, 1.0]` |
| `up_correlated` for a light, a c and a b jet, from `tests/samples/testBTagSF.btag.csv` | 1.152, 1.152, 1.152 | 1.152, 1, 1 |

| Tests, same machine and environment | Before | After |
|---|---|---|
| `tests/test_lookup_tools.py` and `tests/test_btag.py` | 23 passed | 25 passed |
| Seven other test files | 84 passed | 84 passed |

Nothing failed or was skipped in either run. Compared by test id, no outcome changed; the 2 extra passes are the new
test. `outcomes.json` lists every test id, and `result.json` has the exact commands.

## What was wrong

Bins without a correction are marked -1. With `ignore_missing=True` the code did not raise for them, but it went on and
used -1 as an index, which picks the last formula in the list. The patch skips those bins, so they keep the 1 that the
output starts with. The docstring of `BTagScaleFactor.eval` promises this: values with no correction "will return 1.".

The source change is 4 lines added and 2 removed, in `dense_mapped_lookup.py`. Without `ignore_missing`, a missing bin
still raises the same `ValueError`.

`review_inputs.py` holds 19 more inputs from the second agent: dask, graphed, float32, integer, empty and out-of-range
arrays, and tables from the project's four b-tag sample files, compared with a separate row-by-row reading of the csv.
17 were wrong before; none are now.

## Worth knowing

- **It can change results.** `BTagScaleFactor` is the only code in `src/` that uses this lookup. In the b-tag file above,
  the four `correlated` and `uncorrelated` shifts exist for light jets only, and c and b jets were given the light-jet
  numbers. Anyone who passed `ignore_missing=True` in such a case will see different values.
- **The reshaping tables are affected too.** Their shifts often leave out a flavor (`up_jes` has no c rows, `up_cferr1`
  only c rows), so jets of the missing flavor were given another flavor's formula.
- **1 is not "no shift".** In that file the central factor for these b and c jets is 0.951 (`reproduce.py` prints it), so a shift of 1
  differs from the central value. The docstring says 1, so the patch gives 1 and leaves that choice alone.

## What this does not show

- The whole test suite was not run: in an earlier job here it had reached 8% after 9 minutes. Six tests marked
  `dask_client` or `network` were left out of the seven files.
- For the large reshaping tables only up to four shifts each were compared, not all of them.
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
