# RESKit #406: weather sources stop at the ±180° meridian

**Check it in two minutes** (needs `git` and micromamba or conda; about 20 seconds once the environment exists):

    micromamba create -f environment.yml
    micromamba run -n reskit406 python check_patch.py

It runs the report's example and seven more reads on `dev` (`07ff7251c937`), then again with `patch.diff` applied. In the
second group an ERA5 file is cut to the placement, as the workflows do it, and holds the distance to the date line in
columns, so each read has one right answer:

| Read (bilinear) | Expected | Before | After |
|---|---|---|---|
| report, lon 179.875 | 5 | "Insufficient data" | 5 |
| report, lon -179.9 | 5 | "Insufficient data" | 5 |
| `Era5Source`, lon 179.8 | 0.8 | **1.0, no error** | 0.8 |
| `Era5Source`, lon 179.875 | 0.5 | **1.0, no error** | 0.5 |
| `Era5Source`, lon 179.99 | 0.04 | "bounds do not overlap" | 0.04 |
| `Era5Source`, lon -179.99 | 0.04 | "Insufficient data" | 0.04 |

The other four reads are right before and after. **The two bold rows are not in the report's summary:** just east of the
last column a source cut to its placements returned that column's value without a warning.

**The project's own tests** (all of `test/`, one process; the 27 notebook tests are deselected by the project's default):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 728 | 0 | 4 |
| After | 770 | 0 | 4 |

No test changed outcome. The 42 extra passes are the new tests, `test/02_weather_source/test_longitude_wrap.py`; 35 of the
42 fail without the fix. The other 7 read a store with longitudes 0 to 360, which has no gap there.
`python compare.py` recounts the table from `outcomes.json`.

## Cause and fix

The columns were treated as a list with two ends. The fix lets them continue past either end when the grid covers a full
turn (`_columns_per_turn`); regional grids and grids with 2D coordinates take the old path.

- `loc_to_index`: a longitude may match the column on the other side of the date line.
- `get`: the interpolation window continues on the other side.
- Cutting to bounds plus `index_pad`: the same, for netCDF and Zarr, by reading both sides and joining them.
- `Era5ZarrSource` on a 0 to 360 store: bounds reaching from near -180 to near 180 were turned into a narrow strip.
- `validate_inputs`: the "does not cover" check uses the same rule.

It is 97 lines added and 27 removed in 3 files. Repairing only `get` would fix the report's script but not the workflows,
which cut the data first.

`python check_patch.py other_inputs.py` makes 450 reads with random values through `NCSource`, `Era5Source`,
`MerraSource` and `Era5ZarrSource`: 224 were wrong before (219 errors, 5 silently wrong values), 0 after.

`python check_patch.py review_inputs.py` makes 41 more reads chosen by the reviewer (0 to 360 netCDF files, cell-centred,
0.1 and 2.5 degree grids, regional grids, bounds written past ±180): 27 were wrong before, 0 after.

## For the maintainer to decide

- Bounds written past the end of a global grid, such as 181 to 183 or 359 to 361, used to stop with "do not overlap" on a
  -180 to 180 grid and are now read. A global 0 to 360 *netCDF* file still refuses bounds that are wholly negative.
- A cut source near the date line now has `lons` and `extent` that run past ±180 (for example 178.5 to 181.5). Code
  outside RESKit that reads `source.lons` would see that.
- Placements on both sides of the date line, such as -179.9 and 179.99, still make a source read every longitude in
  their latitude band. The values are right; the read is large, which matters for cloud stores.

## What this does not show

- No real ERA5 or MERRA file near the date line was read; the grids are synthetic. One wind
  simulation (`review_workflow.py`, no long-run correction) used the project's ERA5 test values repeated round the globe:
  five placements give the same capacity factors at the date line as at home. No named workflow was run there.
- Cubic interpolation near the date line is checked only loosely: finite values in `other_inputs.py`, within 0.1 degree
  of a ramp in the new test.
- `SarahSource`, `IconlamSource` and the older COSMO and CORDEX sources were not tried on a global grid. Grids with
  descending longitudes still do not wrap.
- The rasters used for long-run corrections are not touched. `GWA_mean_ERA5_pixel.tif` gave NaN at the five points tried
  from 179.7 to -178 (latitude 54.1), so a workflow using it may still have no result there.
- The poles are not touched.
- One Linux machine, Python 3.12, one set of versions (in `result.json`).
- The issue was read as a page-reading model's summary, not directly. The 722 of 6888 placements it mentions were not
  available.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the tests and this note. A second AI agent, which did not write it, re-ran
everything in a fresh environment and corrected one thing: bounds wholly past the date line read far too many columns.
No person has reviewed them, and nothing has been sent to the project.

The reporter is a maintainer, and the issue proposes a fix: wrap the column indices in `get`, `loc_to_index` and
`_loc_to_index_rect`, shift the window's longitudes by 360, and handle bounding boxes that cross the date line. The patch
was written without reading that and does the same. On 28 December 2026 the issue showed no linked branch or pull
request: **check it again before sending.**

The project says nothing about AI-written patches. Its README welcomes all contributions as pull requests; the default
branch and the one its tests run on is `dev`. `ruff` 0.14.1 (the project's pin) leaves the changed files as they are.
The code is MIT.
