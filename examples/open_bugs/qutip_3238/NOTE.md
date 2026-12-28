# QuTiP #3238: `UL_transform` depends on where the coupling strength is written

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.13 --with qutip==5.4.0 --with numpy==2.4.6 --with scipy==1.16.3 python check_patch.py

It runs the report's example with the report's library versions, then again with `patch.diff` applied. The excited
population should be the same in both columns, and near the theoretical 0.11920:

| alpha | before: in the operator | before: in the bath | after: in the operator | after: in the bath |
|---|---|---|---|---|
| 1 | 0.12228 | 0.12228 | 0.12168 | 0.12168 |
| 1e-3 | 0.12228 | **0.12466** | 0.12179 | 0.12179 |
| 1e-7 | 0.12232 | **0.22256** | 0.12202 | 0.12202 |
| 1e-10 | 0.11769 | **IndexError** | 0.11717 | 0.11717 |

The script uses the 5.4.0 release because the two files the patch changes are identical there and on `master`
(`6c23714c89c6`); it checks that first.

**The project's own tests**, `tests/solver` (without `heom`) and `tests/core/test_environment.py`:

| | Passed | Failed | Skipped | Expected failures |
|---|---|---|---|---|
| Before | 2144 | 2 | 64 | 6 |
| After | 2147 | 2 | 64 | 6 |

No test changed outcome. The same two fail in both: `test_steadystate.py::test_qubit`, `dense` and `csr` with
`power-gmres_perm`, where scipy's `gmres` does not converge. The three extra passes are the new test at three strengths;
all three fail without the fix. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

The reporter already suspected the absolute tolerance, and that is the cause. The default method integrates the bath's
jump correlator up to a cutoff, `tMax`: the last time at which the correlator is above `atol + rtol * max`. The
default `atol` was `1e-4`, an absolute number, while the correlator shrinks with the square root of the coupling
strength. So a weaker bath got an earlier cutoff, and one that is weak enough had no point above the limit at all,
hence the `IndexError`.

The patch makes the default `atol` 0 in the three places it is set: `JC_options`, and the `jump_correlator_function` of
`BosonicEnvironment` and `DrudeLorentzEnvironment`. The cutoff then depends on the bath's shape only. The rest of the
patch is the docstrings and guide that state the default, one test and the changelog entry: 30 lines added, 8 removed.
The entry is named after the issue; the project wants the pull request's number there.

A wider check, `other_inputs.py` (add its name to the end of the command above), compares the default method with
QuTiP's `"eigen"` method, which has no such cutoff, for 8 baths at 6 strengths. Before, the error changed with the
strength by more than 2 points in 15 of the 48 settings, up to 163%, and 2 more raised `IndexError`. After, none.

**Second check:** another AI agent, which did not write the patch, re-ran the tests both ways in a fresh environment
(same outcome for every test) and tried 15 more weakly coupled inputs, in `review_inputs.py`: 14 were more than 3% off or
raised before, none after. They include two baths at different temperatures, a driven qubit, time evolution with
`ulmesolve`, and the report's qubit at strength 1 with all energies a thousand times smaller (29.80% before, 0.67% after).

## For the maintainer to decide

- **This changes a documented default**, so results at ordinary strengths move slightly too (0.12228 to 0.12168 at
  alpha 1). The guide does say that the cutoff is a rough estimate worth checking. We treat this as a bug because the
  result was wrong without a warning, and wrong only because of the units chosen for the bath.
- **Weakly coupled baths take longer**, because they are now integrated over their full range. In `cutoff_and_time.txt` a
  driven qubit with a narrow bath at strength 1e-4 went from 0.3 s to 7.3 s; an Ohmic one stayed at 0.4 s.

## What this does not show

- Anyone who passes `atol=1e-4` themselves still gets the old behaviour.
- The remaining 2% error at alpha 1 is from the default `rtol` of 1e-3, not from this bug; the report's `rtol` of 1e-5
  gives 0.1192. For the two super-Ohmic baths in `other_inputs.py` that error is 9 to 11%, before and after.
- Below about alpha 1e-9 a second absolute tolerance starts to matter, the one of the ODE solver. It affects both ways
  of writing the problem equally (0.11717 in the last row) and can be set with `convolution_ODE_options`. Not changed.
- Sub-Ohmic baths (`s < 1`) at a temperature above 0 are wrong before and after, at every strength tried: their power spectrum is
  infinite at frequency 0. In the settings tried, the patch changes which wrong answer appears: for `s=0.9` a wrong
  population (0.38, theory 0.12) became a `ValueError`, for `s=0.7` at strength 1 a `ValueError` became a wrong population. A separate bug.
- The option `conv_tol` is an absolute tolerance too. It is off by default; set to 1e-4 at strength 1e-8, it still gives a
  population of 0.50. Not changed.
- A bath with a strength of exactly 0 raises `IndexError` before and after.
- The tests ran on `master`'s Python files over the compiled parts of the 5.4.0 wheel. Three compiled files differ on
  `master` (`_brtensor`, `matmul`, `properties`), so CI on a real build is still needed.
- `tests/solver/heom` and the rest of `tests/core` were not run. Of the 64 skipped tests, 37 need matplotlib, 9 MPI, 7
  loky and 7 MKL; 4 are skipped by the project. A skipped test is not a passed test. The docs were not built.
- The issue was read only through a page-reading model. Its numbers reproduced exactly. On 2026-12-28 it was open, with no
  comments and no linked pull request, and no open pull request had this in its title. Check again before sending.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test, the changelog entry and this note. Nothing has been sent to the
project.

QuTiP's CONTRIBUTING.md allows AI help, with conditions. A person must submit the pull request, understand every line and
be able to explain why. The "AI Tools Usage Disclosure" in the template must be filled in. Issues, descriptions and
replies must be the person's own words, so **this note must not be pasted in**. Commits may carry
`Assisted-by: <tool>` but not `Co-authored-by:` for an AI. Pull requests from unsupervised agents are not allowed, and
one without the disclosure, a changelog entry or tests is closed without review.

**Ask on the issue first:** its author offered to fix it.
