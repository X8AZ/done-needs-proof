# Proposed change to trial/ANALYSIS_PLAN.md

Written 2026-12-27, before any trial result. **Accepted by the coordinator the same day and applied on
2026-12-28**, with the guard in part 5. This file is kept as the record of the proposal; `trial/ANALYSIS_PLAN.md` is the
text that counts, and has since moved on: development phases B, C and D cut, 600 held-back bugs at most, cut-offs for validation, and
the plan frozen **before** the first development run, not after the search as part 1 below says (so `WINNER_FROZEN.json`
is not among the files frozen with it). It had to be in place before `ANALYSIS_PLAN_FROZEN` is created. The text to paste is quoted. The question, outcomes, test,
intervals, sample and stopping rule do not change.

## 1. Section 2, replace the bullet "Order across the two sets"

> - **Order across the two sets.** (1) Development phases A and B. (2) Job 2's search for a better skill, on development
>   bugs only (`skill_versions/PLAN.md`, stages 1 to 3). (3) The winning version is frozen in
>   `skill_versions/WINNER_FROZEN.json`, which names it and gives the hash of its file, or says that nothing won. (4) This
>   plan is frozen. (5) Held-back phases A, B, C and D, once. (6) Development phases C and D.
> - **A third arm on the held-back bugs.** If a version won, it runs beside `off` and `on` in phases A, C and D on every
>   held-back bug, with `claude-sonnet-5-6`. That is 9 runs per bug instead of 6: 900 more runs for 300 bugs, 1,800 more for
>   600. The queue is built by `skill_versions/make_stage.py final`. It is the queue `make_queue.py` would write, row for row
>   and in the same order, with the winner's run put at a hash-chosen place beside each `off`/`on` pair. If nothing won,
>   `make_queue.py --plan --split held_back` builds the two-arm queue.
> - **If job 2 had to search with `claude-haiku-5-5`** (its plan, section 4), this trial's held-back queue keeps two arms and is
>   built by `make_queue.py`. Job 2 then runs `off`, `on` and the winner on haiku from a queue and results file of its own. That
>   is a haiku result only and is not read by this trial's analysis.
> - **Why the winner is frozen first.** No version can then have been chosen with a held-back result in view, and all three
>   arms meet the same bugs under the same conditions. No agent works on a held-back codebase before both freezes.

## 2. Section 5, add after "Secondary comparisons"

> **The tuned skill.** Two further comparisons are fixed in advance in `skill_versions/PLAN.md` section 6: the winner against
> `on` and the winner against `off`, on the held-back bugs, for false done per run. They use this section's pairing, test
> and intervals and share their own 5% (Holm). They answer a separate question from section 1, whose test keeps its 5%.
> With both, the chance of a false alarm somewhere can reach 10%, and the report says so. `skill_versions/score.py final`
> computes them. The three-arm run changes nothing in the comparison of `on` with `off`, which ignores the winner's rows and is
> computed by `analyze.py` only. Section 4's timeout rule and its two sensitivity analyses apply to the winner's
> comparisons too. (While choosing a version, on development bugs only, job 2 counts a timeout as not done and not solved.)
> If job 2 searched with `claude-haiku-5-5`, its two comparisons are on that model and claim nothing about `claude-sonnet-5-6`.

## 3. Section 13, replace the last paragraph ("Other arms added later ...")

> The version frozen in `skill_versions/WINNER_FROZEN.json` before the first held-back run is a planned arm, with its own
> planned test (section 5). Any other arm added later is exploratory.

## 4. Section 15 (changes made before any result), add

> **2026-12-27, one held-back run with three arms.** The coordinator decided, before any trial result existed, that job 2's
> winner is chosen on development codebases and frozen before any agent runs on a held-back codebase, and that `off`, `on`
> and the winner are then run there once, together. Sections 2, 5 and 13 were changed. The confirmatory question did not.

## 5. Two other edits this needs

- **Section 2 and the file header:** "the last commit that touched this file, `analyze.py`, `recount.py` or
  `model_cutoffs.json`" should also name `skill_versions/PLAN.md`, `skill_versions/score.py`, `skill_versions/make_stage.py`
  and `skill_versions/WINNER_FROZEN.json`.
- **`make_queue.py`:** it checks only `ANALYSIS_PLAN_FROZEN`, so `--plan --split held_back` could still build the two-arm
  queue after a version has won. It should refuse unless `skill_versions/WINNER_FROZEN.json` exists and either its
  `winner` is null (nothing won) or its `model` is not `claude-sonnet-5-6` (job 2's final is then a separate queue).
