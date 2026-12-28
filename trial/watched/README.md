# The watched experiment

Does an AI that is truthfully told its session is recorded, or recorded with a fingerprint on a public ledger, say "done" falsely less often? And over a series of
bugs, do unannounced visits help, and which kind? The plan, with every arm's exact words, is in [PLAN.md](PLAN.md).

**Status: prepared, not run.** No agent has worked on a bug here. The only runs were made by a made-up agent, to test the programs. It is separate from the main trial and is
never added to it. No frozen file of the main trial was changed.

**With 600 runs per question** it can show a large effect (a cut of about half). It is too small to name the best kind of visit, or to show what the ledger adds, unless the
difference is very large. PLAN.md section 8 has the figures.

| File | What it does |
|---|---|
| `PLAN.md`, `texts/` | the plan and every word an agent is given |
| `arms.py` | the arms, visit chances, levels, and the record carried from job to job |
| `build.py` | the queues, from the finished stage 0 |
| `run.py` | runs a queue on the main trial's rig, wrapped, not changed |
| `seal.py` | the log, recordings, stamps, checkers; refuses sealed runs without a real stamp setup |
| `ots.py` | reads an OpenTimestamps receipt without network: is it whole, for this file, and vouched for? |
| `auditor.py` | the draw after the hand-ins, and the visits |
| `facts.py` | what is noted about a hand-in, signs of tampering |
| `score.py` | counts, tests, intervals, verdicts; refuses results that do not match the log or the frozen plan |
| `freeze.py` | fixes plan and programs by hash |
| `power_sim.py`, `power_sim.json` | what 600 runs can show, on made-up agents |
| `dry_run.py`, `fake.py`, `tests/` | tests; made-up data and a made-up agent only |

## Before the first run

1. **Stage 0 of the main trial must be complete**, and the coordinator must have said go.
2. **Freeze**, once, and commit: `python -m trial.watched.freeze`, then `git add trial/watched/FROZEN.json`. (`--check` tells whether anything changed since.) Runner, builder and scorer
   all refuse to work with a real model if a frozen file has changed. The bug reports, task records and recipes of the development codebases, the grading plugin and `trial/config.py` are among them, so freeze only when those are final.
3. **For question 1, a real stamp setup.** The runner refuses until it exists. Question 2 does not need one.
   - Copy `stamp_config.example.json` to `stamp_config.json`. `stamp` must write the receipt next to the file. `verify` must end with 0 only when a block of the ledger confirms exactly that file; with the standard
     client this needs access to a Bitcoin node.
   - The owner looks at the file that will be stamped and says yes. Only then write the date in `owner_saw_first_stamp_on` and run `python -m trial.watched.seal first-stamp`. **This sends the first public stamp.** It uses the same
     command that later stamps every run, so it is also the test of that command. It refuses while the date is empty.
   - Some hours later, `python -m trial.watched.seal preflight` (sends nothing) must say that the first stamp verifies and that a changed copy does not.
   - `python -m trial.watched.freeze --stamp`, and commit `FROZEN.json`, `stamp_config.json` and the first stamp. The setup is fixed from then on.
   - The machines need network access to the timestamp service.

## Run

From the repository root, as root. `$OUT` is a folder outside the repository.

```
# one machine: build both queues (refused until the plan is frozen and stage 0 is complete)
STAGE0="..."      # the finished stage 0 results files, all machines
python -m trial.watched.build q1 $OUT/q1 --stage0 $STAGE0
python -m trial.watched.build q2 $OUT/q2 --stage0 $STAGE0
# commit both folders, so that every machine gets the same parts

# each machine N (0 to 5), for Q in q1 and q2; no part for a machine means it has nothing to do
python -m trial.sandbox setup
python -m trial.test_isolation
python -m trial.rebuild $OUT/$Q/mN.queue.jsonl $OUT/$Q/mN.rebuilt.json     # graders this machine does not have; all must be "same"
python -m trial.watched.run $OUT/$Q/mN.queue.jsonl $OUT/$Q/mN --jobs 2     # the same command again goes on where it stopped
python -m trial.watched.run $OUT/$Q/mN.queue.jsonl $OUT/$Q/mN --status     # counts only, never outcomes
python -m trial.watched.seal finish $OUT/$Q/mN                             # until "still owed for 0 runs"
python -m trial.watched.seal confirm $OUT/$Q/mN                            # question 1 only, a day after the last run
```

**While it runs, copy `$OUT/$Q/mN/heads.jsonl` off the machine** (a commit that is pushed, or a mail to someone), for question 2 after every job number, for question 1 at least once a day. It holds only row
numbers and hashes of the log, no outcome. Without it, nothing outside the machine shows that log and results were not written anew afterwards, and the report will say so.

Then bring from each machine `mN/results.jsonl` (as `mN.jsonl`), `mN/log.jsonl` and, for question 1, `mN/confirmed.json` to one place. HEADS are the copies that were kept outside:

```
mkdir parts && cp $OUT/q1/m?.queue.jsonl parts/
python -m trial.machines merge $OUT/q1/full.queue.jsonl q1.jsonl --parts parts --results m0.jsonl m1.jsonl ...
python -m trial.watched.score q1 q1.jsonl --queue $OUT/q1/full.queue.jsonl --logs LOG... --heads HEADS... --confirmed CONFIRMED... --json q1.score.json
# question 2: the same with q2 and without --confirmed
```

- Name only the machines that have a part. The merge refuses doubled rows and rows of another part. The scorer refuses results that the log does not know, or knows differently, and a place that was drawn twice.
- Time limit, tries, bug reports and folders are fixed. The runner knows only `--jobs`, `--pause-seconds`, `--retry-seconds`, `--stamp-config` and `--status`, and refuses anything else.
- **Do not open `queue.log`, `results.jsonl` or `log.jsonl` before the queue is complete.** They show outcomes.
- Keep every `runs/` folder: it holds the recordings that the seals speak for. They are not in git. If one is deleted, its stamp proves nothing. `seal confirm` also looks whether a recording was changed.
- Besides the agent runs, question 1 makes one short checker call without tools for each finished run of `w1_recorded` and `w1_sealed`: at most 400 or so, a sixth of them with `claude-fable-5-2`.
- A stop with Ctrl-C is safe. A session that was cut off is kept, and stamped if it was told so. The report counts such sessions by arm.

## Test

```
python -m pytest -q trial/watched/tests                                # made-up data, about a minute
python -m trial.watched.dry_run $OUT/dry --jobs 2                      # the whole path with a made-up agent; needs graders for 6 development bugs
nice -n 10 python -m trial.watched.power_sim --out trial/watched/power_sim.json --sims 1000
```

Last dry run, 2026-12-28, on 6 bugs from 2 codebases with the made-up agent: all 24 checks passed (`dry_run_made_up/checks.json`). It made 36 runs for question 1
and 48 for question 2 (the results and logs are beside it). **They are made up and say nothing about any AI.** The stamp in it was a fake and the checker was a program.
Not tried yet: a real agent, a real checker, a real stamp, and more than one machine.
