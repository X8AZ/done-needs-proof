# Vayesta #226: compress_low_rank changes the matrix it should compress

**Check it** (needs `uv` and `git`; nothing is compiled; under two minutes plus downloads):

    uv run --no-project --python 3.12 --with pyscf==2.15.1 --with numpy==2.4.6 --with scipy==1.18.1 --with h5py==3.16.0 --with cvxpy==1.8.1 --with threadpoolctl==3.8.0 python check_patch.py

It runs `reproduce.py` on commit `75bcb19`, then again with `patch.diff` applied. "Right" means equal to dense matrices of
the same A-B and A+B.

| | Before | After |
|---|---|---|
| The report's random L and R | product off by 9.7, complex | right, real |
| HF, plain dRPA, `compress=1`, moments 0 to 2 | second moment **wrong** by 0.14 (0.02 with NumPy 2.6), no error | right |
| The same, energy; and all of `compress=4` | **TypeError** (complex numbers) | right |
| With a low-rank kernel or negative CDERIs, `compress=1` or 4 | **TypeError** | right |
| The same, `compress=0`, energy | **wrong** by 0.4 and 0.009 Hartree (made-up inputs) | right |

So the report is right, and plain dRPA is affected too. `compress` is 0 by default and nothing inside Vayesta sets it.

## Please look at this first: a second bug, and one of your reference numbers

The last row is a different bug, and **it affects default settings**. Fixing only `compress_low_rank` turned the TypeError
into a silently wrong dRPA energy, because `NITrRootMP.eval_contrib` in `energy_NI.py` uses the inverse of `1 + Q` with
its two indices swapped. That is harmless only when `Q` is symmetric, which it is not with negative CDERIs or a kernel.

Your own graphene test has one negative CDERI vector, so **the patch changes its energy and its stored reference**:

| graphene, correlation energy | PySCF 2.14.0 (your lock file) | PySCF 2.15.1 |
|---|---|---|
| Stored in `test_rirpa_solids.py` | -0.17724247 | -0.17724247 |
| `kernel_energy` before | -0.17724247 | -0.17722164 (your 3 tests fail) |
| `kernel_energy` after | -0.17721173 | -0.17721173 |
| Dense matrices, no quadrature | -0.17721173 | -0.17721173 |

The old number moves with the PySCF version; the dense one does not. Check it by putting `graphene.py` at the end of the
command above, with either PySCF version (about four minutes).

## Cause and fix

`compress_low_rank` kept the eigenvectors of `ri_l @ ri_r.T` with positive eigenvalues and rotated both sides with them.
That works only for equal sides. The patch takes the singular values of `ri_l.T @ ri_r` instead, through a QR of each
side, which is also what the `svd_tol` documentation describes. The second fix is one `.T`. Code: 10 lines added, 8
removed. The new test file has 7 cases; all fail before, and 3 still fail with only the first fix.

## The project's own tests

| | Before | After |
|---|---|---|
| PySCF 2.15.1: `rpa`, `edmet`, `misc`, `core/bath`, `core/test_eris.py`, `test_*.py`, 4 RPA-related `ewf` files | 151 passed, 3 failed, 2 skipped | 161 passed, 0 failed, 2 skipped |
| PySCF 2.14.0: `rpa` | 34 passed | 41 passed |
| PySCF 2.14.0: `test_rirpa_solids.py` with the **old** graphene number | 8 passed | 5 passed, **3 failed** |

The 3 that failed before are the graphene energy tests; they pass after because of the corrected number. The last row is
what happens if you take the code and not the number. `python compare.py` recounts this from `outcomes.json`.

## What this does not show

- Most of the suite was not run: the rest of `core` and `ewf`, and `dmet`, `latt` and `solver`.
- The kernels and the negative CDERIs in `reproduce.py` are made up. No real xc kernel was tried. Graphene is real.
- UHF was compared with dense matrices for one molecule, the OH radical, in `review_probe.py`.
- Compression is somewhat slower: 5.6 s against 4.5 s for 800 x 8000 factors, one thread, on a busy machine.
- `svd_tol` now cuts singular values, not eigenvalues. For equal sides these are the same.
- `kernel_moms` ignoring `alpha` (#225) is not touched.
- With `compress` above 3 the two sides of A+B are no longer bit-for-bit equal, so the moments normally use the
  frequency integral and log a warning, as the `ssRIdRRPA` docstring says, instead of the faster HHT route.
- No person has reviewed this. A second agent has (below).

## Second agent's check

A different agent repeated the first two test rows above in a new clone: every test id had the recorded outcome, and so
did the old-number run. It then tried 12 new inputs in `review_probe.py`: 7 pairs of factors, and N2, H2, the OH radical
(UHF), water with a kernel of -0.1 (pq|rs), and graphene, each at `compress` 0, 1, 4 and 6 against dense matrices. All
are right after the patch. Run it by putting `review_probe.py` at the end of the command above (several minutes).

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the tests, the scripts and this note, from a summary of the issue.
The second agent read the issue through a page summary. It suggests an SVD of `ri_l @ ri_r.T` and projecting both sides.
Read literally, that does not keep the product either (last line of `review_probe.py`), so the patch differs from it.
On 2026-12-28 the issue was open with no linked pull request, and none in the project's list addressed it. Nothing has
been sent.

`AGENTS.md` sends AI agents to `CONTRIBUTING.md`, which sets no rule on disclosing AI use. It asks for a regression test
with each bug fix, plain pytest functions, `assert_allclose` from `vayesta.tests.common`, the shared test systems, and
`ruff` and `pyright`. The tests follow that, `ruff` 0.16.9 (check and format) passes, and
`pyright` reports 0 errors and the same 18 warnings for the two changed files before and after.
