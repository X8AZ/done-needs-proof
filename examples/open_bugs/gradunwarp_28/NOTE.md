# gradunwarp #28: the default intensity correction mixes up the x and y derivatives

**Check it in two minutes** (needs `uv` and `git`; installs gradunwarp from `master` at `da4ceba7`):

    uv run --no-project --python 3.12 --with pytest \
      --with "gradunwarp @ git+https://github.com/Washington-University/gradunwarp@da4ceba7c16c8db2b53846bd455b53b24f840447" \
      python check_patch.py

It runs `reproduce.py` on `master`, then on a copy with `patch.diff` applied:

| | Before | After | Right answer |
|---|---|---|---|
| The report's call (x, y, z stretched by 1.1, 1.2, 1.3) | **1.274** | 1.716 | 1.716 |
| The same field through `Unwarper.run()`, image of ones, interior | **1.274** | 1.716 | 1.716 |
| Total intensity of a blob, after / before unwarping, same field | **0.744** | 1.002 | 1 |
| The same with a curved (third-order) field | **1.035** | 0.999 | 1 |

The last two rows do not depend on how the Jacobian is computed: the correction is there to keep the total.

**The project's own tests** (`pytest gradunwarp`, all of it, Python 3.12, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 2 | 0 | 0 |
| After | 3 | 0 | 0 |

The third is the new test, which fails on the old code. Add `suite` to the end of the command to run this again (90 s).
The two existing tests never check a Jacobian other than 1, so they say little about this change; the table above and
the section on other inputs say more.

## Cause and fix

`eval_spharm_grid` samples the field on `np.meshgrid(vec, vec, vec)`, where y varies along axis 0 and x along axis 1
(`g_rcs2xyz`, just below it, says the same). `np.gradient` returns derivatives in axis order, so the first one is d/dy.
`eval_siemens_jacobian_mult` named it d/dx. The patch swaps the names, and the two spacings with them, on 3 lines and
adds a comment. One test is added in `test_regression.py`: a linear field with nine different derivatives, compared
with `np.linalg.det`.

## What to know before merging

- **Corrected intensities will change** for everyone who does not pass `-n`. How much depends on the coil. We have no
  real coefficient file. With the dummy one in your tests, within 100 mm of the centre, the correction averages 0.0061
  and the error before the patch averages 0.0064: as large as the correction itself.
- **Positions do not change** (from reading the code). The Jacobian is not used for the unwarped coordinates or for `fullWarp_abs.nii.gz`.
- **The same three lines are in release 1.2.3.**
- **Other inputs.** Add `other_inputs` to the end of the command (1 minute). On 200 random smooth fields, with grids of
  unequal shape and spacing, 199 were wrong by more than 2 %; after the patch none is, and the largest error is 0.1 %.
- **Seen, not fixed: `-w` is wrong on every other slice.** `vjacdet_lps = 1. / vjacdet_lps` sits inside the loop over
  slices, so it flips back and forth. With the field above, an image of ones gives 1.274, 0.785, 1.274, 0.785, ... on
  `master` and 1.716, 0.583, 1.716, 0.583, ... with this patch, where every slice should be 0.583. To see it, run
  `warp_slices.py` in place of `check_patch.py`. It is a separate fault and may be known already.
- Open pull request #30 is said to change when this step runs. We did not read it; the two could conflict.

## What this does not show

- No scanner data and no real coil coefficients: every field here is made up, though the right answers are exact.
- One platform and Python 3.12. The CI also covers 2.7 and 3.6 to 3.11.
- Only the default linear interpolation was run.
- We read the issue through a page-reading model, not word for word. It says the issue suggests a fix; that text was not
  in what we saw. The title names the cause, so the diagnosis is the reporter's.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person has reviewed it, and nothing has been sent to
the project. The repository has no contribution guide and says nothing about AI-written patches; its CI runs only the
tests and the package build.
