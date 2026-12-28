# pynlme #7: FO/FOCE accept any `OptimFun` and ignore `TolFun`

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.12 --with pynlme==0.5.1 --with numpy==2.6.0 --with scipy==1.18.1 python check_patch.py

It runs the report's example on pynlme 0.5.1, then on a copy with `patch.diff` applied. (The files the patch changes in
`src/` are the same in 0.5.1 as on `main` at `ac498dcc5618`.)

| FO and FOCE, report's data | Before | After |
|---|---|---|
| `OptimFun="fminunc"` | accepted, same result as `"fminsearch"` | `NotImplementedError` |
| `OptimFun="not-a-solver"` | accepted, same result as `"fminsearch"` | `NotImplementedError` |
| `Options={"TolFun": 1e-2}` | ignored, same log-likelihood as the default | stops earlier (0.036 lower for FO, 0.0005 for FOCE) |
| neither option set | | byte-for-byte the same fit (`defaults_unchanged.py`, about 4 minutes) |

`docs/api_reference.md` says `"fminunc"` raises, lists `TolFun` for FO/FOCE, and says "Nothing is silently ignored."

**The project's own tests** (Python 3.12, Linux):

| | Before: passed / failed / skipped | After |
|---|---|---|
| All of `tests/` | 429 / 0 / 88 | 431 / 0 / 88 |
| Five nearest test files, `PYNLME_KERNELS=0` | 136 / 0 / 219 | 138 / 0 / 219 |
| `test_matlab_references.py --runslow` | 66 / 0 / 1 | 66 / 0 / 1 |

No existing test changed outcome (`python compare.py` recounts this from `outcomes.json`). The two extra passes are the
new test, once for FO and once for FOCE. Both fail without the fix.

## Cause and fix

- **`OptimFun`:** the check sat inside the branch for the MATLAB-style LME/RELME fit. It now runs for every `nlmefit` call,
  and the message names the value given.
- **`TolFun`:** `fit_first_order` received it, but gave L-BFGS-B a fixed `ftol` of 1e-13. It now passes `TolFun` on. The
  default for FO/FOCE is 1e-13, so fits that do not set it stay the same. The docs said 1e-6, which was never used; the
  patch corrects them and adds changelog lines.

## Please decide

- **Your unmerged branch `foce-outer-optimizer` (`4628a75`, 17 November) conflicts with this patch.** It makes COBYQA the
  FO/FOCE default, with fixed limits. On that branch both problems in the report remain. We merged the patch onto it, keeping
  both sides of the one conflict (a docstring): `OptimFun` is refused, but `TolFun` is again ignored by default, the new
  test fails, and "always use L-BFGS-B" in the message and docs is wrong. If that branch is the plan, take only the
  `OptimFun` half, and either give COBYQA a tolerance from `TolFun` or refuse it.
- **Results change for anyone who already sets `TolFun` with FO/FOCE.** They asked for a looser stop and now get it. On
  the test suite's orange and theoph data, the largest loss in log-likelihood against the default fit was 0.0008 at
  1e-8, 0.007 at 1e-6 and 0.19 at 1e-4 (`project_data_probe` in `result.json`). The report's other option is to refuse
  `TolFun` for FO/FOCE. We passed it on because the docs list it as supported, and because the project's own tests set it.
- **The `OptimFun` check also reaches `compat="r"` fits**, which ignored it too. This goes a little beyond the report.
- An explicit `OptimFun=None` or `TolFun=None` was ignored by FO/FOCE and is now an error, as it already is for LME.
- `OptimFun="fminsearch"` is still accepted for FO/FOCE, although they use L-BFGS-B. The docs now say so.

## What this does not show

- `TolFun` is a relative change here (`ftol` in SciPy). We did not check that it matches MATLAB's meaning for FO/FOCE.
- L-BFGS-B also stops on a fixed gradient limit (1e-7), so a `TolFun` below 1e-13 may change little.
- `TolX` still does nothing for FO/FOCE with the constant and exponential error models; the docs now say what it is for.
- `nlmefitsa` also takes `OptimFun` and `TolFun` without using them. That is not in the report and is unchanged.
- Skipped tests are not passes: the SUND tests (we could not install a `sund` wheel), those that need MATLAB or R, and the
  other slow tests did not run. The compiled kernels came from the 0.5.1 wheel; the Rust source is the same.
- One platform and one Python version.
- We read summaries of the issue and of the pull request list made by a page-reading model, not the pages themselves. On
  28 December they showed no comment and no pull request for this issue. Check again before sending.
- No person has reviewed this. A second AI agent re-ran the tests with the same counts and tried 15 more inputs
  (`python check_patch.py review_inputs.py`, same `uv` command): 4 were right before the patch, 15 after.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule on AI-written patches in the repository. `CONTRIBUTING.md` asks for a test with new behaviour, a clean
`ruff check src tests`, updated docs and a changelog entry: all done. It also asks for the tests to be run with and
without the kernels after changes to `first_order.py`: done on the five nearest files without them. It asks for the slow
checks when algorithms change: only the MATLAB references were run.
