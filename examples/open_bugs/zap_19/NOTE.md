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

## Cause and fix

`Zap.__init__` turns the region's two wavelengths into slice numbers. If the cube starts after them the numbers are
negative, and numpy counts negative numbers from the end of the array, so other slices are blanked. The patch cuts the
range at the first slice, and sets `notch_limits` to `None` when the whole region lies before the cube. The output step
now tests `notch_limits` instead of the mode. It changes 18 lines in `src/zap/zap.py` (10 added, 8 removed), and adds one
test and a `CHANGELOG` entry.

It also rounds down (`np.floor`) where the old code rounded towards zero. The two differ only for negative numbers.
Without that, a cube starting less than one slice after the region would lose its first slice.

## For the maintainers to know

- `notch_limits` can now be `None` for an AO cube. Code outside zap that unpacks it would have to allow for that.
- The log still says "Cleaning laser region for AO" when the cube holds none of the region.
- Not touched: the limits are in Å, but they are compared with the header's own unit. An AO cube in nm (`CUNIT3 = "nm"`)
  covering the region is never masked, with or without this patch.

## What this does not show

- All the AO cubes are made-up noise. No real AO cube was tried; the real cube in the project's tests is not AO.
- That only the right slices are blank says nothing about how good the sky subtraction is on a short section.
- Not run: `SVDoutput` with a mask or an SVD from another cube, `contsubfits`, more than one process on AO sections other
  than in the new test.
- One Python version on one platform (3.13, Linux).
- The issue was read through a summary by a page-reading model, not word for word. It says the issue proposes a fix but
  not which, so this patch may differ from it.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

No policy on AI-written contributions, and no contribution guide, was found in the repository. Its pre-commit file asks
for `ruff`: version 0.16.0, the pinned one, reports nothing on `src` and `tests`. The other hooks were not run. The
project's workflow runs the tests on Python 3.11 to 3.14 for every pull request.
