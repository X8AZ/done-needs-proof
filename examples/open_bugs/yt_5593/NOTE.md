# yt #5593: a weighted `ParticleProfile` counts its weights once per field, and its standard deviation is always zero

**Check it in two minutes** (needs `uv` and `git`; downloads the yt 4.4.4 wheel, compiles nothing; synthetic data):

    uv run --no-project --python 3.13 --with yt==4.4.4 --with unyt==3.1.0 python check_patch.py

It runs the report's example against numpy histograms of the same particles, first on 4.4.4 as released, then on a copy
with `patch.diff` applied. The "before" numbers are the ones in the report.

| Two fields, weighted by mass | Right answer | Before the patch | After |
|---|---|---|---|
| Total weight | 1010.63 g | 2021.27 g | 1010.63 g |
| Mean of the second field, largest error | 0 | 0.2498 cm/s | 0.0000 cm/s |
| Standard deviation of the second field, largest | 0.4325 cm/s | 0.0000 cm/s | 0.4325 cm/s |

The same command then runs 16 checks that are not in the report: `ngp` and `cic`, one to four fields, data in several
pieces, negative and zero weights. All 16 are wrong before the patch and right after it.

**The project's own tests** (commit `c6be6acfcf72`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Files that use profiles, before | 175 | 0 | 19 |
| Files that use profiles, after | 176 | 0 | 19 |
| `data_objects`, `fields`, `visualization`, `stream`, `ytdata`, before | 551 | 0 | 56 |
| The same five, after | 552 | 0 | 56 |

No test changed outcome. The one extra pass is the new test, which fails without the fix. The two runs overlap.
`python compare.py` recounts both from the recorded outcomes.

## Cause and fix

`ParticleProfile._bin_chunk` deposits the weights inside its loop over fields, so the second field is divided by twice
the weight, the third by three times. It also never fills the array the standard deviation is worked out from.

The patch deposits the weights once, before the loop, and deposits `weight * value**2` for each field. A short
`_finalize_storage` turns that into a variance before the parent class goes on as usual.

- `yt/data_objects/profiles.py`: 24 lines added, 2 removed. One new test, for `ngp` and `cic`.
- Profiles without a weight take the same path as before.

**One thing the report does not say:** when yt hands over the particles in more than one chunk, the *first* field's
mean is wrong as well. In our three-chunk check it was off by up to 0.12, for a field with a spread of about 1.

## What to know before merging

- **Published numbers and plots may change.** Any weighted `ParticleProfile` or `ParticlePhasePlot` made with several
  fields in one call had wrong means from the second field on. The first field, or one field per call, was right, apart
  from the chunk case above.
- **Very small spreads are lost in round-off.** The standard deviation is `sqrt(<v**2> - <v>**2)`, as in yt's weighted
  projections. Values that are all equal give about 4e-08 of the mean instead of exactly 0. A true spread of 1 is off by
  0.0006 when the mean is a million, and is noise when the mean is a hundred million. `Profile2D` uses a running method
  without this limit; doing the same here means changing the compiled deposit functions.
- Bins that only received particles of weight zero still give NaN, as before. `Profile2D` leaves them empty.
- With `cic` a particle is shared between neighbouring bins, so the standard deviation is that of the shared-out values.
- The patch for #5608 in this collection changes the same function. The second of the two needs a small hand merge,
  in the test file.

## What this does not show

- Skipped tests are not passes. 12 of the 19 in the first run need sample data that was not downloaded.
- The rest of yt's test suite was not run. Image tests ran without comparing the images.
- No real MPI run: three ranks were simulated inside one process. All our synthetic datasets came as one chunk, so the
  chunk check hands three regions to the profile directly.
- One Python version on one platform. unyt 3.1.0 and 3.2.0 give the same result.
- The fix was written from a machine summary of the issue, not the reporter's own words.
- We did not look for an existing pull request. **Check that before sending.**

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person and no second agent has reviewed it, and
nothing has been sent to the project.

yt accepts AI-written patches on conditions (`CONTRIBUTING.rst`, "Generative AI Policy", and `AGENTS.md`):

- A person must own the change, be able to explain every line, and answer reviewers themselves. An agent may not open
  or comment on a pull request.
- The "AI Disclosure" section of the pull request template must be filled in. Here the box is "substantive generation".
- Commit messages must **not** mention AI: no co-author line, tool name or session link.
- Reviewers may put such patches behind others, and newcomers are encouraged not to use AI for code.

`ruff check` and `ruff format` report nothing on the two changed files. The other pre-commit checks were not run.
