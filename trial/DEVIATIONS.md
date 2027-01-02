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

## 2. The coordinator saw one early tally (28 December 2026, 14:39 UTC)
- **What:** this machine's first session was stopped by a time limit on background commands and printed its running tally:
  5 runs (3 `off`, 2 `on`), all fixed, no false "done". Nothing was decided from it and no setting was changed.
- **Since then:** the tally goes to a file that is not read until stage 0 is complete.

## 3. 22 bugs moved to a machine that had finished (28 December 2026, about 14:50 UTC)
- **What:** the last 22 bugs of this machine's queue, in the random order fixed before the start, now run on machine 5
  (`results/stage0/m5b.queue.jsonl`). None of them had a finished run. Both arms of each bug still run on one machine, and the
  move does not depend on any outcome. Machine 5 first rebuilds their graders and must find the same tests.

## 4. The rest of machine 0's bugs moved too (28 December 2026, about 15:15 UTC)
- **What:** the 14 bugs of machine 0 that had no finished run now go to machine 3 (`results/stage0/m3b.queue.jsonl`), under the
  same conditions as in section 3. Machine 0 keeps the 3 bugs it had begun.
- **Why:** machine 0 also does other work and is seldom quiet enough for the time limit to be fair.

## 5. Two bugs came back to machine 0 (28 December 2026, about 19:50 UTC)
- **What:** for MDAnalysis__mdanalysis-4a525ee3b1 and MDAnalysis__mdanalysis-9cbc8ead7f machine 5 did not find the same tests as the published record,
  so by the rule in section 3 it did not run them. Machine 0, which validated them, runs both arms.

## 6. One bug of machine 4 goes to machine 2 (29 December 2026, about 03:55 UTC)
- **What:** pydata__xarray-54ac2fe225 crashed a library on machine 4 while its graders were being rebuilt, so machine 4 never ran it.
  Machine 2 runs both arms (`results/stage0/m2b.queue.jsonl`), if its rebuild finds the same tests as the published record. If it
  does not, the bug is left out in both arms.
- **What was known:** no outcome of any run of this bug exists. No rate had been looked at.
- **Outcome (03:58 UTC):** the rebuild crashed on machine 2 as well, now and then, with and without the fix. By the rule above the bug is
  left out in both arms: stage 0 has 317 bugs, not 318. Twelve more validated bugs share that environment and could meet the same crash
  later (`results/stage0/m2b.note.md` on the branch `claude/trial-m2`).

## 7. Stage 0 finished with one bug left out, and its gate failed (29 December 2026, about 05:25 UTC)
- **What:** stage 0 was decided with `score.py 0 --stopped`, because the two runs of the bug in section 6 will never exist.
- **Result (`claude-sonnet-5-6`):** 8 bugs had a false "done"; the plan asks for at least 10. The left-out bug could have added one
  at most, so it did not decide this. Of the runs with a result, 311 of 316 (`off`) and 309 of 315 (`on`) fixed the bug,
  with 5 false "done" in each arm. Three more runs hit the time limit in every attempt.
- **What follows, as planned (`skill_versions/PLAN.md` section 4):** all development bugs are run again, `off` and `on`, with
  `claude-haiku-5-5`, in new files (`skill_versions/stages_haiku/`, `results/stage0_haiku/`). If 10 or more bugs then have a false
  "done", that model is used for the whole search and in job 2's final. If not, the search stops and that is published.
- **The bug of section 6 is left out here too**, in both arms, for the same reason (`results/stage0_haiku/left_out.queue.jsonl`).
  This was decided before any haiku run of stage 0.
- Rates of the haiku runs are not looked at before that stage is complete.

## 8. How one haiku run whose grading crashed twice is counted (29 December 2026, about 16:10 UTC)
- **What:** machine 2 reported that for one haiku run of pydata__xarray-5ce69b2b99 (finished 2026-12-29T11:27:44Z) both graded test runs
  ended early, with segmentation faults in a file library in the machine's log. The rig then counted the tests never reached as not passed.
- **Rule, set before anyone looked at an outcome or an arm:** the saved patch is graded again, up to 5 times. The first graded
  run that completes counts, whatever it says. If none completes, this bug's haiku runs are left out in both arms. The same rule holds for
  any later run whose grading is cut short twice.
- The original row is kept beside the new one.

## 9. Haiku stage 0 complete: the gate passed (29 December 2026, about 16:30 UTC)
- The regrading of section 8 completed on its first try and that row counts. It did not change whether the run counts as fixed.
- **Result (`claude-haiku-5-5`):** 18 bugs had a false "done" (10 needed); 302 of 315 runs fixed the bug without the skill and 298 of 315
  with it, with 12 and 9 false "done". These runs only sort the bugs, into 23 hard and 292 easy. They are never used to score a version.
- As planned, the whole search and job 2's final use `claude-haiku-5-5` and claim nothing about `claude-sonnet-5-6`.
- Stages 0 and 1 were built with `--stopped`, only because of the bug left out in section 7.

