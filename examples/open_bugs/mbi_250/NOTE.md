# mbi #250: AIM can spend more privacy budget than it was given

**Check it** (needs `uv`, `git` and github.com; took about a minute here):

    uv run --no-project --python 3.12 --with numpy==2.5.5 --with scipy==1.18.1 --with networkx==3.7 --with attrs==26.1.0 --with jax==0.12.2 --with jaxlib==0.12.2 --with chex==0.1.92 --with optax==0.2.9 --with pandas==3.1.2 --with matplotlib==3.11.2 python check_patch.py

It fetches `master` (`ca1f2869a563`), adds up the zCDP cost of every noisy query `AIM.run` makes, applies `patch.diff`
and does it again. Four attributes, epsilon 1 and delta 1e-5 (rho = 0.030557) unless the table says otherwise.

| Setting | Spent before | Spent after |
|---|---|---|
| 7 initial cliques, 8 rounds (the report) | **1.3375 x the budget** | 1.0000 x |
| 7 initial cliques, 7 rounds | **1.3857 x** | 1.0000 x |
| 7 initial cliques, default rounds | **1.0422 x** | 1.0000 x |
| 7 initial cliques, 6 rounds | **1.4500 x** | `ValueError` before any noisy query |
| 11 initial cliques, 10 rounds (six attributes) | **1.4500 x** | 1.0000 x, of which 0.99 on the initial cliques |
| 10 initial cliques, 9 rounds (six attributes, epsilon 0.5) | **1.4000 x** | `ValueError` before any noisy query |
| 2 initial cliques, 8 rounds | 0.7750 x (budget left unused) | 1.0000 x |
| default cliques, 3 rounds or 1 | crash, `probabilities contain NaN` | `ValueError` before any noisy query |
| default cliques, 4, 8 or default rounds; the same cliques given by hand | 1.0000 x | 1.0000 x, same synthetic data |

**The project's own tests** (all of `test/`): 1892 passed before, 1897 after, none failed or skipped. No test changed
outcome; the five extra are the new test's cases, and four of them fail without the fix. The old tests never touch
`mechanisms/`, so they say nothing about AIM. `python compare.py` recounts this from `outcomes.json`.

## Cause and fix

`AIM.run` measures `initial_cliques` but charged the budget for the number of one-way cliques in the workload. The
patch charges for the cliques it measures.

The second half of the title, small `rounds`, is a separate gap. The noise level comes from `rounds` alone, so n initial
cliques cost 0.9 n / `rounds` of the budget. When that is the whole budget or more, the code took the square root of a
negative number and crashed later, or, with the wrong count, overspent. The patch stops with a `ValueError` first.

In `mechanisms/aim.py` that is 8 lines added and 2 removed, plus a new `test/test_aim.py`.

## For the maintainer to decide

- **Stop, or add noise?** The issue suggests `rounds = max(rounds, len(initial_cliques), 1)`: the run goes on, with more
  noise than the `rounds` given would mean. The patch stops instead, because the other way does not tell the user. Both
  stay within the budget: with `rounds = max(rounds, len(initial_cliques))` in place of the error, none of the 22 inputs
  below overspent. To switch, put that line where the error is.
- **Almost no budget left.** Just under the limit the patch lets the run go on: 11 initial cliques with 10 rounds leave
  1% of the budget for the one adaptive round. The issue's way would leave 10%.
- **Results already produced** with more initial cliques than one-way cliques used more budget than stated. Runs with the default cliques
  were charged correctly.
- **One unrelated line is removed:** `import matplotlib.pyplot as plt` in `mechanisms/cdp2adp.py`. Nothing in
  `mechanisms/` uses it, but the CI workflow does not install matplotlib, so the new test could not import AIM there.

## Other inputs tried

The same command with `--review` after `check_patch.py` runs 22 inputs the report does not mention, without the patch,
with it, and with the issue's way (about 2 minutes). With the patch, 16 spend exactly the budget and 4 stop with the
`ValueError`. The other two: `initial_cliques` given as a generator now stops with a `TypeError` (it ran before, and
overspent), and delta 0 still fails with `ZeroDivisionError`. The worst one before was 80 initial cliques at the default
rounds, 2.0688 x the budget.

## What this does not show

- It counts the budget by the usual formulas (0.5 / sigma² and epsilon² / 8). It does not prove that AIM is private:
  the sensitivities and the noise sampling were not checked.
- Small made-up data, 5 estimation steps per round. Accuracy of the synthetic data was not measured. With fewer initial
  cliques than one-way cliques, AIM now makes different later queries, because it has more budget left.
- Only `aim.py` was fixed. The other mechanisms' budgets were not audited.
- The full suite ran on Python 3.12, Linux, CPU. On 3.11, which the CI uses, only the new test ran (5 passed). The
  doctests, which cover only `src/mbi`, were not run.
- The issue was read through a page-reading model, not word for word. The author of the patch had not seen its suggested
  fix; the reviewer had. It also suggests a guard on the adaptive loop, which is not needed here: the loop is never
  entered without budget left.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note; a second one reviewed them and corrected the check for
too few rounds. No person has reviewed it, and nothing has been sent to the project. The report itself says it came from an AI audit that its author checked.

`docs/contributing.md` welcomes bug reports and improvements and sets no rule on AI-written patches. The CI workflow
asks for `pyink` and `flake8`: both report nothing on the changed files.
