# yt #5608: a field added to a profile after `set_x_unit()` lands in the wrong bins

**Check it in two minutes** (needs `uv` and `git`; downloads the yt 4.4.4 wheel, compiles nothing; synthetic data):

    uv run --no-project --python 3.13 --with yt==4.4.4 --with unyt==3.1.0 python check_patch.py

It builds each kind of profile, changes one axis to km, adds a field, and compares the binned total with the total
when no unit was changed. First on 4.4.4 as released, then on a copy with `patch.diff` applied. The two numbers in
the first and second rows are the ones in the report.

| | No unit change | Before the patch | After |
|---|---|---|---|
| 1D, `set_x_unit("km")` | 2040.26 | 0.00 | 2040.26 |
| 2D, `set_y_unit("km")` | 2040.26 | 1527.17 | 2040.26 |
| 3D, `set_z_unit("km")` | 2040.26 | 1914.37 | 2040.26 |
| 2D particles, `set_x_unit("km")` | 55.93 | 0.00 | 55.93 |

**The project's own tests**, limited to the files that use profiles (commit `c6be6acfcf72`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 175 | 0 | 19 |
| After | 176 | 0 | 19 |

No test changed outcome. The one extra pass is the new test. `python compare.py` recounts this from `outcomes.json`.

## The unyt version matters

unyt 3.2.0 (19 October 2026) made `np.digitize` convert units. With it the 1D, 2D and 3D rows above are already right.
The bug is still there in two ways; run the same command with `--with unyt==3.2.0` to see both:

- Particle profiles still lose everything: 55.93 becomes 0.00. They do not use `np.digitize`.
- The outermost cells can still be lost. `create_profile` puts the outer edges one floating-point step outside the
  data, and rounding in the unit change can undo that. In 81 unit changes on 1D profiles, 38 gave wrong totals.

**It can also write outside an array.** `new_bin_profile1d` has no bounds check. When the bin filter lets a cell
through and `np.digitize` then puts it past the last bin, the write goes outside the result arrays. That would have
happened in 81 of the 81 changes with unyt 3.1.0 and in 15 of 81 with 3.2.0. Python aborted with
`munmap_chunk(): invalid pointer` on both while we were testing. `edge_cells.py` counts these calls and skips them.

yt allows unyt 2.9.2 and later, and its lockfile has 3.1.0.

## Cause and fix

`set_x_unit` converts `x_bins` in place, but `add_fields` still brings the data to the field's own unit and compares
bare numbers. The patch keeps a private copy of the edges, in the original unit, when the profile is made, and bins
with that copy. Results after a unit change are therefore bit for bit what they are without one.

- `yt/data_objects/profiles.py`: 16 lines added, 13 removed. `x_bins`, `x`, `bounds` and the like still show the new unit.
- One new test: 1D, 2D, 3D and both kinds of particle deposition, three units each. It fails without the fix with
  unyt 3.1.0 and with 3.2.0.

Converting the data to the new unit instead would be shorter. We did not, because it rounds the outer edges and could
drop the outermost cells again.

## What to know before merging

- **Editing the edges by hand no longer has any effect on binning, and there is no warning.** Assigning to
  `profile.x_bins`, changing it in place, or setting it in a subclass after `super().__init__()` used to change where
  `add_fields` put the data. Now the original edges are used, while `x_bins` shows the edited ones. In one test with an
  edge moved from 0.5 to 0.25 the two bins went from 515.22 and 1525.04 to 1021.71 and 1018.55. `override_bins` is the
  supported way and still works. We found no such edit in yt or its
  documentation, nor in yt_astro_analysis, ytree or trident.
- **A related fault is not fixed.** A mesh field whose `output_units` differ from its `units` is binned wrongly with
  unyt 3.1.0 even when no unit was changed: the edges are in one unit, the data in the other. Before the patch,
  `set_x_unit(<output unit>)` happened to correct this; after it, that no longer helps. With unyt 3.2.0 the case is
  right with and without the patch.
- The report leaves open whether an error would be better than binning correctly. This patch bins correctly.
- `ProfilePlot.set_xlim()` rebuilds a profile from edges already converted and can lose outermost cells in the same
  way: after a unit change, 33 of 81 calls with no limits given changed the totals, with and without the patch. It is
  a separate place in the code and not touched here.

## What this does not show

- Skipped tests are not passes. 12 of the 19 need sample data that was not downloaded.
- The full suite was not run: on a busy machine it was about a quarter done after 7 minutes, so we stopped it and ran
  only the files that use profiles, plus the volume rendering tests. Image tests ran without comparing the images.
- One Python version on one platform. Parallel (MPI) runs were not tried. unyt 2.9.2 was tried with NumPy 2.5.5 and
  does not work there at all, patched or not, so the oldest supported versions are untested.
- The fix was written from a machine summary of the issue, not the reporter's own words.
- We did not look for an existing pull request. **Check that before sending.**

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. A second agent (same model) that did not write the
patch repeated the checks in a fresh clone and build, with the same outcome for every test, and tried 18 more inputs:
16 were wrong before the patch and none after (`python check_patch.py review_inputs.py`, unyt 3.1.0). It found the
patch sound and added the first three points under "What to know before merging". No person has reviewed it, and
nothing has been sent to the project.

yt accepts AI-written patches on conditions (`CONTRIBUTING.rst`, "Generative AI Policy", and `AGENTS.md`):

- A person must own the change, be able to explain every line, and answer reviewers themselves. An agent may not open
  or comment on a pull request.
- The "AI Disclosure" section of the pull request template must be filled in. Here the box is "substantive generation".
- Commit messages must **not** mention AI: no co-author line, tool name or session link.
- Reviewers may put such patches behind others, and newcomers are encouraged not to use AI for code.

`ruff check` and `ruff format` report nothing on the two changed files. The other pre-commit checks were not run.
