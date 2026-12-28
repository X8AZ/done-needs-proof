# geophysix #64: `initial_azimuth` has a NaN gradient where its two points coincide

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with 'geophysix @ git+https://github.com/jejjohnson/geophysix@a6c585ba5624c79f80b004ef53433a045ed394e0' --with jax==0.12.1 --with numpy==2.4.4 python check_patch.py

It runs these cases at commit `a6c585ba5624` (version 0.0.16), then on a copy with `patch.diff` applied:

| | Expected | Before | After |
|---|---|---|---|
| The report's two pairs, the first coincident: gradient by longitude | [0, -0.171] | **[nan, -0.171]** | [0, -0.171] |
| The report's last line: gradient by a shared latitude shift | -60.975 | **nan** | -60.975 |
| The coincident pair in forward mode (`jax.jacfwd`): all four slopes | 0 | **nan** | 0 |
| The coincident pair under `jax.jit`: azimuth | 0 | **163.6** | 0 |
| The coincident pair under `jax.jit`: gradient by the first longitude | 0 | **3.9e16** | 0 |

The expected values for the separate pair are central differences of the NumPy result. The last three rows are not in
the report. The two "before" numbers under `jit` are round-off and will differ on another processor.

**The project's own tests** (the whole suite and the doctests, one run each; Python 3.13, Linux, the project's lock file):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 625 | 0 | 98 |
| After | 626 | 0 | 98 |

`python compare.py` recounts this from `outcomes.json`: no existing test changed outcome. The one extra test comes with
the patch and fails without the fix. Of the skipped tests, 96 need torch, which the lock file does not include, and 2
need the built API docs. `ruff check`, `ruff format --check` and `ty check` find nothing.

## Cause and fix

Where the points coincide, both arguments of `atan2` are 0 and its derivative is 0/0. The patch uses the same "double
where" as `wind_direction`: `atan2` gets (0, 1) there, so the azimuth stays 0 and its gradient is 0.

`wind_direction` only checks whether both arguments are 0. That is not enough here. Under `jit` the compiler fuses the
multiplications, and the two arguments come out as tiny leftovers instead of 0. So the patch also compares the points
themselves. The change is in `src/geophysix/_src/earth/distance.py`, 9 lines added and 4 removed, including one sentence in
the docstring.

A wider check: add `other_inputs.py` to the end of the command above. It takes 20,000 random points in float32 and as
many in float64. At coincident pairs every gradient was wrong before and none after, with and without `jit`. For separate
points in NumPy, every azimuth is bit for bit the same as before.

## What this does not show

- **Torch:** the patched function was not run on it. The project's CI has a torch job that would.
- **Points that coincide but have different coordinates:** longitudes 0 and 360 still give an azimuth of -90, from
  round-off. The patch does not change that.
- **`great_circle_distance` has a similar problem under `jit`:** its gradient by the first longitude at the report's
  coincident pair is about -29,419 m per degree instead of 0. The patch leaves it alone because the issue is about the
  azimuth.
- **One side effect:** two points with the same infinite coordinate now give 0; before, they gave nan. Coordinates that
  are nan still give nan.
- One platform and one Python version.
- We read the issue through a page-reading model, not word for word. It says the issue contains a proposed fix, which we
  did not see. On 2026-12-28 the issue was open with no linked pull request. The reporter appears to be the maintainer and
  may fix this at any time, so check again before sending.
- No person and no second agent has reviewed this yet.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule against AI-written patches; `AGENTS.md` gives instructions for coding agents. What it asks of a patch:

- No AI co-author line on commits and no "Generated with" line in the description. The pull request template has a
  section, "Who did the work", that names the model instead. Fill it in.
- A title in Conventional Commits form. The issue's own title fits: `fix(earth): …`.
- `Closes #64`, a small before/after table, and one or two lines on how it was tested.
- No changelog entry: the release tool writes it.
