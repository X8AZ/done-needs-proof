# anndata #2363: a record array with an all-NaN field cannot be written

**Check it in two minutes** (needs `uv` and `git`; took 32 s here, with most packages already downloaded):

    uv run --quiet --no-project --python 3.13 --with 'anndata @ git+https://github.com/scverse/anndata@6a610ff24394ced8cb18bdc06afe27bab75afc89' --with numpy==2.5.5 --with pandas==3.1.2 --with h5py==3.16.0 --with zarr==3.5.0 --with scanpy==1.13.1 python -W ignore check_patch.py

It runs the report's example on `main` (`6a610ff24394`), then on a copy with `patch.diff` applied. In that example no
gene passes scanpy's filter, so both fields of `names` hold only NaN.

| Writing the report's data | Before | After |
|---|---|---|
| h5ad | `TypeError: Can't implicitly convert non-string objects to strings` | written; read back all NaN |
| zarr | `AttributeError: 'float' object has no attribute 'encode'` | written; read back all NaN |

**What it does not fix.** A field that mixes NaN and strings still fails, with the same errors, and one such field stops
the whole write. scanpy's filter gives one for every group in which some genes pass and some do not. So for scanpy users
the patch helps only when no group is mixed, as in the report, where nothing passed. A filter that keeps a few genes
still gives a result that cannot be written.

**Ask in the issue before sending this.** Our screening of the issue found that the maintainers have not settled what
should happen, and nobody who worked on the patch has read that discussion.

**The project's own tests** (`tests/` and the doctests in `src/anndata`, without four slow parts named under "What this
does not show"):

| | Passed | Failed | Skipped | Expected failures |
|---|---|---|---|---|
| Before | 4222 | 4 | 811 | 14 |
| After | 4224 | 4 | 811 | 14 |

No test changed outcome. The two extra passes are the new test, once for h5ad and once for zarr. Both fail without the
fix. The 4 failures are the same doctests in both runs: they download example data, which this machine blocks.
`python compare.py` recounts this from `outcomes.json`.

## Cause and fix

When a record array is written, every object field is assumed to hold strings. NaN is a float, so the conversion fails.
The patch checks each object field first. If it holds only floats, it is written as a 64-bit float field. The check is
in both places that prepare record arrays, one for h5ad and one for zarr (`src/anndata/_io/specs/methods.py` and
`src/anndata/compat/__init__.py`: 13 lines added, 2 removed), plus one test.

- The stored format does not change: it is the same kind of number field that `scores` and `pvals` already use. anndata
  0.12.9, the reporter's version, read a file written with the patch, in both formats.
- After reading, the field has type `float64` instead of `object`. The values are the same. scanpy's
  `get.rank_genes_groups_df` worked on the result and showed `NaN` as each name.
- Only fields that failed before are treated differently. Strings, including the string `"nan"`, are written as before.

## For the maintainers to decide

- **NaN mixed with strings.** The record array format has no way to mark a missing string. Writing `""` or `"nan"` would
  lose the difference from a real string, and marking it properly would change the format. The patch leaves this alone.
- **Two choices in the patch.** Object fields of ordinary floats, such as `[1.5, nan]`, are now written too, not just
  all-NaN ones. `np.longdouble` objects are rounded to 64 bits without a warning. Fields of only `None`, only `pd.NA` or
  only integers, and fields that mix NaN with `None`, integers or booleans, still fail as before.
- **The type now depends on the values.** The same field is read back as `float64` if nothing passed the filter, and
  would be strings otherwise. `anndata.concat(..., uns_merge="same")` does not treat a `float64` NaN field and an
  object NaN field as the same, so it drops the entry if one object was saved and reloaded and the other was not.
- **Not touched, seen on the way.** An all-NaN object array on its own, or as a column of a data frame, also fails to
  write to h5ad; zarr accepts it but stores the text `"nan"`. A record array with an object field and no rows fails for
  zarr.

`other_inputs.py` and `review_inputs.py` (26 more inputs, chosen by the reviewer) show the record array cases above. Run
either with the same command, adding its name at the end.

## What this does not show

- One Python version on one platform (3.13, Linux), with pandas 3.1.2, h5py 3.16.0 and zarr 3.5.0.
- `tests/lazy`, `tests/test_views.py`, `tests/test_concatenate_disk.py` and `tests/test_backed_hdf5.py` are not in the
  counts. They were too slow on this busy machine. The last one did pass in a longer run, before and after, that was
  then cut off by its time limit.
- Skipped tests are not passes. Nearly all need `cupy` or `jax`, which were not installed.
- The report was read as saved text from a public archive, not on the issue page. Later comments and the related issues
  it lists were not read, so any preference the maintainers have stated there is not taken into account.
- No person has reviewed the patch. A second AI agent, which did not write it, re-ran the example and the tests in a new
  copy and tried to break it. Its findings are under "review" in `result.json`.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. Nothing has been sent to the project.

The pull request template requires a line naming the model used, and a tick for "I, a human, have reviewed, understood
and tested every changed line". It says pull requests that skip this are closed without review, and that undisclosed use
can lead to a ban. [scverse's AI policy](https://github.com/scverse/scverse.github.io/blob/main/content/about/ai_policy/_index.md)
applies too. So a person must do that review before this is sent.

The template also asks for a release note, in a file named after the pull request's number
(`docs/release-notes/<number>.fix.md`), so it is not in the patch. Suggested text:

    Fix writing {class}`numpy.recarray`s with object fields that contain only `NaN` {user}`<your user name>`

`ruff` 0.17.6, the project's version, reports nothing on `src` and `tests`. The type checker `ty` reports nothing new on
the three files touched.
