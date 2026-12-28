# spatialdata #1227: exclusive joins crash in `match_sdata_to_table` and `filter_by_table_query`

**Check it in two minutes** (needs `uv` and `git`; took 36 s here with most packages already cached):

    uv run --no-project --python 3.13 --with 'spatialdata @ git+https://github.com/scverse/spatialdata@924a186c6e07293dbd38644b86c02a8c01b0713a' --with numpy==2.5.5 --with pandas==3.1.2 --with anndata==0.14.0 python -W ignore check_patch.py

It runs `reproduce.py` on `main` (`924a186c6e07`), then on a copy with `patch.diff` applied. In the report's data,
shape 0 has a table row, shape 1 has none, and table row 5 has no shape:

| `how` | Before | After |
|---|---|---|
| `left_exclusive` | `ValueError: No rows of the table match the elements ['shp'].` | shape 1, no table |
| `right_exclusive` | `TypeError: Unsupported type <class 'NoneType'>` | table row 5, no shapes |

Both functions give the same result. The script also tries two elements, one of them fully matched. There
`right_exclusive` raised a different error (`Regions in the AnnData object and region do not match`), fixed too.

**The project's own tests** (everything except `tests/dataloader`, which needs `torch`):

| | Passed | Failed | Skipped | Expected failures |
|---|---|---|---|---|
| Before | 1458 | 0 | 9 | 8 |
| After | 1462 | 0 | 9 | 8 |

No test changed outcome. The four extra passes are the new test's four cases, which all fail without the fix.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

All in `match_sdata_to_table`, which `filter_by_table_query` calls:

- An exclusive join returns `None` for the side it excludes, as `join_spatialelement_table` documents. The function took a
  missing table to mean "nothing matched" and raised. It now returns the elements alone for exclusive joins.
- It passed elements that were `None` on to `init_from_elements`. They are now left out.
- It labelled the joined table with the regions from before the join. It now uses the regions still in the table.

Seven lines added and two removed, docstring included, plus one test.

## For the maintainers to decide

- **Support or refuse.** The report would also accept a clear `ValueError` and dropping the two options. This patch supports
  them, because both signatures list them and `join_spatialelement_table` already computes them.
- **Nothing left over.** If every row matches, an exclusive join now returns an empty `SpatialData`. Before, it raised "No
  rows of the table match", which was untrue. You may prefer an error with a correct message.
- **`left` changes too, in one case.** If one element has no matching table row, `how="left"` used to raise the "Regions"
  error. It now returns the elements and the matching rows; if no row matches at all, a table with 0 rows. That
  follows from the third change above, and fits the documented rule "a table with 0 rows is returned".
- **`element_names` hides the leftover rows.** `filter_by_table_query(..., element_names=["b"], how="right_exclusive")`
  returns an empty result even when table rows for `b` have no shape. With the default `filter_tables=True`,
  `SpatialData.subset` drops those rows before the join (`how="right"` loses them the same way, with or without this
  patch). Before, this call raised. `filter_tables=False`, plus a query that keeps only `b`'s rows, returns them. Not
  changed here, because it is `subset`'s behaviour.
- **Labels are not filtered by `left_exclusive`.** They come back whole, with the existing "not supported" warning.

## What this does not show

- `inner` and `right` still raise when an element ends up with no rows (`Column geometry is empty`). That is a separate
  problem, not fixed here. `other_inputs.txt` lists all five joins on six inputs, before and after.
- One Python version on one platform (3.13, Linux), with the newest dependencies, not the oldest supported ones.
- The 9 skipped tests are not passes; `result.json` names them.
- The issue was read only as a page-reading model's summary, not word for word. The report was itself written by an AI
  agent and says no person had checked it.
- A query that matches no table row at all still raises an unhelpful `AssertionError` for all five joins, as before.
- No person has reviewed this patch. A second AI agent re-ran the tests both ways with the same result and tried 15 more
  checks (`review_inputs.py`): all fail before and pass after. On 28 December 2026 it found no pull request for this
  issue, judging by titles and searches. Search again before sending.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

spatialdata's contributing guide and `AGENTS.md` have no rule on AI-written patches. spatialdata is a scverse project, and
[scverse's AI policy](https://github.com/scverse/scverse.github.io/blob/main/content/about/ai_policy/_index.md) welcomes
AI-assisted code but says "a human must review it", and asks contributors to "clearly mark which parts of your PR comments
are just speculation or AI output". The guide asks for tests with every added function and for the
pre-commit checks: `ruff` (0.16.9, the project pins 0.17.6) reports nothing on the two files; the other hooks were not run.
