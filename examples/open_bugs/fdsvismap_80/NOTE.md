# fdsvismap #80: a sign on a wall face is invisible from everywhere

**Check it** (needs `uv`, `git` and github.com; under a minute):

    uv run --no-project --python 3.13 --with fdsreader==1.14.0 --with numpy==2.6.0 --with matplotlib==3.11.2 --with scikit-image==0.26.0 --with tqdm==4.70.2 python check_patch.py

It fetches `main` (`aabacebe890d`), runs the report's script, applies `patch.diff` and runs it again.

| Clear air, wall one cell thick (the report's script) | Before | After |
|---|---|---|
| Sign on the north face, seen from the north | **0 of 400 cells** | 188 |
| Sign on the south face, seen from the south | 168 | 168 |

**More signs** (the same command with `--more`):

- 560 signs on wall faces, cells of 0.1 to 0.5 m. Each should have the same cells in line of sight as the same sign moved
  a tenth of a cell off the wall. Before, 248 do and the other 312 see nothing. After, all 560 do.
- 200 signs that are not on a wall face give the same maps before and after, bit for bit.
- **Your own `room_fire` example is probably affected.** Sign 1 at (8.4, 4.8) lies on the face of the added obstruction.
  With the walls and mesh from the `.fds` file and clear air, it is visible from 0 of 20,000 cells before and 4,400 after.
  Signs 2 and 3 do not change. This is a rebuilt layout, not the real FDS output, which could not be downloaded here.

**The project's own tests** (`pytest`, all of `tests/`): 50 passed, 14 failed, 40 errors before; 54 passed, the same 14
failed and 40 errors after. No test changed outcome. The four extra are the cases of the new test; two of them fail
without the fix. `python compare.py` recounts this from `outcomes.json`.

**The 54 failures and errors are a gap in this check, not passes.** They all read the `room_fire` data from Git LFS, which
was not reachable here. They include most tests of `read_fds_data`, routes and plots, so please let CI run them.

## Cause and fix

A sign on a wall face lies exactly halfway between the wall cell and the free cell in front of it. The code took the first
of the two, which is the wall cell on faces towards +x and +y, and the rays stopped there at once. On some grids rounding
decides instead, so other faces can be hit too.

The patch adds one method, `_get_sign_cell`, used in both places that look up the sign's cell. If the closest cell is
obstructed and a free cell is equally close (within a thousandth of a cell), the rays start in the free cell. Of several,
it takes the one the sign faces most. It adds 45 lines and removes 10 in `FDSVisMap.py`, and adds a sentence to the
documentation and one test.

## For the maintainer to know

- **Results will change** for signs on such faces: maps, coverage and ASET that were empty will now be filled.
- A sign placed inside a wall, not on its face, still gives an empty map without a warning. The report offers an error or
  warning as an alternative; that is your choice and is not in the patch.
- A sign exactly on the corner at the end of a wall can still start its rays in a free cell behind the wall line. In one
  such case it is visible from 94 of 400 cells, before and after, against 188 in the mirrored case.
- With `compute_all(obstructions=False)` such a sign also starts in the free cell, which can slightly change the mean
  extinction. This was not measured.

## What this does not show

- Nothing was run on real FDS output with a wall-face sign.
- One platform, Python 3.14 for the tests and 3.13 for the command above, newest packages; not the project's 3.11 to 3.15.
- The issue was read through a page-reading model, not word for word. It suggests an approach that was not passed on, so
  this patch may differ from what the reporter had in mind.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person has reviewed it, and nothing has been sent to
the project.

The repository has no contributing guide and no rule on AI-written patches. Its README asks for `uv run pre-commit run
--all-files` and `uv run pytest`. **Not done in full here**: `ruff` and `mypy` with the project's settings report nothing,
in newer versions than the pinned ones, but `pre-commit` itself was not run, and the LFS tests still have to be.
