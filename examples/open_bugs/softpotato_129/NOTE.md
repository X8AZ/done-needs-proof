# softpotato #129: `simulate_sweep` refuses a NumPy array of `values`

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with 'softpotato @ git+https://github.com/oliverrdz/softpotato@e67c4dcaf94f8e5ed729c5aef766b660a27e6bc5' --with numpy==2.4.6 --with scipy==1.18.1 --with matplotlib==3.11.2 python check_patch.py

It runs the report's sweep on `main` (`e67c4dcaf94f`), then on a copy with `patch.diff` applied.

| `values` | Before | After |
|---|---|---|
| The five scan rates as a list | 5 results | 5 results |
| `np.linspace(0.2, 1, 5)` | **`TypeError`** | the same 5 results |

**The project's own tests** (the whole suite, `pytest`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 748 | 0 | 0 |
| After | 749 | 0 | 0 |

No test changed outcome. The extra pass is the new test, which fails without the fix. `python compare.py` recounts this
from `outcomes.json`.

## Cause and fix

`simulate_sweep` checks `isinstance(values, Sequence)`, and a NumPy array is not a `Sequence`.

A 1D array is now turned into a list with `values.tolist()` before that check, as `techniques/pulse.py` already does for
its `potentials` and `sample_times`. The rest of the function is unchanged. The
patch also updates the type hints, one docstring line and the error message, and adds one test and a changelog entry.

A wider check: add `other_inputs.py` to the end of the command above. Integer, `float32`, one-element and strided arrays
work. An empty array raises `ValueError`, as an empty list does. 2D and 0D arrays, strings and generators still raise
`TypeError`. `plot_sweep` and `analyze_randles_sevcik` give the same labels and the same `D` for an array as for a list.

## Two things to decide

- **The result is still a dictionary.** The issue, as we read it, expects a list of results. The docstring promises a
  dictionary keyed by each value when a function and `values` are given, and an existing test checks that. The patch
  keeps it.
- **The function and the keys get plain Python numbers**, not NumPy ones, because of `tolist()`. Looking up a result with
  an element of the array still works. A function that calls a NumPy method on its argument (`v.round(2)`) fails with
  `AttributeError` for an array but works for `list(array)`; a masked element arrives as `None`, and `datetime64[ns]`
  values arrive as integers (`review_inputs.txt`). `list(values)` in place of `values.tolist()` would keep NumPy types.

## What this does not show

- An array of *techniques* (the first argument) is still refused. The issue does not ask for it.
- A pandas `Series` as `values` was not tried. It is not a NumPy array, so the patch does nothing for it.
- The test suite ran on one platform and one Python version (3.13). On Python 3.10 with numpy 1.23.5 only `reproduce.py` and
  `review_inputs.py` were run; both pass with the patch.
- We read the issue through a page-reading model, not word for word. The patch was written without seeing the fix the
  issue suggests. The reviewer saw a summary of it: accept an `np.ndarray` with `ndim == 1` and `size > 0`, or any
  non-string iterable. The patch does the first; generators and other iterables are still refused.
- The CI also runs the tutorial notebooks and builds the docs. We did neither.
- No person has reviewed this. A second AI agent re-ran everything in a fresh clone, tried 17 more inputs
  (`review_inputs.py`), left the patch as it was and corrected this note.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

`CONTRIBUTING.md` welcomes AI-assisted patches, with conditions:

- the person who sends it is the author of record, and must have read, understood and checked every line. **Not done yet**;
- name the AI tool in the pull request or in an `Assisted-by:` commit trailer;
- `pytest`, `ruff check .` and `ruff format --check .` pass. They do, and so does `mypy src`, which the CI also runs;
- a changelog entry under `[Unreleased]`. It is in the patch;
- the pull request template filled in, including its AI disclosure and the sender's confirmation of having verified every
  line. **Not done yet**.

The project's owner opened this issue and may fix it at any time, so look at the issue again before sending.
