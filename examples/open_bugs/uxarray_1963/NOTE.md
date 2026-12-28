# uxarray #1963: faces near longitude 0 and `pole_point_inside_polygon`

**Check it in two minutes** (needs `uv` and `git`; downloads uxarray's source at commit `161dbdcb8b09` and its
dependencies, about 1 GB unpacked):

    uv run --quiet --no-project --python 3.13 --with 'uxarray @ https://github.com/UXARRAY/uxarray/archive/161dbdcb8b09202821be81c5ed35837cdeb76a1f.zip' --with numba==0.68.1 --with numpy==2.5.5 --with xarray==2026.12.0 python check_patch.py

It runs `reproduce.py` on that commit, then on a copy with `patch.diff` applied:

| Face | Contains (north, south) pole, before | After |
|---|---|---|
| the report: 40 to 50 degrees north, one edge along longitude 0 | **yes**, no | no, no |
| the same in the southern hemisphere | no, **yes** | no, no |
| triangle around the north pole, one node at longitude 0 | **no**, no | yes, no |
| the same triangle turned by 1 degree | yes, no | the same |
| triangle around the south pole that crosses the equator | **yes**, yes | no, yes |

Wrong answers are in bold. On the project's ICON R02B04 test grid, 30 faces were said to contain the north pole and 6
the south pole. After the patch it is 5 and 5, which is right: each pole is a node shared by 5 faces. On its GEOS-CS c12
grid it was 6 and 6, now 4 and 4, also right.

**The other half of the report is already fixed on `main`.** Since #1627 (24 December), `grid.bounds` uses another
method and gives 40 to 50 for the report's face. What was left is this function, and the bounds of faces with
constant-latitude edges, which still use it: with `is_latlonface=True` the report's face got 40 to 90, now 40 to 50.
No public method takes either path today, so the gain is for code that calls these internal functions directly.

**The project's own tests** (`test/` without `test_plot.py`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 1435 | 8 | 1 |
| After | 1436 | the same 8 | 1 |

No test changed outcome; the extra pass is the new regression test, which fails without the fix. Of the 8 failures, 7
need a download our network refuses and 1 needs `hvplot`. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

The function counted how often the line along longitude 0, from the pole to the equator, meets the face's edges; an odd
count meant "inside". Meetings at a node were miscounted. The report's face is crossed once and touched at two nodes: 3.
A face whose only meeting is at a node got 0. A face crossing the equator got one answer for both poles.

The patch makes the function call `_point_in_face`, the test uxarray already uses for point queries, and whose core
`grid.bounds` uses. That is 2 lines added. The 198 lines removed are the old method: three private helpers nothing else
in the package used, their comments and two imports. A benchmark docstring and one table row in the user guide
described the old method and are corrected.

## Checked against exact arithmetic

`python check_patch.py other_inputs.py`, in the same environment, asks about both poles for 8000 random faces and
compares with exact fractions:

| 2000 faces each, 4000 answers | Wrong before | Wrong after |
|---|---|---|
| in one hemisphere, random longitudes | 0 | 0 |
| in one hemisphere, one node at longitude 0 | 942 | 0 |
| in one hemisphere, one edge within 1e-8 degrees of longitude 0 | 988 | 0 |
| triangles crossing the equator | 933 | 0 |

A second reviewer's script (`python check_patch.py review_inputs.py`) uses a different exact test and other faces:
concave, up to 10 nodes, clockwise, close to a pole, repeated nodes, float32, a pole on a node or edge. Of 22000
answers, 2265 were wrong before and none after. `review_inputs.txt` has the output, with counts for 13 of the project's
grids.

## What to know before merging

- Open pull request #1790 rewrites the lines this patch removes. It already conflicts with `main`.
- `gca_gca_intersection` is left with no caller inside the package. It is in the API docs, so the patch keeps it.
- A pole just outside a face but within 1e-8 radians of its boundary could count as inside. The band is now 1e-12, or
  4.8e-7 for float32 coordinates, as in the rest of `point_in_face.py`.
- A face larger than half the sphere is read as the smaller side, as `grid.bounds` does. For exactly half (three nodes
  on the equator) the choice is arbitrary: it said neither pole, now it says north.
- Numba does not notice that a cached function's callee changed in another file. After applying the patch, clear the
  numba cache, or `is_latlonface=True` bounds may still look wrong.
- If you would rather keep the diff small, the 2 added lines work with the old helpers left in place, unused.

## What this does not show

- `test_plot.py`, `test_optional_deps/`, the docstring examples and the ASV benchmarks were not run. One platform, one
  set of library versions. Released versions were not tested.
- Longitude bounds of lat-lon boxes wider than 180 degrees are often wrong with `is_latlonface=True` (228 of 500), the
  same before and after. That is a separate fault.
- We read the issue only through a page-reading model's summaries. On 2026-12-28 they showed it open, with no comments
  and no linked pull request.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. A second AI agent (same model)
re-ran it all in a fresh clone, left the code change as it was, and added the user guide line and one test case.
No person has reviewed it. Nothing has been sent to the project.

The pull request template says "Please specify all AI tools used." It asks for:

- an "AI Usage" line, and a ticked box: "I have tested and take responsibility for all AI-generated content in my PR."
  **Only the person sending it can tick that**;
- a linked issue (#1963), an overview, and a word on scope: here, that `grid.bounds` was already repaired;
- adequate tests, updated docstrings, and ASV benchmarks if speed could change. None was run. Rough timing
  (`review_timing.py`, three test grids, five runs each) shows no clear difference: 0.28 to 0.63 microseconds per call
  before, 0.22 to 0.65 after;
- draft status until it is ready for review.
