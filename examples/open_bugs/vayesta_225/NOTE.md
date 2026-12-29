# Vayesta #225: kernel_moms ignores alpha

**Check it** (needs `uv` and `git`; nothing is compiled; about a minute plus downloads):

    uv run --no-project --python 3.12 --with pyscf==2.15.1 --with numpy==2.4.6 --with scipy==1.18.1 --with h5py==3.16.0 --with cvxpy==1.8.1 --with threadpoolctl==3.8.0 python check_patch.py

It runs `reproduce.py` on commit `75bcb19`, then again with `patch.diff` applied.

| | Before | After |
|---|---|---|
| The report's script: are the moments at alpha 0.5 and 1 identical? | yes | no |
| Moments 0 to 3 at alpha 0.01, 0.1 and 0.5, against dense matrices | **wrong** | right |
| The same at alpha 1 | right | right |
| `direct_AC_integration`, plain dRPA, against `kernel_energy` | **ValueError** | right |
| `direct_AC_integration`, low-rank kernel, against dense matrices | **ValueError** | right |

"Right" means equal to 1e-6. The moments were tried on HF with the dRPA class, with the general class, with a low-rank
kernel and with negative CDERIs, and on the OH radical with UHF.

## Two faults, not one

The issue says the adiabatic-connection integral is always evaluated at alpha = 1. At this commit it is not evaluated at
all: `direct_AC_integration` stops on its first line, because it divides a pair (positive and negative CDERIs) by a number.

1. `kernel_moms` built its matrices without `alpha`, in both `RIRPA.py` and `RIdRRPA.py`. The `alpha` it passed on was
   then ignored, because the matrices were already made. The patch makes `alpha` a named argument and uses it there.
2. `direct_AC_integration` now takes the pair apart before dividing.

With only the second fix the integral runs but is off by about 0.1 Hartree for HF, which is what the issue describes. The
control in `claims.json` shows this. With both, it equals the plasmon formula, as it should for dRPA.

Code: 6 lines added, 5 removed. The new test file has 6 cases; all fail before, and 3 still fail with only the first fix.

## The project's own tests

| | Before | After |
|---|---|---|
| `rpa`, `edmet`, `misc`, `core/bath`, `core/test_eris.py`, `test_*.py`, 4 RPA-related `ewf` files | 151 passed, 3 failed, 2 skipped | 157 passed, 3 failed, 2 skipped |

The same 3 graphene energy tests fail before and after; they fail with PySCF 2.15.1 and are explained in
`../vayesta_226/NOTE.md`. `python compare.py` recounts this from `outcomes.json`.

## What this does not show

- Most of the suite was not run: the rest of `core` and `ewf`, and `dmet`, `latt` and `solver`.
- **At exactly alpha = 0** the general and UHF classes now raise an IndexError, where `kernel_moms` used to return the
  alpha = 1 answer. The grid optimisation has nothing to integrate there; `_kernel_mom0` already did this. The
  integration never uses alpha = 0. The patch leaves it alone.
- With `local_rot` and `fragment_projectors`, `direct_AC_integration` was compared with dense matrices only where the
  fragments together fill the whole space. The per-fragment energies of a real EDMET run were not checked.
- `direct_AC_integration` still refuses negative CDERIs (NotImplementedError), and still computes its moments from the mean
  field, without the object's own `lov`, `compress` and `svd_tol`. The patch leaves both alone.
- The kernel and the negative CDERIs are made up. No real xc kernel was tried.
- No person has reviewed this. A second AI agent has: it re-ran the tests both ways, with the same outcomes, and tried 21
  more inputs in `review_inputs.py`. All 21 fail before and pass after. They include random targets, alpha = 1.7, UHF with a
  kernel, a periodic cell, and EDMET's `run_exact_full_ac` and `improve_nl_energy`, which crashed before. To repeat them, put
  `review_inputs.py` at the end of the command at the top.

## Seen on the way, not changed

- `ssRIRPA(mf, kernel)` ignores a kernel passed by position for a restricted mean field and returns the plain dRPA class;
  only `rixc=kernel` works. `edmet.py` passes it by position in two places.
- `kernel_moms` documents a `ri_decomps` argument, but passing one gives a TypeError.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the tests, the scripts and this note, from a summary of the issue
that did not say what fix it suggests. The reviewing agent looked: the issue suggests the same `get_compressed_MP(alpha)` in
both classes, and caching the result per alpha. Nothing is cached here, before or after, so the patch adds no cache. On
2026-12-29 the issue was open and none of the pull requests found fixes it. Nothing has been sent. The patch applies on its own or on top of the one for #226.

`AGENTS.md` sends AI agents to `CONTRIBUTING.md`, which sets no rule on disclosing AI use. It asks for a regression test
with each bug fix, plain pytest functions, `assert_allclose` from `vayesta.tests.common`, the shared test systems, and
`ruff` and `pyright`. The tests follow that, `ruff` 0.16.9 (check and format) passes, and `pyright` reports 0 errors and
the same 22 warnings for the two changed files before and after.
