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

**The reporter, GitHub user suaratio, found both mistakes and wrote the main line of this fix in the issue.** The patch uses
that line, passes `window` by name and adds a test. Two mistakes in `filter_hills`:

1. `check_large_hills` writes its flags by position in `large_peaks`. `filter_hills` used those positions as hill
   numbers. The fix looks the hill numbers up: `large_peaks[to_remove.nonzero()[0]]`.
2. `window` was passed by position and landed in `large_peak`, which is never read, so the window was always 1. The fix
   passes `window=window`.

That is three added lines (one a comment) and two removed in `alpharaw/feature/hills.py`, plus a new
`tests/unit/test_hills.py` with one test in two cases. `ruff` passes at the versions in `.pre-commit-config.yaml`.

**Results will change.** With default settings `find` now drops flat background hills it used to keep, and keeps hills it
used to drop. Anyone who sets `hill_smoothing` to something other than 1 will see that setting reach this step for the
first time.

**On a real file** (the 564 MS1 spectra of pymzML's public test file `BSA1.mzML`, default settings), 668 hills should go.
Before the patch 668 went, but only 177 of them were the right ones. After it, exactly the right 668 went. Features found:
2,250 before, 2,322 after.
`review_real_file.txt` has this and four other smoothing settings. Whether the extra features are real peptides was not checked.

A wider check: add `other_inputs.py` to the end of the command above.

- 300 random sets of hills against a separately written version of the rule: 227 wrong before, none after.
- The whole feature finder on made-up spectra, built so that the bug hits a peptide's second isotope peak. Before, it
  loses that peak and finds no feature. After, it finds the 2+ feature with all three isotope peaks.
- `review_inputs.py`, 12 more cases by a second agent: 8 wrong before, none after.

## Seen on the way, not fixed here

`remove_duplicate_hills` returns `hill_ptrs_new[:c]` for `c` hills, but `c` hills need `c + 1` bounds. The last hill,
which is the shortest, is always lost: three separate hills in, two out.

## What this does not show

- The report's real-data numbers (32,272 features before, 32,284 after) were not re-run. The one real file used here is a
  small one from another instrument, an LTQ Orbitrap XL.
- One Python version on one platform.
- AlphaPept's `feature_finding.py` has the same two mistakes on its `master` branch, as the report says. This patch does not
  touch it.
- The issue was read through a page-reading model, not directly.
- No person has reviewed this. A second AI agent, which did not write the patch, re-ran the example and all the tests in a
  new copy and tried to break it. Its findings are under "review" in `result.json`.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The project says nothing about AI-written patches. The README welcomes pull requests from a new branch, asks for the
pre-commit checks to pass, and points to a contributor licence agreement, `misc/CLA.md`. **Whoever sends this should read
that agreement first**: it asks contributors to state that they are the sole author, and to identify anything written by
someone else. This patch is AI-written and its main line is the reporter's, so both need saying, and suaratio needs credit.

On 28 December 2026 the issue was open and no pull request for it was found. **Check again before sending.**
