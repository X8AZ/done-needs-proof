# Changes made after the plan was frozen

The plan (`ANALYSIS_PLAN.md`, `skill_versions/PLAN.md`) is not edited. Every later change is listed here, with when and why.

## 1. Time limit 3,600 seconds instead of 1,800 (28 December 2026, about 05:15 UTC)
- **What:** every agent session, in every arm, stage and codebase, may take 3,600 seconds (`--agent-timeout 3600`).
- **Why:** in the first finished attempts, agents spent more than 90% of their time running the projects' own tests, not thinking.
  xarray's full test suite took 879 seconds with three jobs on a machine, so running it before and after a change nearly fills
  1,800 seconds. Evidence, without outcomes or arms: `results/stage0/m2.timing.md` and `m5.timing.md` on the branches `claude/trial-m2` and `claude/trial-m5`.
- **What was known:** nobody had looked at whether a bug was fixed, a false "done", or any rate. The coordinator had seen, for
  the first five attempts, their arm, running time, number of turns, and that one (arm `off`) had timed out.
- **Runs already made:** about 20 attempts under the old limit are set aside in `results/stage0/old_limit/` and are not
  counted. Their bugs are run again in both arms, so no comparison mixes two limits.
