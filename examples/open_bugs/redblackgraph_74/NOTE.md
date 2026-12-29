# redblackgraph #74: `transitive_closure_squaring` returns a result for a graph with a cycle

**Check it** (needs `uv` and `git`, about half a minute):

    uv run --quiet --no-project --python 3.12 --with redblackgraph==0.7.0 --with numpy==2.6.0 --with scipy==1.18.1 python check_patch.py

It runs `reproduce.py` on the 0.7.0 wheel, then on a copy with `patch.diff` applied. Add `--review` for 15 more inputs. The patched file is the same in that
wheel as on `main` (`b07609bee783`).

| Case | Before | After |
|---|---|---|
| The issue's graph, 0 -> 1 -> 2 -> 0 | **the matrix `[[-1 2 4] [4 -1 2] [2 4 -1]]`, no error** | `CycleError`, as Floyd-Warshall gives |
| The same through `transitive_closure_adaptive(method="squaring")` | **the same matrix** | `CycleError` |
| One cycle through 32 vertices | **still running after 20 s** | `CycleError` |
| 773 random graphs with a cycle | **none rejected** | all rejected |
| 1227 random graphs without a cycle | equal to Floyd-Warshall | exactly the same |
| A 3 x 2 matrix | **a 3 x 3 matrix** | `ValueError` |
| A 2 x 3 upper triangular matrix | **crashed Python in 2 of 3 runs**, a false `CycleError` in the third | `ValueError` |

**The project's own tests** (all of `tests`): 1165 passed, 82 skipped, 12 expected failures before; 1168 passed, 82 skipped,
11 expected failures after; none failed. `python compare.py` recounts this from `outcomes.json`. The three extra passes are:

- `test_cycles_are_rejected[sparse_squaring]`, which `main` already has as a strict expected failure for this bug. The
  patch removes that mark, so this is an edit to an existing test. With the mark left in, the test "fails" because it
  now passes.
- `test_cycle_detection`, new. This and the one above fail without the fix.
- `test_not_square`, new. Without the fix it can crash the test run.

## Cause and fix

As the issue says, the -1/1 diagonal hides a cycle, and squaring never looks for one. The patch
(`redblackgraph/sparse/csgraph/transitive_closure.py`, 13 lines in, 1 out, 5 of them documentation) calls the existing
`topological_sort`, which raises `CycleError`, before the first squaring. It has to come first, because on the 32-vertex
cycle the loop does not come back.

Two more changes go with it:

- `topological_sort` follows stored zeros as if they were edges, so they are removed first, from a copy. Otherwise a graph that worked before would be
  rejected.
- It does not check bounds, so a matrix that is not square now gets a `ValueError` first. The check sits above the
  shortcut for triangular matrices, which calls `topological_sort` too and could already crash on such a matrix.
  `transitive_closure_dag_sparse` called directly still has no such check.

The patch also deletes this bug's row from the list of known gaps in `docs/MATHEMATICAL_FOUNDATIONS.md`.

## For the maintainer to decide

- Anyone who used squaring on purpose to get a closure of a cyclic graph will now get an error. The issue asks for that.
- The issue names three ways to fix it: look for a cycle in the finished closure (two forms), or run the existing
  topological sort. This patch is the third. The first two would run after the loop, which does not end on the 32-vertex
  cycle. The author did not read the proposal; a reviewer compared the two afterwards.

## What this does not show

- **The GPU version is not changed or tested.** `transitive_closure_gpu` squares in the same way and has no cycle check
  in its code. The README says it "works for any graph". The 82 skipped tests are the GPU tests, and there was no GPU.
- The tests ran on the compiled parts of the 0.7.0 wheel with `main`'s Python files, not on a build of `main`. The
  compiled sources differ from `main` only in the spelling of one comment.
- One earlier run without the patch had one failure, `test_complexity_fixed_density`. It compares run times and the
  machine was busy. It passed in the other runs, with and without the patch.
- One platform only: Linux, Python 3.12. The check is one pass over the edges. Timed once, on a
  1446-vertex family graph, it took 0.2 ms of a closure of about half a second.
- The issue was read through a summary by a page-reading model, not word for word.
- The tests were not fully hidden while the fix was written: the squaring tests and the existing expected-failure test had
  been read by then.
- A second AI agent reviewed it, moved the check for square matrices and added a test. No person has reviewed this.

## Who wrote it, and the project's rules

An AI (Claude Opus 5.6) wrote the patch, the tests and this note. Nothing has been sent to the project.

The repository has no contribution guide and we found no rule on AI-written patches (it does have a `CLAUDE.md` with build
and test instructions). So ask first and say an AI wrote it. The issue was opened by the maintainer, who may already
have a fix. The licence is AGPL-3.0.
