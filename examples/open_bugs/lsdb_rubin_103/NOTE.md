# lsdb-rubin #103: a tract or patch across RA=0 returns the wrong side of the sky

**Check it in two or three minutes** (needs `uv` and `git`; installs the released 0.1.2 wheel and its dependencies,
compiles nothing):

    uv run --no-project --python 3.13 --with lsdb-rubin==0.1.2 --with lsdb==0.12.0 python check_patch.py

It runs `reproduce.py` on 0.1.2 as released, then on a copy with `patch.diff` applied:

| | Before | After |
|---|---|---|
| The issue's example, tract 1236: ids 0 and 1 are inside | **2** | 0, 1 |
| Tract 1236, patch 54: only id 1 is inside | **0, 2** | 1 |
| Tracts across RA=0 whose own middle is found | **0 of 120** | 120 of 120 |
| The same tracts, when the point opposite (RA + 180) is returned | **120 of 120** | 0 of 120 |
| Patches away from the poles with corners over 180 degrees apart: middle found | **20 of 1220** | 1220 of 1220 |
| The other tracts, without the two at the poles: middle found | 18816 of 18816 | the same |

It then compares the old and new RA range of every tract and patch in the LSST sky map. Only the 120 tracts and 1,232
patches with corners more than 180 degrees apart change; the other 18,818 tracts and 1,892,568 patches keep theirs.

**The project's own tests** (the whole suite, default branch `e9ac20e03ed4`, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Newest versions (lsdb 0.12.0, Python 3.13), before | 87 | 0 | 0 |
| after | 89 | 0 | 0 |
| Your oldest supported versions (lsdb 0.10.4, Python 3.11), before | 87 | 0 | 0 |
| after | 89 | 0 | 0 |

No test changed outcome. The two new passes are one new test, for a tract and a patch; both fail without the fix.
`python compare.py` recounts this from the outcome of every test, in `outcomes.json`; `python compare.py --oldest` does the
same for the oldest versions, from `outcomes_oldest.json`.

**A second check**, by another run of the same AI that did not write the fix (`review_inputs.py`, output with and without
the patch in `review_inputs.txt`): of 200 random points inside each of the 120 tracts and 1,220 patches, all that lie
between the lowest and highest corner in declination are found (before: none for the tracts, 1% for the patches). Corners
at exactly 0 or 360, below 0, above 360 and exactly 180 degrees apart also give the right side of the sky, and so does
`fine=False`.

## Cause and fix

The search takes the smallest and largest RA of the corners as its box. For corners at 358.54 and 1.46 that is 1.46 to
358.54: everything except the tract. The mistake is made twice, in the partition filter and in the point filter.

lsdb's box filter already accepts a range such as (358.54, 1.46). The patch adds one small function that finds the
largest gap between the corners' RA values and returns the range outside it, and uses it in both places: 14 lines added
and 2 removed in `tract_patch_search.py`, plus the test.

Just swapping the two numbers when they are more than 180 apart is not enough: a patch's corners do not line up in RA, so
it would cut a strip off all 1,232 patches (the last lines of the output count this).

## What to know before merging

- **Results change** for anyone who searched one of these tracts or patches: before, they got points from the rest of the
  sky in that declination band.
- The two pole tracts (0 and 18937) are searched as the full circle, as before. Patch 44 in each holds the pole itself.
  Its box is 225 degrees wide, as before, but now goes round the other side. Both boxes hold all four corners.
- A shape with neighbouring corners really more than 180 degrees apart would be read the short way round. The LSST sky
  map has none. Other sky maps were not tried.

## What this does not show

- Only 4 of the project's older tests search by tract or patch, so the other 83 passes say little about this fix.
- Only small made-up tables were searched, no real catalog.
- The search still uses a box around the corners, not the exact outline. That is as before.
- We worked from machine-made summaries of the issue page, not the page itself. They disagree on whether the issue suggests
  a fix: the first said yes, a later one, asked just that, said no. If it does, we have not compared this one with it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. No person has reviewed it yet, and
nothing has been sent to the project.

The repository has no contribution guide and no rule about AI-written patches that we could find. Its setup script
installs pre-commit hooks: of those we ran only ruff, in its current version, and it was clean. No maintainer has replied to the
issue as far as the summary shows, so asking there first would be polite.
