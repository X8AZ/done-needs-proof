# pingouin #591: `harrelldavis` drops the weight of the largest values

**Check it in two minutes** (needs `uv`; downloads the pingouin 0.7.0 wheel, compiles nothing):

    uv run --isolated --no-project --python 3.13 --with pingouin==0.7.0 --with scipy==1.18.1 python check_patch.py

It runs `reproduce.py` on 0.7.0 as released, then on a copy with `patch.diff` applied. The exact values come from
fractions, not from floating-point numbers:

| Data | Before | After | Exact |
|---|---|---|---|
| the report: 32 zeros and 1e18, median | **0.00000000** | 11.23653420 | 11.23653420 |
| the same, negated | -11.23653420 | -11.23653420 | -11.23653420 |
| 32 ones and 1e15, median | **1.00000000** | 1.01123653 | 1.01123653 |
| 32 ones and 1e12, median | **1.00000000** | 1.00001124 | 1.00001124 |
| 14 ones and 1e12, quantile 0.25 | **3.89868129** | 3.89867255 | 3.89867255 |
| the numbers 1 to 99, quantile 0.25 | 25.25000000 | 25.25000000 | 25.25000000 |
| 99 normal values, median | 0.07518224 | 0.07518224 | 0.07518224 |

**It matters only for extreme data:** the largest value has to be around 1e12 times the estimate, or more.

**The project's own tests** (all of `tests/`, then the docstring examples; commit `4bdd9d63fd70`, Python 3.13, Linux):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 267 + 79 | 0 | 0 |
| After | 267 + 79 | 0 | 0 |

No test changed outcome. There is no new test name because the regression test is two lines added to
`test_harrelldavis`. With those lines and without the fix, that test fails. `python compare.py` recounts this from the
outcome of every test, in `outcomes.json`.

## Cause and fix

Each weight is the beta CDF at one point minus the CDF at the point before. For the largest values both round to 1, so
the weight becomes 0. The smallest values are safe, because very small numbers can be stored near 0. That is why
negating the data gave the right answer.

The patch measures the upper half from the other end, using the same CDF with its two parameters swapped. It adds 5
lines to `nonparametric.py` and removes 2.

## What to know before merging

- Ordinary results move only by rounding: at most 4.1e-15 of the largest absolute value in 5400 random calls
  (`other_inputs.py`).
- It is not slower: 2.9 ms for 10000 values, before and after. `beta.sf` would be the more obvious choice, but it
  took 12.6 ms.
- Data with `+inf` can now give `inf` where it gave NaN (32 zeros and `inf`). `-inf` already behaved that way.
- An empty input still returns 0.0, but now with a `RuntimeWarning`.

## What this does not show

- It was not compared with R, Matlab or another Harrell-Davis implementation.
- No real data set that shows the error was found or looked for.
- On the oldest supported versions only `reproduce.py` and `tests/test_nonparametric.py` were run (9 passed). One
  platform. The documentation was not built.
- We worked from a summary of the issue, not the issue page. Its three numbers came out the same here, to the last
  digit.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the test and this note. No second agent or person has reviewed
it. Nothing has been sent to the project.

**By the project's rules this should probably not be sent on its own.** `docs/contributing.rst` accepts only changes
rated P1 or P2, and says of P3 and P4: "Do not open issues or pull requests". Its P3 is "only for rare edge cases",
which fits this bug. A P3 fix may go along with a P1 or P2 change to the same code. The person who reported #591 also
has a fix of their own and has offered it, so they come first.

If the maintainer does want it, the guide says "AI tools are welcome" and asks for:

- the impact rating in the title, with a reason;
- a summary written by the person sending it, not by an AI. **This note cannot be used for that**;
- the exact model and its effort level, an AI review run and summarised in a comment, and `/simplify` run. The review
  and `/simplify` have not been done;
- a check of other open pull requests for overlap. Not done;
- no changelog entry (the patch has none), and validation against R, SPSS, Matlab or JASP for modified statistics.
  Not done, see above.

`ruff` at the project's pinned version reports nothing.
