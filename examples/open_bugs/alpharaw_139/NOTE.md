# alpharaw #139: `filter_hills` removes the wrong hills

**Check it in two minutes** (needs `uv` and `git`; run it in this folder):

    uv run --no-project --python 3.9 --with 'alpharaw @ git+https://github.com/MannLabs/alpharaw@46e5f4c7f576ebcdd8fdf040c4a6b80793d58649' --with numpy==1.26.4 --with numba==0.59.1 --with pandas==2.2.2 python check_patch.py

It runs `reproduce.py` on `main` (`46e5f4c7f576`), then on a copy with `patch.diff` applied:

| Case | Hills that should stay | Before | After |
|---|---|---|---|
| The report's example: hill 5 is flat | 0, 1, 2, 3, 4 | **0, 2, 3, 4, 5** | 0, 1, 2, 3, 4 |
| `window=3`, one hill with a high start | 0 | **none** | 0 |

**The project's own tests** (all unit tests and all 8 notebooks in `tests/run_tests.sh`, Python 3.9, pinned requirements,
Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 21 | 4 | 0 |
| After | 23 | 4 | 0 |

No test changed outcome. The two extra passes are the two cases of the new test; both fail without the fix.
`python compare.py` recounts this from `outcomes.json`.

**These existing tests say little about the fix.** The four failures are notebooks that need .NET or a download this
machine could not make. One of them, `feature_finding.ipynb`, is the only existing test that reaches `filter_hills`, and
it stopped before that cell. Please let your CI run it. The cell displays the result and asserts nothing.

## Cause and fix

Two mistakes in `filter_hills`, both named in the report:

1. `check_large_hills` writes its flags by position in `large_peaks`. `filter_hills` used those positions as hill
   numbers. The fix looks the hill numbers up: `large_peaks[to_remove.nonzero()[0]]`.
2. `window` was passed by position and landed in `large_peak`, which is never read, so the window was always 1. The fix
   passes `window=window`.

That is three added lines (one a comment) and two removed in `alpharaw/feature/hills.py`, plus a new
`tests/unit/test_hills.py` with one test in two cases. `ruff` passes at the versions in `.pre-commit-config.yaml`.

**Results will change.** With default settings `find` now drops flat background hills it used to keep, and keeps hills it
used to drop. Anyone who sets `hill_smoothing` to something other than 1 will see that setting reach this step for the
first time.

A wider check: add `other_inputs.py` to the end of the command above.

- 300 random sets of hills against a separately written version of the rule: 227 wrong before, none after.
- The whole feature finder on made-up spectra, built so that the bug hits a peptide's second isotope peak. Before, it
  loses that peak and finds no feature. After, it finds the 2+ feature with all three isotope peaks.

## Seen on the way, not fixed here

`remove_duplicate_hills` returns `hill_ptrs_new[:c]` for `c` hills, but `c` hills need `c + 1` bounds. The last hill,
which is the shortest, is always lost: three separate hills in, two out.

## What this does not show

- No real mass spectrometry file was used. The report's real-data numbers (32,272 features before, 32,284 after) were not
  re-run.
- One Python version on one platform.
- The report says AlphaPept has the same code. That was not checked.
- The issue was read only through a page-reading model's summary. The summary says the issue suggests a fix but does not
  quote it. The report's title names the cause, so this patch may well match that suggestion. If so, credit the reporter,
  Hayoung-hiro.
- No second agent and no person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The project says nothing about AI-written patches. The README welcomes pull requests from a new branch, asks for the
pre-commit checks to pass, and points to a contributor licence agreement, `misc/CLA.md`. **Whoever sends this should read
that agreement first**: it asks contributors to state that they are the sole author, and to identify anything written by
someone else. An AI-written patch that may match the reporter's suggestion needs an open word on both.

On 28 December 2026 the issue was open and no pull request for it was found. **Check again before sending.**
