# stimbposd #14: the decoder keeps the wrong observables when two errors flip the same detectors

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.12 --with stimbposd@git+https://github.com/oscarhiggott/stimbposd@5ed95e415be245f93d5326c4898bd0182fe8f3bd --with ldpc==2.4.1 --with stim==1.16.0 --with numpy==2.2.6 --with scipy==1.17.1 python check_patch.py

It runs the report's two examples on `main` (`5ed95e415be2`), then on a copy with `patch.diff` applied.

| Example | Right answer | Before | After |
|---|---|---|---|
| 1. `error(0.25) D0`, then `error(1e-5) D0 L0`; D0 fires (`BPOSD` and `BPLSD`) | L0 not flipped | **flipped** | not flipped |
| 2. `error(0.02) D2 D3 D2 D2 L0 L0`; D2 and D3 fire (`BPOSD`) | L0 not flipped | **flipped** | not flipped |

For example 2 the script also samples the error with Stim, which gives D2 and D3 and no L0.

Add `error_rates.py` to the end of the command to count wrong `BPOSD` predictions in 200,000 seeded shots:

| Circuit | Before | After |
|---|---|---|
| The report's | 50,201 | 2 |
| Stim's `color_code:memory_xyz`, distance 3, 3 rounds, 0.5% noise | 10,193 | 8,016 |

**The project's own tests** (the whole suite, `pytest`, Python 3.12, numpy 2.2.6, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 14 | 0 | 0 |
| After | 15 | 0 | 0 |

No test changed outcome. The extra pass is the new test, which fails without the fix. `python compare.py` recounts this
from `outcomes.json`. With numpy 2.4.6, 8 tests fail both before and after (see below).

## Cause and fix

The report's title already names both causes. Both are in `detector_error_model_to_check_matrices`.

1. Errors that flip the same detectors share one column of the check matrix. Each one overwrote the column's
   observables, so the last line of the model won, however unlikely. The patch adds up the probability of each set of
   observables and keeps the likeliest. It does the same for the edge matrices.
2. A target listed twice in one component was counted once. The patch makes `iter_set_xor` cancel it, as Stim does, and
   uses it for edges too.

The patch adds 23 lines and removes 10 in `dem_to_matrices.py`, and adds one test. The shape of the matrices and the
priors stay the same unless the model has repeated targets.

## What to know before merging

- **Who is affected.** `affected.py` looked at 18 circuits from Stim's generator (surface, repetition and colour codes,
  distance 3, 5 and 7). Only the distance-3 colour code hits part 1.
- **One column still holds one answer.** The less likely observables are never predicted. Giving each its own column
  would keep both, but changes the size of the check matrix, so the patch does not.
- **The edge matrices are our reading.** The report's examples do not show them, and the decoders do not use them.
- **Ties** now go to the first error in the model, not the last.
- **Two separate problems, not fixed here.** `import stimbposd` fails with ldpc 3.0.0, which `pyproject.toml` allows.
  And 8 tests that go through `sinter` 1.15.0 fail with numpy 2.3.5 or later, because `sinter` refuses a numpy integer.

## What this does not show

- One platform and one Python version (3.12); the CI runs 3.10 to 3.14.
- Error rates were counted for `BPOSD` only, on two circuits at one noise level.
- We read the issue through a page-reading model, not word for word. It contains a suggested fix that we have not seen,
  so this patch may differ from it.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The repository has no contribution guide and says nothing about AI-written patches. Its CI asks for `ruff format --check .`,
`ruff check .` and `pytest tests`, with the newest version of everything, and today that fails on `main` without this
patch: `ruff` 0.17.8 reports 49 problems and ldpc 3.0.0 stops the import. The patch adds 5 more reports, all about type
hints written the way the file already writes them (`Dict`, `FrozenSet`). With `ruff` 0.15.14, from the date of the last
commit, both `ruff` checks report nothing.
