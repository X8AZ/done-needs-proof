# pyMOTO #34: slicing a `DyadicMatrix` with `np.ix_`, and slicing an empty one

**Check it in two minutes** (needs `uv` and `git`; downloads pyMOTO's source at commit `cb5da29f0bd2` and its
dependencies):

    uv run --quiet --no-project --python 3.13 --with 'pymoto @ https://github.com/aatmdelissen/pyMOTO/archive/cb5da29f0bd2052d4ab588c8e2ddb4d5e2678410.zip' --with numpy==2.6.0 --with scipy==1.18.1 python check_patch.py

It runs `reproduce.py` on that commit, then on a copy with `patch.diff` applied. `m1` is a filled 12x12 dyad, `m0` an
empty one, `sel` has 10 indices and `ix = np.ix_(sel, sel)`:

| Case | Before | After |
|---|---|---|
| `m1[sel, sel]` | vector of 10 | the same |
| `m1[ix]` | **`IndexError`** | `DyadicMatrix` of 10x10 |
| `m0[sel, sel]` | **the number 0** | vector of 10 zeros |
| `m0[ix]` | **`IndexError`** | empty `DyadicMatrix` of 10x10 |
| `m0[1, :]` (not in the report) | **the number 0** | vector of 12 zeros |
| `m0[ix] += m1[ix]` | **`IndexError`** | right values, 3 dyads stored |

Values and shapes are compared with numpy on the dense matrix. `other_inputs.py` does the same for 2000 random blocks
(slices, booleans, negative and repeated indices, real and complex), read, replaced, added to and subtracted from. None
is wrong after the patch. `review_inputs.py` holds 20 more cases picked by a second agent: 18 fail before, none after.

**The project's own tests** (every `tests/test_*.py`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 1227 | 0 | 60 |
| After | 1229 | 0 | the same 60 |

No test changed outcome. The two extra passes are the new tests, which fail without the fix. `python compare.py` recounts
this from `outcomes.json`. Both runs used `seed_tests.py`, which gives each test the same random inputs every time. Most
of the project's tests are unseeded: without it, two finite-difference checks failed on the **unpatched** code, just
outside their tolerance (named in `result.json`).

## Cause and fix

1. Two index arrays were always read as an elementwise slice, so the (10, 1) and (1, 10) arrays from `np.ix_` were
   refused. They are now recognised and give a block.
2. An elementwise or single-row slice was summed starting from the number 0. With no dyads, 0 is what came out. It now
   gives zeros of numpy's shape.
3. The report's last line, `m0[ix] += ...`, also needs assignment, and `__setitem__` only accepted the value 0. It now
   accepts a `DyadicMatrix` for a block.

Code: 38 lines added, 1 removed, in `pymoto/common/dyadcarrier.py`. Tests: 40 lines added in
`tests/test_dyadicmatrix.py`.

## What to know before merging

- **Point 3 is new behaviour, and about two thirds of the code.** Points 1 and 2 stand without it; to leave it out, drop
  `_set_block` and the two lines that call it, and the assignment half of `test_slice_open_mesh`.
- A block of a low-rank matrix is replaced by adding dyads that cancel the old entries. `+=` and `-=` skip this and store
  only the added dyads. A plain `A[ix] = B` stores up to one extra dyad per old dyad, and cancels to rounding error, not
  exactly.
- pyMOTO's own `Signal[ix].add_sensitivity(...)` does `sensitivity[ix] += ds`, so it needs point 3 when the sensitivity
  is a `DyadicMatrix`. It works after the patch. `Signal[ix].reset()` does `sensitivity[ix] = 0` and still fails.
- `A[ix] = 0` still raises `IndexError`, as before; so does assigning a `DyadicMatrix` to an elementwise slice.
- A `DyadicMatrix()` made without a shape still cannot take `m[ix] += ...`: its size is unknown. It raises `ValueError`.
- Two index arrays of shape (1, 1) used to give a 1x1 array. They now give a 1x1 `DyadicMatrix`, because
  `np.ix_([i], [j])` looks exactly like that.
- An empty matrix indexed as `m0[1, 1]` now gives a numpy `0.0` where it gave the integer `0`. Two boolean masks that
  select different numbers of entries now raise `ValueError` on an empty matrix, as on a filled one; they gave `0`.
- Index lists, as in `m[[1, 2], [1, 2]]`, still give a block where numpy gives a vector. Not touched.

## What this does not show

- One platform and one set of versions. The project's CI also uses other Python versions.
- Of the 60 skipped tests, 35 need Pardiso or scikit-sparse, which were not installed, and 24 are switched off by the
  project as slow. Skipped is not passed.
- We read the issue only through a page-reading model's summary, not in the reporter's words. The reporter is the
  maintainer, who may have another design in mind.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the tests and this note. A second agent, the same model, re-ran
everything in a fresh clone and tried to break it (`review` in `result.json`). No person has reviewed it. Nothing has been
sent to the project.

We found no contribution guide and no rule on AI-written patches in the repository. Its `pyproject.toml` sets `ruff`
with 120 characters; `ruff check` and `ruff format` pass on the changed code file. Whoever sends this should say that an
AI wrote it.
