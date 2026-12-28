# pycanon #139: wrong privacy levels when the table's row index is not 0, 1, 2, ...

**Check it in two minutes** (needs `uv` and `git`; downloads pycanon 1.3.7, whose code is the same as `main` at
`06717120b805`):

    uv run --no-project --python 3.12 --with pycanon==1.3.7 python check_patch.py

It runs the report's table on 1.3.7 as released, then on a copy with `patch.diff` applied. The table has 24 rows sorted
by age and zip. Each of its four groups holds a single disease, so there is no diversity at all and the right answers can
be worked out by hand:

| | Before | After | Right answer |
|---|---|---|---|
| `l_diversity` | **4** | 1 | 1 |
| `entropy_l_diversity` | **3** | 1 | 1 |
| `recursive_c_l_diversity` | **(1, 4)** | (nan, 1) | (nan, 1) |
| `alpha_k_anonymity` | **(0.3333, 6)** | (1, 6) | (1, 6) |
| `basic_beta_likeness` | **0.3333** | 3 | 3 |
| `enhanced_beta_likeness` | **0.3333** | 1.3863 | 1.3863 * |
| `delta_disclosure` | **0.4055** | 1.3863 | 1.3863 * |
| `t_closeness` | **0.1667** | 0.75 | 0.75 |
| `classification_metric` | **0.3333** | 0 | 0 |

\* With the formula pycanon uses now. The open issues #140 and #141 say both should be infinite on a table like this.
This patch only makes the functions read the right rows; it takes no side on those issues, nor on #142 and #143.

Every wrong privacy level here makes the table look safer than it is.

**The project's own tests** (the whole suite, `pytest`, Python 3.12, the versions pinned in `pyproject.toml`, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 58 | 0 | 0 |
| After | 77 | 0 | 0 |

No test changed outcome. The 19 extra passes are the new tests; 17 of them fail without the fix, and the other 2 are
`k_anonymity`, which was never wrong. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

As the report says: `get_equiv_class` returns the index labels of each group, and its callers pass them to `.iloc`, which
wants row positions. The two are the same only on a default index. After sorting, filtering or joining tables, each group
is judged on other rows, or `.iloc` raises `IndexError`.

The patch adds one line, `data = data.reset_index(drop=True)`, to each of the 10 functions that select rows this way. It
adds two tests: one runs every function in `pycanon.anonymity` on a shuffled index, the other `classification_metric`.

## What to know before merging

- **The report suggests `.loc` instead.** It keeps `get_equiv_class` as it is, like this patch, and changes the 14 places
  that use `.iloc`; this patch covers the same 14. But `.loc` still goes wrong when labels repeat, which the report itself
  warns about (e.g. after `pd.concat`). With one label on every row, 6 of 18 answers were right with `.loc` and 18 of 18
  with this patch. `review_inputs.py` shows it in under a minute; run it with the first command, in place of
  `check_patch.py`.
- **A shorter fix would change anjana's results.** Changing `get_equiv_class` to return positions takes 2 lines
  (`shorter_fix.diff`). But anjana 1.2.4 passes its result to `DataFrame.drop`, which needs labels. With that fix
  anjana's `k_anonymity` gave a different answer on a shuffled table: it blanked the whole `age` column where it now only
  drops 3 of 60 rows. To see it: `uv run --no-project --python 3.12 --with anjana==1.2.4 python anjana_check.py`. So
  `get_equiv_class` stays as it is.
- **Results on a default index do not change.** On other indexes they do, so numbers computed earlier from sorted or
  filtered tables may have been wrong. Tables read from a CSV file and used as they are were fine.
- **Other inputs.** Add `other_inputs.py` to the end of the first command (3 minutes here). It tries seven kinds of index (shuffled,
  filtered, repeated labels, text, dates and so on) on random tables, against a second implementation. On the six that are
  not the default, 523 of 2,320 answers were wrong and 1,560 calls failed; after the patch, none. It also sorts your
  `adult_anonymized_3.csv` by `salary-class`: `delta_disclosure` went from 2.92 to 1.25 before the patch, and stays at 2.92
  after.
- **Cost.** Each call now copies the table once.
- **Seen, not fixed.** `recursive_c_l_diversity(..., gen=False)` can raise `OverflowError`, on any index. And anjana 1.2.4
  passes the same labels to `.iloc` in three places of its own.

## What this does not show

- One platform and one Python version (3.12); the CI also runs 3.10 and 3.11.
- `other_inputs.py` checks `entropy_l_diversity`, `recursive_c_l_diversity` and `gen=False` only against their own answers
  on a default index, not against a second implementation.
- We read the issue through a page-reading model, not word for word. The report's suggested fix was read only after the
  patch was written.
- A second AI agent, which did not write the patch, re-ran the tests and tried 15 more inputs (`review` in `result.json`).
  No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the tests and this note, and did the second check. Nothing has been sent
to the project.

The repository has no contribution guide and says nothing about AI-written patches. Its CI runs `black` and `flake8` on
`pycanon/`, `bandit`, and the tests. `black` 26.12.0 and `flake8` 7.5.0 (without the project's plugins) report nothing,
nor does `bandit` 1.8.6 with the options in `tox.ini`. `mypy` was not run. The changelog is made by
release-please from commit messages, so a commit would start with `fix:`.