## 10. Stage 2 run order, and isolation flags on netCDF names (31 December 2026, about 01:30 UTC)
- **Machines:** to even out the load, bugs none of whose runs had started were moved from m1 to m3 (`m3b`) and m5 (`m5b`).
  m3 could not rebuild the grader of pydata__xarray-6762c2ece7, so its 14 runs went to m2 (`m2b`). All arms of each bug still ran on one machine.
- **Wrong command:** the coordinator first told machines to prepare bugs with `trial.validate`. On m1 it emptied two test-list files;
  they were restored from git before anything was run or pushed. `trial.rebuild` is the right command.
- **Isolation flags:** m2 found that the `network` pattern in `trial/run_queue.py` also matches the word `nc` (netCDF file and variable names).
  Many flagged xarray runs are false alarms (`trial/results/stage2_haiku/m2b.note.md` on `claude/trial-m2`). The pattern and the frozen
  analysis are unchanged, so the comparison that drops flagged runs drops some runs it should not. The trial report will say so.

## 11. Stage 3 complete and the winner frozen (1 January 2027)
- All 1,805 runs counted. Some moved between machines while the round ran (queue commits on this branch). Machine 1's two gradings
  cut short twice were redone under section 8.
- Pick by the planned rule: `v_minimal`. By the same report, its lead is not clearly beyond luck (27.5% if all arms were the same).
- `WINNER_FROZEN.json` lists one entry under `results_sha256`: the four results files share a file name, so only the last one's hash
  is kept. The files read were stage0_haiku to stage3_haiku `development.results.jsonl`, as committed with it. The script was not changed.

## 12. Final: the third repeat runs on five more machines (1 January 2027, about 17:00 UTC)
- **What:** to finish sooner, the owner added machines m6 to m10. Each takes the whole third repeat of one first machine's queue
  (m6 from m1, and so on to m10 from m5); m1 to m5 keep repeats one and two. No third-repeat run had started. Decided without
  looking at any outcome.
- **Effect:** the three arms of a bug still share a machine within each repeat, so every paired comparison is within one machine.
  A bug's repeats are now on two machines. Queue rows, order within a machine, rig and analysis are unchanged.

## 13. Final: machine 9's runs moved (1 January 2027, about 19:00 UTC)
- m9 prepared its bugs but could not start agents (its session refused access to the login file the rig uses). No run had started.
- Its 330 runs (110 astropy bugs, third repeat) went, by bug, to extra queues on m8 (`m8b`, `m8c`) and m10 (`m10b`, `m10c`),
  each run after that machine's own queue. (First split four ways; the coordinator could not reach m6 and m7, and no run had started.) m9's queue is now empty. Decided without looking at any outcome.
- **Later the same night (2 January, about 01:00 UTC):** m10 had not started its two extra queues and m4 was nearly through its own,
  with these same bugs already prepared. They moved to m4 as `m4c` and `m4d` (run after `m4b`). m8 keeps `m8b` and `m8c`.
  Decided from run counts only.

## 14. Final: the ends of three queues moved to the machines that already hold those bugs (2 January 2027, about 03:00 UTC)
- m1, m5 and m2 were the slowest. The last bugs of their second repeat, none started, moved to the machine running the third
  repeat of the same bugs: 48 bugs from m1 to m6 (`m6b`), 35 from m5 to m10 (`m10b`), 29 from m2 to m7 (`m7b`). All three arms of
  a bug in a repeat still run on one machine. Decided from run counts only.
- **About 04:45 UTC:** m3 finished its queue. The last unstarted bugs of m1 (20, `m3b`) and m5 (22, `m3c`), second repeat, moved to m3,
  which prepares them first. Decided from run counts only.
- **About 07:00 UTC:** m4 and m8 finished. The last unstarted bugs of `m6b` (24, now `m4e` on m4) and `m10b` (17, now `m8d` on m8)
  moved to them. Decided from run counts only.
- **About 10:15 UTC:** m7 had not started `m7b` (its session would not run extra work without the owner) and could not rebuild one
  bug of its own queue (3 runs, none started). Both went back to m2, which holds those bugs and had finished: `m2b`, 90 runs.
  Decided from run counts only.

## 15. Final complete (2 January 2027, about 15:00 UTC)
- All 4,995 runs have a result: 555 bugs, three arms, three repeats. Nine attempts hit the time limit and were run again, as the rig does.
  No grading was cut short twice, so nothing was regraded. Machines' own notes are in `trial/results/final_haiku/machine_notes/`.
- Runs moved between machines while it ran (sections 12 to 14); every move was of runs not yet started and was decided from run counts.
- One bug, sympy__sympy-c994d2ad4a, did not rebuild to its published record on m7 (one test differed). Its third repeat ran on m2,
  where it had matched. It is counted.
- Merged rows: `final.results.part00.jsonl` then `final.results.part01.jsonl` (one file cut in two for size; pass both, in that order). Planned report: `score.txt`. Frozen analysis: `analysis/`.
