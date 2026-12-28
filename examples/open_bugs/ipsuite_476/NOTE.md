# IPSuite #476: the SVCR barostat adds the kinetic pressure twice

**Check it** (needs `uv`, `git` and github.com; about a minute):

    uv run --no-project --python 3.13 --with ase==3.29.0 --with numpy==2.6.0 python check_patch.py

It fetches `main` (`236f4acb1f40`), runs the report's ideal gas, applies `patch.diff` and runs it again. IPSuite itself is
not installed: `integrators.py` needs only ASE and NumPy and is loaded on its own.

| Ideal gas, 32 atoms, 300 K; 1 is exact | Before: mean volume / variance | After |
|---|---|---|
| 50,000 steps (the command above) | **1.962 ± 0.020** / 2.30 | 0.997 ± 0.013 / 1.04 |
| 200,000 steps, as in the report (`--full`, 4 minutes) | **1.954 ± 0.007** / 2.21 | 0.990 ± 0.005 / 0.99 |

The 200,000-step numbers are the report's own, to the last digit.

**With real forces** (`--more`, seconds): one barostat step without noise shows which pressure the code used. Before, the
kinetic term is counted 2.0000 times; after, 1.0000 times. This holds for copper (EMT) in a cubic and a slanted cell, with
a calculator that returns a 3x3 stress, and with three atoms fixed, and for Lennard-Jones argon. ASE 3.25.0, the version
in `uv.lock`, gives the same.

**Second check, by another AI agent** (`--review`, 5 minutes; output in `review_inputs.txt`): 8 atoms at 1000 K, 108 atoms
at 50 K, a slanted cell, mixed masses, spring dumbbells and dense Lennard-Jones argon. Every one is off before (volumes
1.87 to 2.90 times the exact one; argon held at 0.55 of the target pressure) and within its error bar of exact after.

**The project's own tests** (`pytest`, `tests/` and the doctests): 75 passed, 16 failed, 3 skipped before; 76 passed, the
same 16 failed, 3 skipped after. No test changed outcome; the extra one is the new test, which fails without the fix.
`python compare.py` recounts this from `outcomes.json`. **The 16 failures and 2 files that could not be loaded are gaps
in this check, not passes**: `mace` and `torch` were not installed, one download site was out of reach, and one is a
`TypeError` from ASE's optimizer log. CI installs everything and should be the judge.

## Cause and fix

`scale_positions_and_cell` asks ASE for the stress with `include_ideal_gas=True`, which already contains the kinetic part,
and then adds `2/3 * kinetic energy / volume` again. The patch removes that one line and adds one test (35 lines, a new
file). The report names this cause and offers two equal fixes: this one, or `include_ideal_gas=False` with the line kept.

**The report's second point is not fixed here**: `step` rescales the cell before the first half kick, so that kick uses
forces from the old positions. The report calls the error per step small; it was not measured on its own.

## For the maintainer to know

- **Results will change.** Every `SVCRBarostat` run with `taup` set was held at a pressure too low by NkT/V, so its volume
  came out too large. DVC does not see a change in library code, so cached runs should not be redone by themselves
  (not tried).
- **Runs without `taup` are not affected.** That is the default of `SVCRBarostat`, and the barostat step is then skipped.
- The one existing test that uses `SVCRBarostat` leaves `taup` unset, so no test ran this code before.

## What this does not show

- No molecular liquid was simulated, so the size of the error in a real density was not measured. The 3,700 bar for methanol is the
  report's estimate.
- A 150 ps run of 32 copper atoms was tried as a second long check. Its error bar (about 930 bar) was too large to prove
  anything, so it is not used as evidence.
- The rest of the integrator was not reviewed. The full run ends two error bars below 1 (0.990 ± 0.005); a second
  seed is in `result.json`.
- One platform, Python 3.13 with the newest packages; the project pins 3.11 and `uv.lock`.
- The issue was read through a page-reading model, not word for word.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the test and this note. No person has reviewed it, and nothing has been sent to
the project.

The repository has no contributing guide and no rule on AI-written patches; its `AGENTS.md` is addressed to "LLM-driven
engineering agents and human developers". It asks for three things before a commit: `uv sync`, `uvx pre-commit run
--all-files` and `uv run pytest`, all passing. **Not done in full here**: `ruff` and `codespell` report nothing on the
changed code, but the other hooks and the suite with every dependency still have to be run.
