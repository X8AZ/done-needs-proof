# CARLA #208: `sample_true_m2` cannot be used as a `sampler_handle`

**Check it in two minutes** (needs `uv` and `git`; fetches CARLA at commit `24db00aa8616`; no TensorFlow or PyTorch):

    uv run --quiet --no-project --python 3.9 --with numpy==1.26.4 --with pandas==2.2.3 --with scipy==1.13.1 --with scikit-learn==1.5.2 --with matplotlib==3.9.4 --with networkx==3.2.1 --with causalgraphicalmodels==0.0.4 python check_patch.py

It runs `reproduce.py` on that commit, then again with `patch.diff` applied:

| Through CARLA's own `Sampler.sample` | Before | After |
|---|---|---|
| The report's model, `x1` set to 2, no noise | **`TypeError: sample_true_m2() takes 3 positional arguments but 4 were given`** | `x1 = 2, x2 = 4`, as the report expects |
| `sanity-3-lin`, `x1` set to 2, 200,000 samples | **the same error** | means and variances of `x2` and `x3` as the equations give |
| `sanity-3-lin`, `x2` set to 2, 200,000 samples | **the same error** | `x1` kept, `x3` as the equation gives |
| `sample_true_m0` (the default) | right | the same |

**The project's own tests** (Python 3.7, the versions pinned in `setup.py`, Linux; 12 of the 14 test files):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 84 | 0 | 0 |
| After | 85 | 0 | 0 |

No test changed outcome. The extra pass is the new test, `test_sample_true_m2`, which fails without the fix with the
error above. `python compare.py` recounts this from `outcomes.json`. **Not run:** `test_benchmark.py` and
`test_cfmodel.py`. The first test in `test_benchmark.py` was still running after five minutes here and was stopped. Neither file
mentions causal recourse.

## Cause and fix

`Sampler.sample` calls every handle with four arguments, the last one `factual_instance`. `sample_true_m0` takes four;
`sample_true_m2` took three. The patch gives `sample_true_m2` the fourth argument and corrects the comment that said it
uses the factual to compute noise: it draws new noise. One file, 9 lines added and 2 removed, plus one test.

The new argument is optional, so code that already calls `sample_true_m2` with three arguments, such as the workaround in
the report, keeps working.

A second AI agent, which did not write the patch, tried 12 more inputs: other causal models, six kinds of noise, two
actions at once, a wrapper like the report's. Before, 9 are wrong; after, none (`review_inputs.txt`; add `review_inputs.py`
to the command at the top to run it again). It also repeated both test runs in a fresh clone, with the same outcomes.

## What to know before merging

**`CausalRecourse` now runs with `sample_true_m2`, but the actions it picks are often poor.** Before, it stopped with
the same `TypeError`. The default `point_constraint` accepts an action after a single sample. With `sample_true_m0` one
sample is enough, because it has no randomness. With `sample_true_m2` it is one random draw, and the search keeps the
cheapest action that was lucky once:

- The answer depends on the random seed (`end_to_end.txt`).
- For ten factuals and two seeds, 9 of the 20 chosen actions gave the wanted class in fewer than half of 2,000 fresh
  samples, the worst in 3 percent (`review_end_to_end.txt`). With `sample_true_m0` every action gave it every time.

The patch does not change that. The `num_samples` setting, which could, is never read: that is **issue #211**. Calls to
`Sampler.sample` itself are not affected.

**The rows `CausalRecourse` returns are wrong with either sampler: issue #207.** The search treats an action as the new
value, but the returned row adds it to the old value and leaves the other variables alone. In the same run, 5 of 10 rows
returned with the default sampler were not of the wanted class. The patch neither causes nor repairs this.

**Open draft #200**, untouched since May 2023, removes causal recourse, this file included; a commit title there says
"temporarily".

## What this does not show

- One platform. The tests ran on CPU only, with PyTorch 1.7.0 and TorchVision 0.8.1 from the `pytorch` conda channel
  and a CPU build of the XGBoost 1.4.2 library, not the PyPI wheels.
- The data files were downloaded first and put in CARLA's own cache folder, because the page CARLA reads the list of
  dataset names from could not be reached here.
- `sanity-3-lin` is the only causal model CARLA has. The others tried here were made up for the test.
- We read the issue through a page-reading model's summary, not word for word. The patch was written before its suggested
  fix was seen; it is the first of the two the report offers, a common signature with an unused factual argument. The
  report also asks for a test of each sampler through `Sampler.sample`; the new test covers `sample_true_m2` only.
- On 28 December 2026 the issue was open with no comments, and no pull request for it was found.
- No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. Nothing has been sent to the project.

We found no rule on AI-written patches. The README asks for passing tests and for flake8 and black, run by pre-commit,
which also runs isort and mypy. At the versions pinned there, black, isort and mypy find nothing in the two changed
files; neither does a current flake8. Whoever sends this should say that an AI wrote it. The last commit on the default
branch is from February 2023, so there may be no answer.
