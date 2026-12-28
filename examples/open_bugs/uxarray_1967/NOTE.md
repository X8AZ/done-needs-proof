# uxarray #1967: splitting a face with an edge through a pole

**Check it in two minutes** (needs `uv` and `git`; downloads uxarray's source at commit `161dbdcb8b09` and its
dependencies, about 1 GB unpacked):

    uv run --quiet --no-project --python 3.13 --with 'uxarray[geo] @ https://github.com/UXARRAY/uxarray/archive/161dbdcb8b09202821be81c5ed35837cdeb76a1f.zip' --with antimeridian==0.5.0 --with numba==0.68.1 --with numpy==2.5.5 --with shapely==2.2.0 --with xarray==2026.12.0 python check_patch.py

It runs `reproduce.py` on that commit, then on a copy with `patch.diff` applied. The split polygon of each face:

| Face | Before | After |
|---|---|---|
| the report: (-135, 87.88), (45, 87.88), (-45, 87.88) | **`ValueError: Fixed polygon is invalid`** | latitude 87.88 to 90, longitude -135 to 45 |
| the same, counterclockwise | **the same error** | the same polygon |
| the same at the south pole | **the same error** | latitude -90 to -87.88 |
| (90, 87), (180, 87), (-90, 87), which also reaches longitude 180 | **a full ring around the pole, twice too large** | the two halves, 90 to 180 and -180 to -90 |
| a square nowhere near a pole | right | the same |

**The error is the rare case; usually the polygon is wrong and nothing is raised.** The report's three nodes share one
latitude, so its flat triangle has no area and the error appears. With other latitudes the old code returned a polygon.
`python check_patch.py other_inputs.py`, in the same environment, makes 1500 random faces with an edge through a pole:

| 500 faces each | Right before | Right after |
|---|---|---|
| `to_geodataframe`, counterclockwise | 0 | 500 |
| `to_geodataframe`, clockwise | 0 | 500 |
| `to_polycollection`, counterclockwise | 0 | 500 |

None of the 1500 raised before the patch. The expected polygon is built in the script from how each face was made.

A second reviewer's faces (`python check_patch.py review_inputs.py`, output in `review_inputs.txt`): a cubed sphere tilted
so that cube edges cross the poles, turned by 100 random angles, had 0 of its 400 faces over a pole right before and 400
after; 300 large faces, many across the equator, went from 0 to 300. Meshes with 3, 4 and 6 nodes per face, the
`spatialpandas` engine and `project=False` with a projection also come out right.

**The project's own tests** (all of `test/`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 1490 | 7 | 1 |
| After | 1493 | the same 7 | 1 |

No test changed outcome; the three extra passes are the new regression test, whose three cases fail without the fix.
The 7 failures need a download our network refuses. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

The great circle between two longitudes exactly 180 degrees apart runs over a pole. The straight line between the same
two nodes in the longitude-latitude plane does not, so the polygon handed to the `antimeridian` package never reached
latitude 90. That package cannot know that the edge was meant to go over the pole.

The patch adds a helper, `_add_pole_to_shell`, that puts the missing pole points into such a face before it goes to
`antimeridian.fix_polygon`. The longitudes covered by the other edges tell which side of the pole the face is on, so
node order does not matter to it. It is called in the two places that call `fix_polygon`, which covers
`to_geodataframe`, `to_polycollection` and `to_linecollection`. Code: 32 lines added, 2 removed.

## What to know before merging

- **A clockwise face still fails in `to_polycollection(periodic_elements="split")`**, and the report's own triangle is
  clockwise: it still raises there. That method turns every clockwise face, anywhere, into a rectangle covering the
  whole globe. That is a separate fault, not touched. `to_geodataframe`, the method in the report, handles both orders.
- **Edges that only pass close to a pole are not improved.** Take the report's triangle with its long edge spanning
  179.99 degrees instead of 180: before and after, the result is a polygon of zero area, with no error, where the great
  circle edge would give 381. Every edge has this straight-line error, and it is largest here. Mending it means adding
  points along great circles in general, which this patch does not try.
- The test is for exactly 180 degrees. uxarray rounds these coordinates to float32, and in 200000 random pairs of
  longitudes 180 apart the rounded difference was always exactly 180.
- Edges with a node *on* the pole are left as they were.
- **If the edge runs along longitudes 0 and 180, the result can be right in area but invalid for shapely**: it has a
  second part of zero width. This happens when the node at 180 is stored with the sign of the other side: as +180 with
  the face at negative longitudes, or as -180 with the face at positive ones. Any face with an edge along 180 stored that
  way does this already. Before the patch these pole faces came out valid but wrong.
- `periodic_elements="exclude"` and `"ignore"` behave as before.
- On 19 of the project's sample grids (184361 faces) every split polygon is byte for byte the same before and after
  (`sample_grids.py` and its two outputs; `to_polycollection` only for the 15 grids up to 12000 faces). None of them has
  an edge over a pole without a node on it, so they show that nothing else moved, not that the fix helps them.

## What this does not show

- One platform and one main set of library versions. With `antimeridian` 0.4.4 and 0.4.5 the random faces (200 per
  method) also came out right. With 0.3.0, the oldest version allowed, none raised or was invalid, but it places
  crossings of longitude 180 differently, so that check could not grade it.
- Faces with two edges through poles are not handled. An edge between two points exactly opposite each other on the
  sphere has no defined path; the patch sends it over the north pole, where the old code raised for the one face tried.
- `test_optional_deps/`, the docstring examples and the ASV benchmarks were not run. The helper itself took about 8
  microseconds per face on 9600 faces, where splitting a face for `to_polycollection` takes about 180.
- We read the issue only through a page-reading model's summary. On 28 December 2026 that summary said: open, no
  comments, no linked pull request. The list of open pull requests was not searched.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note; a second agent of the same model re-ran
the checks, tried more inputs and corrected this note, not the patch. No person has reviewed it. Nothing has
been sent to the project.

The pull request template says "Please specify all AI tools used." It asks for:

- an "AI Usage" line, and a ticked box: "I have tested and take responsibility for all AI-generated content in my PR."
  **Only the person sending it can tick that**;
- a linked issue (#1967), an overview, and a word on scope: here, the clockwise `to_polycollection` case above;
- adequate tests, docstrings, and ASV benchmarks if speed could change. No benchmark was run;
- draft status until it is ready for review.

We also have a patch for #1963 in the same file. This one applies on top of it, and with both applied
the `reproduce.py` of each passes. They should be sent one at a time.
