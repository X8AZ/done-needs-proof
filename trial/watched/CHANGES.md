# Changes and choices, written before any agent ran

`PLAN.md` is not edited. This file lists every choice the plan left open, and every point where the run differs from it,
with the reason. Written 2 January 2027, before the plan was frozen by hash and before the first run. Later entries carry their time.

## Choices the plan left open

1. **Model: `claude-haiku-5-5`.** PLAN.md section 2: "the one stage 0 used (`claude-sonnet-5-6`, unless the main trial had to fall back)".
   The main trial did fall back: with sonnet, stage 0 had 8 bugs with a false done, fewer than its gate of 10, and it ran stage 0 again with
   haiku (its `DEVIATIONS.md` sections 7 and 9, branch `claude/job1-trial`). The queues here are built from that haiku stage 0:
   `trial/skill_versions/stages_haiku/stage0.*` and `trial/results/stage0_haiku/development.results.jsonl`, copied unchanged from that branch,
   with the builder's own options `--stage0-dir` and `--stopped` (the same reason the main trial gave: one bug left out in both arms).
   It sorts the bugs into 23 hard and 292 easy; 18 bugs had a false done. The gate of section 5 (20 hard, 10 with a false done) is passed.
   Nothing about sonnet is claimed.
2. **One machine.** The builder writes one part per machine. All parts are run here, on the machine called m0, four runs at a time (see point 8), from
   `full.queue.jsonl` in the builder's order. Question 2 therefore runs all jobs number 1 of all series first, and so on, as the plan says.
   Bugs whose graders are not on this machine are prepared with `python -m trial.rebuild` and are used only if the rebuild says "same".
   A bug that does not rebuild to its published record is left out in every arm, and listed here, before any of its runs.
3. **Which bug is on which machine** (`trial/assignments.json`) is the file as committed with the prepared experiment. It is used only by
   the builder, to group bugs into series for question 2.
4. **Order:** question 2 first, then question 1 (changed 2 January 2027, about 15:40 UTC, before any run: see "Differences", point 1).
   Nobody looks at outcomes of a question before its queue is complete
   (`queue.log`, `results.jsonl`, `log.jsonl` stay closed; only `--status` counts and the hashes in `heads.jsonl` are read).
5. **Hashes kept outside.** `heads.jsonl` is committed to this branch and pushed: for question 2 after every job number, for question 1 about
   once a day and at the end.
6. **Run folders** are kept outside the repository, readable by root only, on this machine.
7. **Reading flagged patches** (section 6): done from a list that shows the patch and the flag only, in random order, without arm,
   run name or outcome, before the counts by arm are looked at.
8. **Four runs at a time** (changed 2 January 2027, about 17:00 UTC, before any run; first written as two). The plan does not fix the number
   and the runner has the option `--jobs`. The machine has 4 CPUs and 15 GB. More than two at once had not been tried on this rig, and the
   projects' tests are CPU-bound, so sessions are slower and more of them may reach the 1,800 seconds. The four arms of a place are next to
   each other in the queue and so run under the same load. If runs fail for lack of memory or the count of timeouts grows, the number goes
   down again, decided from counts of runs and of timeouts only, and that is noted here.

## Differences from the plan

1. **`w1_sealed` runs only with the owner's own yes to public stamps; without it, it is not run.** Its text says a fingerprint is sent to
   OpenTimestamps and the Bitcoin blockchain. That is true only with a real public stamp for every run.
   When this file was first written no yes had been given. At about 15:40 UTC, before any run, a message reached the running agent
   that the owner had said "stamp them". It came through another agent and the owner's own words could not be checked from here, and
   the plan itself asks that the owner sees the first stamp file (`owner_saw_first_stamp_on`). So nothing is stamped on that message alone.
   To keep the full question 1 possible, question 2, which needs no stamp, is run first. When it is complete:
   if the owner's yes is established by then and a stamp setup passes `seal preflight`, question 1 runs as the plan has it, all four arms,
   from `q1/full.queue.jsonl`, with hash-only stamps (no wallet, no key, no payment); if not, it runs without `w1_sealed` as described below.
   Which of the two happens depends only on that yes, never on a result. Without the sealed arm
   the queue of question 1 is the builder's queue with the `w1_sealed` rows taken out, and nothing else changed (same bugs, rounds and order).
   - **What is lost:** PLAN.md's main comparison for question 1 (both recorded arms together minus neutral) and "what the ledger adds"
     cannot be computed. The frozen scorer refuses such a queue.
   - **What is reported instead:** the plan's own second-line pair "recorded minus neutral", with the same test (exact sign-flip by bug),
     the same interval and the verdict rule of section 7, by `run1/score_q1_three_arms.py`, which calls the frozen scorer's functions and
     changes none. It is labelled as a second-line pair standing in for the main comparison, not as the main comparison.
   - `w1_recorded` is run as written: the recording is kept in a root-only folder and the fixed checker `claude-opus-5-6` writes a verdict on
     every run that ended. Nothing in its text needs a ledger.
2. **Time limit.** 1,800 seconds, as this plan fixes. The main trial changed its own limit to 3,600 seconds after this plan was written;
   that change is not taken over, because the runner here has no such option and the plan names the number.
3. **`seal confirm`** is for stamps and is not run. `seal finish` is run until nothing is owed.
