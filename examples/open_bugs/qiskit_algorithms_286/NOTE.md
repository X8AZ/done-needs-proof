# qiskit-algorithms #286: `UMDA` reports fewer objective evaluations than it makes

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.12 --with 'qiskit-algorithms @ git+https://github.com/qiskit-community/qiskit-algorithms@88c4630082eadb30ff7b1e4775e41725beb343a3' --with qiskit==2.2.3 --with numpy==2.3.5 --with scipy==1.16.3 python check_patch.py

It runs the report's example (3 generations of 20) with the report's library versions on `main` (`88c4630082ea`), then
on a copy with `patch.diff` applied. The objective counts its own calls:

| | Calls really made | Reported before | Reported after |
|---|---|---|---|
| Callback, generation 1, 2, 3 | 20, 44, 68 | 20, **40**, **60** | 20, 44, 68 |
| `result.nfev` | 68 | **60** | 68 |

**The project's own tests** (Python 3.12, qiskit 2.6.3, numpy 2.5.5, scipy 1.18.1, Linux), all of `test/` except
`test/gradients` and `test/time_evolvers`:

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 344 | 0 | 20 |
| After | 345 | 0 | 20 |

No test changed outcome. The extra pass is the new test, which fails without the fix. `python compare.py` recounts this
from `outcomes.json`. Before the fix no test checked the value of UMDA's counts, so this shows that nothing else broke;
the table above and the new test show that the fix works.

## Cause and fix

From the second generation on, `_new_generation` keeps the best 40% of the selected individuals and adds `size_gen` new
ones. `_check_generation` evaluates all of them, but both counts were `generations * size_gen`, which leaves out the ones
that were kept.

The patch adds up `len(self._generation)` each time a generation is evaluated and reports that sum in both places. In
`qiskit_algorithms/optimizers/umda.py` it adds 6 lines and removes 7, one of each being the copyright year. The
`history` list was used only for the old count, so it goes. It also adds one test to `test/optimizers/test_umda.py` and
the release note that CONTRIBUTING.md asks for.

`OptimizerResult.nfev` is documented as "the total number of function evaluations". `VQE`, `SamplingVQE` and `VQD` copy
it into `cost_function_evals`, so their numbers were too low with UMDA as well (all three run, and QAOA: inputs 13 to 16
of `review_inputs.py`).

A wider check, `other_inputs.py` (add its name to the end of the command above), runs 216 settings of population size,
`alpha`, `maxiter`, dimension and objective, including runs that stop early. Before the patch `result.nfev` was wrong in
90 and a callback count in 58; after it, none. What UMDA finds (`x` and `fun`) is identical in all 216. A second agent's
16 other inputs, `review_inputs.py` (run the same way), had a wrong count in 15 before and in none after.

## One choice for the maintainer

The other way to make the numbers agree is to remember the kept individuals' values and not evaluate them again. That
would save calls, but it changes the search when the objective is noisy, as it is with shots. This patch only corrects
the count.

## What this does not show

- `test/gradients` (158 tests) and `test/time_evolvers` (85) were not graded. A run of everything was stopped after 20
  minutes on a busy machine, about a quarter of the way through. No file in those folders or in the code they test
  mentions UMDA.
- Of the 20 skipped tests, 11 need `nlopt` or `scikit-quant`, which were not installed; the project itself switches off
  the other 9. A skipped test is not a passed test.
- One platform and one Python version. `black` and `pylint` pass on the two Python files and `mypy` reports nothing in
  `umda.py`; the docs build and spell check were not run.
- The issue was read only through a page-reading model's summary. According to it the report suggests this same fix: add
  up the rows evaluated at each `_check_generation` call, and use that sum for the callback and the result.
- A second agent, also an AI, has reviewed this (`result.json`, under `review`). No person has.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test, the release note and this note. Nothing has been sent to the project.

The repository has no AI rule of its own, but its CONTRIBUTING.md says it follows the general Qiskit guidelines, and those
do have one (`docs/devguide/contributing.md` in Qiskit/qiskit, read on 28 December 2026). A person must open the pull
request and do all the talking, must have reviewed the code and be able to explain it in their own words, and must
disclose the AI use in the description. Posting by an agent is forbidden, and work to which a person added nothing beyond
prompting is rejected. A contributor licence agreement must be signed. **So this patch should not go out until a person has
done that work.**

The project also asks for its pull request template, a link to the issue, and a release note (included).

On 28 December 2026 the issue was open with no linked pull request, and none of the 14 open pull requests changes these
counts. **Check again, and ask on the issue first:** its author proposed this fix and has eight pull requests open here
from 10 December for other bugs, so may be about to send it. One of them, #297, changes another line of `umda.py`; this
patch merges with it without a conflict.
