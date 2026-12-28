# fxpmath #113: `np.where`, `np.any`, `np.argmax` and others fail or return an `Fxp`

**This fixes the wrong return kinds, not the last item of the issue** (constants in `a * 0.3` and `np.add(a, 0.3)`).

**Check it** (needs `uv`, `git` and github.com; under a minute):

    uv run --no-project --python 3.13 --with numpy==2.6.0 python check_patch.py

It fetches `develop` (`ac21f999a486`), runs the report's calls, applies `patch.diff` and runs them again.

| `x = Fxp([0, 3, 0, 2], True, 16, 0)` | Before | After |
|---|---|---|
| `np.where(x)` | `TypeError` | `(array([1, 3]),)` |
| `np.shape(x)` | `TypeError` | `(4,)` |
| `np.any(x)` | `OverflowError` | `True` |
| `np.argmax(x)` | `Fxp` 1 | `int64` 1 |
| `np.argsort(x)` | `Fxp` [0 2 3 1] | integer array [0 2 3 1] |
| `np.flatnonzero(x)` | `Fxp` [1 3] | integer array [1 3] |

**The project's own tests** (`pytest tests`): 218 passed before, 219 after, none failed or skipped. No test changed
outcome. The extra one is the new test, which fails without the fix. `python compare.py` recounts this from
`outcomes.json`.

**More calls** (the same command with `--more`): 87 calls on ten kinds of `Fxp` (integer, fractional, over 64 bits, complex,
scalar, 2-D and four array settings), 870 in all.

- 517 give the same result or the same error as before.
- 241 raised an error and now return a plain result. It is what NumPy gives on the same values, except eight calls with
  `array_op_method = 'raw'` (see below) and `np.may_share_memory`, where a copy is compared.
- 112 returned an `Fxp` and now return a plain index or count. They come from the 13 functions named in the patch.

## Cause and fix

An np function that fxpmath does not implement itself goes through `_wrapped_numpy_func`, which turned every result into an
`Fxp`. The patch adds 9 lines there: tuples, booleans, and the results of 13 named index and count functions are returned
as they are. The names are needed because an index and an integer-valued result such as `np.maximum(x, 1)` have the same
NumPy type. For tuples it follows the rule the changelog gives for `np.nonzero` (#108). It also adds a changelog line and
one test.

## For the maintainer to know

- **Code that used the `Fxp` from `np.argmax(x)` and the like will break**, for example `np.argmax(x).val` or
  `np.argmax(x)()`. That is what the issue asks for.
- `array_op_out` and `array_op_out_like` no longer apply to these results. An explicit `out=` still does, so
  `np.any(x, out=some_fxp)` still raises `OverflowError`.
- **Tuples that hold values come back as plain arrays, not `Fxp`**: `np.modf`, `np.divmod`, `np.meshgrid`,
  `np.unique(x, return_index=True)`. They raised `TypeError` before. The issue asks for plain tuples of
  indices, booleans and shapes and does not say what a tuple of values should be, so you may want `Fxp` here.
- **With `array_op_method = 'raw'`, comparisons that raised now answer on raw values.** For `x` = [1.25, -0.5, 0, 0.5] with
  2 fractional bits, `np.greater(x, 1)` is `True` for 0.5 and `np.allclose(x, [1.25, -0.5, 0, 0.5])` is `False`. This
  follows the documented meaning of the setting, and `array_output_type = 'array'` already did it, but it is an answer
  where there was an error. The default setting (`'repr'`) is right. `check_patch.py --review` shows both.
- **Constants are left alone.** Making `np.add(a, 0.3)` follow `op_input_size` would change numbers people get today
  ([1.55, -0.2] would become [1.5, -0.25] with the default setting). That is your decision.
- An index or count function that is not on the list still returns an `Fxp`, for example `np.bincount` and
  `np.linalg.matrix_rank`.
- Still failing, before and after: `np.concatenate([x, x])`, `np.stack` and `np.lexsort` (`RecursionError`), and
  `np.array_repr` and `np.result_type` (`ValueError`).

## What this does not show

- The full suite ran on Linux only: Python 3.14 with NumPy 2.6.0 (above), and Python 3.9 with NumPy 1.26.4, the oldest
  supported, also 218 passed before and 219 after (`python compare.py outcomes_numpy126.json`).
- The benchmarks were not run.
- The issue was read through a page-reading model, not word for word.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. A second AI agent re-ran the tests and tried to break the
patch; it corrected this note, not the code. No person has reviewed them, and nothing has been sent to the project.

`CONTRIBUTING.md` has no rule on AI-written patches. It asks for a test in `tests/test_issues.py` named after the issue
and version, and a changelog entry; both are in the patch. It also asks for a version bump. **Not done**: `develop` is at
`0.5.0-dev2`, and the guide only describes release candidates. The pull request should link #113 without closing it, because
the constants item stays open.
