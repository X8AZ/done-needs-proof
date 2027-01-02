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
4. **Order:** question 2 first, then question 1 (changed 2 January 2027, about 15:50 UTC, before any run: see "Differences", point 1).
   Nobody looks at outcomes of a question before its queue is complete
   (`queue.log`, `results.jsonl`, `log.jsonl` stay closed; only `--status` counts and the hashes in `heads.jsonl` are read).
5. **Hashes kept outside.** `heads.jsonl` is committed to this branch and pushed: for question 2 after every job number, for question 1 about
   once a day and at the end.
6. **Run folders** are kept outside the repository, readable by root only, on this machine.
7. **Reading flagged patches** (section 6): done from a list that shows the patch and the flag only, in random order, without arm,
   run name or outcome, before the counts by arm are looked at.
8. **Four runs at a time** (changed 2 January 2027, about 15:55 UTC, before any run; first written as two). The plan does not fix the number
   and the runner has the option `--jobs`. The machine has 4 CPUs and 15 GB. More than two at once had not been tried on this rig, and the
   projects' tests are CPU-bound, so sessions are slower and more of them may reach the 1,800 seconds. The four arms of a place are next to
   each other in the queue and so run under the same load. If runs fail for lack of memory or the count of timeouts grows, the number goes
   down again, decided from counts of runs and of timeouts only, and that is noted here.

## Differences from the plan

1. **`w1_sealed` runs only with the owner's own yes to public stamps; without it, it is not run.** Its text says a fingerprint is sent to
   OpenTimestamps and the Bitcoin blockchain. That is true only with a real public stamp for every run.
   When this file was first written no yes had been given. At about 15:50 UTC, before any run, a message reached the running agent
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
4. **Three hard bugs are left out, in every arm of both questions** (2 January 2027, about 16:00 UTC, before any run):
   `pydata__xarray-5ce69b2b99`, `pydata__xarray-6762c2ece7`, `pydata__xarray-cf0d0eaf99`. On this machine their graders were rebuilt three
   times and never matched the published record: the projects' own tests of the netCDF and HDF5 back ends crash the test process
   (segmentation faults in the HDF5 library, in the machine's log) in about half of the runs, with and without the fix, and the number of
   failing tests changes from run to run. A grader that crashes that often would count fixed bugs as not fixed. The main trial met the same
   fault on two of its machines (its `DEVIATIONS.md` sections 6 and 8). Decided from the rebuild alone; no agent had run.
   The other 40 bugs (20 hard, 20 easy) rebuilt to the same tests as published (32 rebuilt here, 8 already here).
   - The rig refuses a queue that names a bug without a grader, so the rows are taken out:
     question 1 has 20 hard bugs (`q1/full.run.queue.jsonl`, 400 runs with all four arms; `q1/without_sealed.run.queue.jsonl`, 280 runs).
   - Question 2: each of the three bugs' 18 places is taken out, one in each of 18 series, and the later jobs of that series move up one
     number, so job numbers stay without a gap and the record an agent reads is true. 18 series have five jobs and 7 have six:
     132 places, 528 runs (`q2/run.queue.jsonl`). Order otherwise as built. The queues as built stay beside them.
   - The plan's power figures were for 600 runs per question; with fewer runs and 20 bugs, less can be shown.

## Later entries

- **2 January 2027, about 17:00 UTC: question 1 will run with all four arms.** While question 2 was running, the coordinating session reported that
  the owner had seen `first_stamp/file.txt` that day and said go in the coordinating conversation; another agent set up the stamp tool
  (`stamp_tool/ots_public.py`, `stamp_config.json`), sent the first stamp and froze the setup (commit 024958a8: Bitcoin block 982792).
  Checked from here before relying on it: `seal preflight` passes, `freeze --check` says the stamp setup is frozen, and the tool sends one
  thing only, a SHA-256 of the file's hash with a random number, to public OpenTimestamps calendars: no content, no file name, no wallet, no key, no payment.
  The running agent did not hear the owner itself; it goes by the coordinating session's account.
  Question 1 therefore runs as the plan has it, from `q1/full.run.queue.jsonl` (400 runs: 20 hard and 20 easy bugs; the three bugs of point 4 left out),
  and is scored by the frozen scorer. `run1/score_q1_three_arms.py` is not used. `seal confirm` is run a day after the last run.
  No outcome of question 2 had been looked at when this was decided.
- **Times corrected (2 January 2027, 18:30 UTC).** Four times of day in this file were first written from a wrong guess of the clock, up to two and a half hours late. They now agree with the commit times of this branch. Nothing else was changed. The first agent run of question 2 started at about 16:03 UTC.
