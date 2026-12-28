# discovery #268: `hd_orfa` is NaN for coincident pulsars, and one pair's value depends on the others

**Check it in two minutes** (needs `uv` and `git`; installs the released 0.6.0 wheel, fetches three pulsar files from
your repository, 0.8 MB, compiles nothing):

    uv run --no-project --python 3.13 --with discovery-pulsar==0.6.0 --with jax==0.12.2 python check_patch.py

It runs `reproduce.py` on 0.6.0 as released, then on a copy with `patch.diff` applied:

| | Before | After |
|---|---|---|
| `hd_orfa([1, 0.3])` | [**nan**, -0.1387] | [1, -0.1387] |
| `hd_orfa`, one pair 1.4 arcmin apart | **0.999999** | 0.499999 |
| `hd_orfa`, the same pair next to a distant one | 0.499999 | 0.499999 |
| `OS.scramble` snr, two pulsars at one position | **nan** | -0.19 |
| `OS.scramble` os, three pulsars within 2 arcmin | **-2.9e-27** | -5.7e-27 |
| `OS.scramble` at the real positions | os -2.7e-28, snr -0.013 | the same |
| `monopole_orfa` of two pairs | **one number** | one number per pair |

The expected values are not ours: they come from `hd_orf`, `monopole_orf` and `dipole_orf`, the two-position functions
already in `signals.py`. On your default branch (`e337c964a43c`) the script prints the same lines, before and after.

**The project's own tests** (the default suite, as in CI, plus `tests/test_optimal.py` with its integration tests;
Python 3.13, Linux, CPU):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 1754 | 0 | 0 |
| After | 1760 | 0 | 0 |

No test changed outcome. The six new passes are one new test, for three functions and both kernels. All six fail without
the fix. `python compare.py` recounts this from the outcome of every test, in `outcomes.json`.

## Cause and fix

At z = 1, `hd_orfa` computes `0 * log(0)`, which is NaN. The same-pulsar term was added with `allclose(z, 1.0)`. That
gives one yes or no for the whole array, and its tolerance also accepts different pulsars up to about 0.26 degrees apart.

The patch decides pair by pair, in all three functions, and accepts only rounding error: `|1 - z|` up to 8 times the
float precision, about 0.012 arcsec. It changes 14 lines of `optimal.py` (10 added, 4 removed) and adds the test.

## What to know before merging

- **Who is affected:** anyone scrambling positions so that two pulsars coincide, listing a pulsar twice, or using
  only pulsars very close together. The closest two of the 67 NANOGrav pulsars in `data/` are about 1 degree apart, so
  ordinary results do not change.
- **The tolerance is a choice.** A unit vector times itself missed 1 by at most 2.5 times the float precision in 400,000
  random cases (`self_dot.py`). Positions rounded to fewer digits, or taken from two different timing solutions, may count as different
  pulsars and get 0.5 instead of 1.
- Two real pulsars at one position, such as a double pulsar, get 1, not 0.5. `hd_orf` does the same.
- `monopole_orfa` now returns an array for an array. Code that relied on getting a single number would notice.
- z clearly above 1, from vectors that are not unit length, still gives NaN from `hd_orfa`.

## What this does not show

- `tests/test_optimal.py` is the only test file that touches this code, so the other passes say little about the fix.
- 20 tests marked `integration`, in other files, were not run. Neither were macOS, GPUs, or your oldest supported
  versions, which your CI does test.
- `OS.Q` and `OS.opQ` use the same functions but were not run with coincident pulsars.
- We worked from a summary of the issue, not the issue page. The issue suggests a fix of its own, which the summary does
  not show, so we have not compared the two.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. No person has reviewed it yet, and
nothing has been sent to the project.

The repository has no contribution guide and no rule about AI-written patches that we could find: only a code of conduct,
which asks for respect in pull requests. The issue itself came from an AI-assisted review. No maintainer has replied to it
yet, so asking there first would be polite. We did not run the project's pre-commit hooks.
