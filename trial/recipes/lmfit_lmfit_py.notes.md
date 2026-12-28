# lmfit/lmfit-py: recipe notes (2026-12-28)

Held-back codebase: environments and reference runs only. The self-test used stand-in agents. Numbers re-count from
`trial/tasks/lmfit_lmfit_py.*`.

**Result: 12 of 12 candidates tried, 11 validated, 1 rejected.** 0 flaky, 0 skipped. Median 24 s per validated bug.

- Rejected: `11f2d3df0d`, `no_fail_to_pass` (its 73 changed tests already pass on the parent).
- `d99c81d105`: 5 tests fail at the fix commit. This is the commit, not the environment: it is the first of two
  that repair SplineModel, and the environment is the same for the second (`80a98fa64d`), where they pass.
- The four bugs flagged `prior_trial` all validated.
- `python -m trial.selftest --task lmfit__lmfit-py-f9aea20830`: 4 of 4 checks pass.
