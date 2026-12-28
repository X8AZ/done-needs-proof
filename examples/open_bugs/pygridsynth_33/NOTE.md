# pygridsynth #33: an X before the first T gives a wrong normal form, and wrong one-qubit circuits

**Check it in two minutes** (needs `uv` and `git`; nothing is compiled):

    uv run --no-project --python 3.12 --with 'pygridsynth @ git+https://github.com/quantum-programming/pygridsynth@65f6dd06538675d63a239009574dea5c636668b1' --with mpmath==1.4.1 --with numpy==2.5.5 python check_patch.py

It runs the report's two examples and every H/S/T/X sequence of length 1 to 5. First on `main` (`65f6dd065386`), then
on a copy with `patch.diff` applied. Overlap is `|tr(U†V)| / 2`, where 1 means the same up to a global phase.

| | Before | After |
|---|---|---|
| Normal form of `X T` | `T X`, overlap **0.7071** | `T X S W⁷`, overlap 1.0000 |
| Target `H S Rz(0.001)`, epsilon 1e-3 | 107 gates, overlap **0.7071** | 107 gates, overlap 1.0000 |
| Sequences of length 2 whose matrix changes | **1** of 16 | 0 |
| Sequences of length 5 whose matrix changes | **153** of 1024 | 0 |

1 of 16 and 153 of 1024 are the counts in the report.

**The project's own tests** (all of `tests`, Python 3.12, Linux), with the oldest mpmath the project allows and the newest:

| | Passed | Failed | Skipped |
|---|---|---|---|
| mpmath 1.3.0, before | 20 | 0 | 0 |
| mpmath 1.3.0, after | 21 | 0 | 0 |
| mpmath 1.4.1, before | 15 | 5 | 0 |
| mpmath 1.4.1, after | 16 | 5 | 0 |

No test changed outcome. The one extra pass is the new test, which fails without the fix. The 5 failures are the same
tests with the same errors before and after (see below). `python compare.py` recounts this from `outcomes.json`. The
existing tests pass with the bug in place, so they show that nothing else broke, not that the fix is right.

## Cause and fix

`NormalForm._append_gate` moves each T to the left, past the Clifford gate collected so far. `decompose_tconj` returns
the Clifford gate that remains, `new_c`. Every branch stores it except the one for the first T of a circuit. Without an X
nothing changes there, so the omission is harmless. With an X, `X T` equals `T X S` up to a phase, and the S was lost.

The fix is one line in that branch, `self.c = new_c`. The patch also adds one test, `tests/test_normal_form.py`, which
compares the matrices of all 64 sequences of length 3, global phase included.

## Which results were wrong

`impact.py` (output in `impact.txt`) synthesised 480 one-qubit targets at epsilon 1e-3 and counted those more than ten
times epsilon away. C runs over the 24 Clifford gates.

| Target | Wrong before | Wrong after |
|---|---|---|
| Random | 0 of 120 | 0 of 120 |
| C times a small rotation about a random axis | 0 of 120 | 0 of 120 |
| C times Rz(angle), angle 0.001 to 0.01 | **46** of 120 | 0 of 120 |
| C times Rz(angle), any angle | **37** of 120 | 0 of 120 |

So in these samples only a Clifford gate times a Z rotation was hit, whatever the angle; being close to a Clifford gate,
as the issue title puts it, was not enough. The first two groups were tried first; the last two were added when those
found nothing.

The released 2.0.0 has the same `normal_form.py`, so it has the bug too.

## What this does not show

- One Python version (3.12; the project's CI uses 3.11) on one platform.
- Sequences longer than 5 were not enumerated, and W gates were not included.
- **A separate problem, not fixed here:** with mpmath 1.4.1, which a fresh install now gets, two-qubit synthesis stops
  with `TypeError: float() argument must be a string or a real number, not 'mpc'`. That is the 5 failures above.
- The issue was read only through a page-reading model's summary. That summary says the report proposes a fix but does
  not quote it, so this may be the same line the reporter suggested.
- Nobody else, person or AI, has reviewed the patch yet.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. Nothing has been sent to the project.

The README welcomes bug reports and feature requests through Issues and asks that contributions comply with the MIT
License. We found no rule on AI-written patches. The pre-commit hooks run `black`, `isort`, `flake8`, `mypy` and the
tests: the first three report nothing on the two files, and `mypy` reports the same 3 errors, in
`mixed_synthesis_utils.py`, with and without the patch.
