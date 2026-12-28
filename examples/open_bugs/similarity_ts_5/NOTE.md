# similarity-ts #5: `kl_divergence` returns nan for finite data with duplicate samples

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with 'similarity_ts @ git+https://github.com/alejandrofdez-us/similarity-ts@8db2ac4f726be5d02c461c09212cb5bd6018d05f' --with numpy==2.5.5 --with scipy==1.18.1 python check_patch.py

It runs three inputs on `main` (`8db2ac4f726b`), then on a copy with `patch.diff` applied:

| Input | `kl`, `js` before | `kl`, `js` after |
|---|---|---|
| The report's three samples | **nan, nan**, 6 warnings | 0.405465, 0.405465, no warning |
| 999 equal readings and one 0.0005 away, against 50 spread-out ones | **nan, nan**, 2 warnings | 6.235761, 5.740899, no warning |
| Three equal samples | 0.405465, 0.405465, 6 warnings | 0.405465, 0.405465, no warning |

In the whole tool, a window of `ts1` that scores nan can never be selected:

- With `window_selection_metric='kl'` and a nearly flat `ts1`, every window scores nan and the run ends with "Both samples
  must be consistent in shape." After the patch it gives a value (`other_inputs.py`, same command).
- If only part of `ts1` is flat, there is no error, only a wrong choice. For a nearly flat `ts2`, 11 of 31 windows score nan
  and the tool picks a window with a wave in it. After the patch it picks a flat one (`review_inputs.py`, same command).

**The project has no tests**, so there is no suite to compare with. Instead, the eight scripts in `usage_examples` were
run before and after with a fixed seed: same exit codes, same printed output, same number of figures. They use random
data without duplicates, so they show that nothing else broke, not that the fix is right.

## Cause and fix

The report blames the division by zero. That is only a warning: with three equal samples the division happens and the
result is still finite. The nan comes one step later. Zero distances are replaced by `eps`, and to make up for it a small
amount (`pr`, `ps`) is taken off every other distance. If a distance is smaller than that amount it goes negative, and its
logarithm is nan (if exactly equal, the result is infinite). The amount grows with the share of duplicates: in the second
row above it is 0.000999, larger than the 0.0005 distance.

The patch treats a distance that is no larger than the amount like a zero one, and guards the division: four lines
changed and one comment added in `src/similarity_ts/metrics/kl.py`. It also adds `tests/test_kl.py` (standard `unittest`,
one test, the first in the repository). The test fails without the fix, and still fails, on the invalid
logarithm, if only the division is guarded.

## What changes for other data

`other_inputs.py` compares old and new on 6,000 random inputs at scales from 1e-8 to 1000:

| Data | Same value | nan or infinite before, finite after | Finite before, different after |
|---|---|---|---|
| No duplicates | 2,000 | 0 | 0 |
| Rounded to a grid | 1,553 | 447 | 0 |
| 95% of samples equal | 1,258 | 136 | 606 |

In all 606 the old code had divided one negative distance by another, which happens to give a positive number. Those old
values were accidents, but they were finite and they do change, by 0.66 at most in this run.

Because flat windows are no longer skipped, the window chosen by `kl` or `js` can also change on such data.

## For the maintainer to decide

- The report accepts either a finite value or a clear, documented `ValueError`; it proposes no code. This patch
  gives a finite value, because the code already replaces zero distances by `eps`.
- The amount taken off comes from a recipe for probabilities, which must add up to 1. Distances need not. Dropping
  `pr` and `ps` would be simpler, but would also change results that are fine today.

## Seen on the way, not fixed here

- `kl_divergence_univariate` has the same weakness: 30,000 samples, all but one equal, against 30,000 evenly spread ones
  with 100 bins (what `js` uses) give nan.
- `kl_divergence` with a single sample in `x` raises `ZeroDivisionError`.
- The t-SNE plot fails with scikit-learn 1.10.0, which no longer accepts `n_iter`.

## What this does not show

- That the finite values are smooth. A distance a hair above the amount taken off still leaves almost nothing, as before:
  with two equal samples and a third at that point, `kl` is 24.0, against 12.2 exactly at the amount and 12.0 at
  twice the amount.
- That the finite values are good estimates. `eps` is a fixed 0.000001 whatever the scale of the data, so with many
  duplicates or very small numbers the result depends on that choice.
- Any other platform or Python version than 3.13 on Linux.
- The issue was read only through a page-reading model's summaries, not in its own words.
- A second AI agent checked this in a fresh environment and tried 18 more inputs (`review_inputs.py`). No person has
  reviewed it.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The project has no contributing guide and says nothing about AI-written patches. The licence is MIT. There are no
automatic checks on pull requests. The last commit is from December 2024, so a reply may take time. On 28 December 2026
the issue was open and no pull request for it was found. **Check again before sending.**
