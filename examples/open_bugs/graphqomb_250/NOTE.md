# graphqomb #250: simulating a `Pattern` leaves its corrections behind

> **DROPPED, 28 December 2026: do not send this.** The bug is real and a small patch removes it, but the patch makes
> five of the project's own test cases fail. Three of them check that a run writes its corrections into `pattern.frame`,
> which is what the issue reports as the bug. Our rule is no new failures, and we do not edit existing tests to
> get there. The maintainers have to decide what those tests should say.

**Check it in two minutes** (needs `uv`, `git` and github.com):

    uv run --no-project --python 3.13 --with numpy==2.4.6 --with networkx==3.6.1 --with matplotlib==3.10.9 --with ortools==9.15.6755 --with scipy==1.18.0 --with typing-extensions==4.16.0 --with stim==1.16.0 python check_patch.py

It fetches `main` (`f8b39aea412e`), simulates one shared `Pattern` with seeds 0 to 7, and compares each run with a
freshly built `Pattern` and the same seed. Then it applies `patch.diff` and does it again.

| Final states that are wrong | Before | After |
|---|---|---|
| The report's circuit | 6 of 8 | 0 of 8 |
| Three-node line, Pauli corrections | 7 of 8 | 0 of 8 |
| Three-node line, a conditional S as well | 7 of 8 | 0 of 8 |

In the first two cases the worst state is orthogonal to the right one, as the report says.

**The project's own tests** (Python 3.13, Linux; 2987 of 2996 tests, see the last section):

| | Passed | Failed | Skipped |
|---|---|---|---|
| Before | 2987 | 0 | 0 |
| After | 2982, and the 2 new cases | **5** | 0 |

`python compare.py` recounts this from the outcome of every test, in `outcomes.json`.

## Cause, and the patch that was tried

`PatternSimulator` records each measurement outcome with `pattern.frame.meas_flip(...)`. The frame belongs to the
pattern and is never put back, so the next simulator starts with the last run's corrections. The patch gives each
simulator its own copy of the frame's current state (10 lines added, 3 removed in `graphqomb/simulator.py`).

## The five failures, all in `tests/test_clifford_feedforward.py`

- `test_t_gadget_forced_branches` (3 of its 4 cases) runs the simulator and then reads the run's corrections from
  `pattern.frame`. Any fix that leaves `pattern.frame` as it was fails these.
- `test_s_coset_moves_yz_measurement_to_xz_plane` and `test_s_correction_yz_to_xz_angle` build a simulator, then change
  `pattern.frame`, and expect the simulator to see the change.

## What a maintainer would have to decide

- **Where should a run's final corrections be read?** If on the simulator (say, a `simulator.frame`), the patch fits
  and those five tests should read or change that frame instead.
- If on `pattern.frame`, the pattern cannot also be unchanged after a run. The choices are then to document that a
  `Pattern` is for one run, or to clear the frame before each run.
- Clearing it has a catch: four tests in `tests/test_simulator.py` flip `pattern.frame` before building the simulator
  and expect the flip to count. We read those tests; we did not try this variant.
- Until then `copy.deepcopy(pattern)` before each simulation avoids the problem. The project's own examples do this.

## What this does not show

- Nine slow tests in `tests/test_ftqc_steane_t_injection.py` were not graded: the two cases of
  `test_every_boundary_fault_...` and the seven of `test_every_two_qubit_pauli_fault_...`.
- With the patch, the last two lines of `test_pauli_and_clifford_simulation_agree` pass but no longer check anything,
  because they compare two frames that a run no longer changes.
- One platform and one Python version. We worked from a summary of the issue, not the issue page. The summary says the
  issue suggests a fix but not which one.
- No second agent and no person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6, in Claude Code) wrote the patch, the scripts and this note. Nothing has been sent to the project.

We found no contributing guide and nothing about AI-written patches in the repository's Markdown files. The
pull request template asks for tests that pass under `uv run pytest`, a line in `CHANGELOG.md`, `ruff` formatting, type checks with `mypy` and
`pyright`, and a docs build. Here `ruff` and `mypy` were clean on the changed files; `pyright` and the docs build were not run.
