# zap #19: on part of an AO cube, the notch filter mask lands on the wrong slices

**Check it** (needs `uv` and `git`; took 25 to 45 s here on a busy machine):

    uv run --no-project --python 3.13 --with 'zap @ git+https://github.com/musevlt/zap@ce7f52673f4b104fc5adb4037d12fd72057bf601' --with numpy==2.5.5 --with astropy==8.0.3 --with scipy==1.18.1 --with scikit-learn==1.10.0 python check_patch.py

It runs `zap.process` on made-up cubes with `master` (`ce7f52673f4b`), then with a copy that has `patch.diff` applied, and
lists the slices that are all NaN in the output. The region is 5805 to 5966 Å (`WFM-AO-N`).

| Cube | Blank before | Blank after |
|---|---|---|
| Starts at 7000 Å, past the region (the report) | **130 valid slices**, 7805 to 7966.25 Å | none |
| Starts at 5900 Å, inside the region (the report) | **none** | the 53 slices of the region |
| Covers the region; ends inside it; ends before it; not AO | right | right, output identical byte for byte |
| 300 random cubes in the three AO modes (opened only, not processed) | 130 wrong | 0 wrong |

The first two rows give the same slices with `cftype="fit"`. The script from the issue was also run as given, on its
40 x 40 cube: 130 slices lost before, none after.

**The project's own tests** (the whole suite, 2 tests): 2 passed before, 5 passed after. No test changed outcome. The
three extra passes are the new test's cases; without the fix, two of them fail. `python compare.py` recounts this from
`outcomes.json`.

**A second agent's inputs**, none of them above: add `review_inputs.py` to the end of the command. 19 runs: all three
AO modes, a mask, an SVD from another cube, three processes, the sky cube, `reprocess`, `contsubfits`, a shifted reference
pixel. 17 were wrong before, 0 after. After the patch, all 9 sections past the region give the same bytes as the same data
without the AO mode.

## Cause and fix

`Zap.__init__` turns the region's two wavelengths into slice numbers. If the cube starts after them the numbers are
negative, and numpy counts negative numbers from the end of the array, so other slices are blanked. The median continuum
filter splits the cube at the same numbers, so the slices that are kept change too: starting at 5967.3 Å, no slice was
lost but 699 of 700 had values off by more than 0.01 (noise of 1). The patch cuts the
range at the first slice, and sets `notch_limits` to `None` when the whole region lies before the cube. The output step
now tests `notch_limits` instead of the mode. It changes 18 lines in `src/zap/zap.py` (10 added, 8 removed), and adds one
test and a `CHANGELOG` entry.

It also rounds down (`np.floor`) where the old code rounded towards zero. The two differ only for negative numbers.
Without that, a cube starting less than one slice after the region would lose its first slice.

**The reporter proposed this approach in the issue**: clip the numbers, skip the region when it is outside the cube, test
`notch_limits is not None`. The credit is theirs. Two differences: this patch leaves the upper end alone, because numpy
already cuts it, and it does not guard the continuum filter against an empty first part, because scipy's filters accept
one (tried on 1.10.1, 1.13.1, 1.15.3, 1.16.3 and 1.18.1).

## For the maintainers to know

- A cube that lies wholly inside the region has nothing to clean and now always stops with scikit-learn's
  `ValueError: Input X contains NaN`. Before, some did and some ran on with the wrong slices blanked (30 and 60 slices from
  5850 Å). A clearer message may be wanted.
- `notch_limits` can now be `None` for an AO cube. Code outside zap that unpacks it would have to allow for that.
- The log still says "Cleaning laser region for AO" when the cube holds none of the region.
- Not touched: the limits are in Å, but they are compared with the header's own unit. An AO cube in nm (`CUNIT3 = "nm"`)
  covering the region is never masked, with or without this patch.

## What this does not show

- All the AO cubes are made-up noise. No real AO cube was tried; the real cube in the project's tests is not AO.
- That only the right slices are blank says nothing about how good the sky subtraction is on a short section.
- One Python version on one platform (3.13, Linux).
- The issue was read through summaries by a page-reading model, not word for word, so the comparison with the reporter's
  proposal may miss a detail. On 28 December 2026 it had no comment and no linked pull request, and the project had no
  open pull request.
- A second AI agent, which did not write the patch, re-ran the tests both ways and added `review_inputs.py`. No person has
  reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

No policy on AI-written contributions, and no contribution guide, was found in the repository. Its pre-commit file asks
for `ruff`: version 0.16.0, the pinned one, reports nothing on `src` and `tests`. The other hooks were not run. The
project's workflow runs the tests on Python 3.11 to 3.14 for every pull request.
