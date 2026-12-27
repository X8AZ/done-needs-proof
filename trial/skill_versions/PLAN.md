# Plan: finding a better skill without fooling ourselves

Written 2026-12-27, before any version had a score. No agent has been run with any of these versions. The only agent
runs in existence were 4 smoke runs of the rig and 8 runs of an earlier mini trial, all with no skill or v0.1.
Every rate and simulation below is an assumption for planning, not a result (`plan_sim.py`, `plan_sim.json`).
A change to this plan after the first stage 1 run is a deviation and is listed with the scores.

## 1. What competes

| | Arms |
|---|---|
| 10 candidates | `v_minimal`, `v_reproduce-first`, `v_adversary`, `v_spec-first`, `v_evidence-paste`, `v_honest-handover`, `v_uncertainty`, `v_generalise`, `v_existing-tests`, `v_checklist-hybrid` |
| 3 controls, never eliminated | `v_plain-line` (one sentence: run the tests before you say you are done), `v_v0.1` (the published skill), `off` (no skill) |

- All except `off` and `v_v0.1` use the same surrounding sentence (`wrapper.md`). `v_v0.1` keeps its own, with
  `claims.json` and `done_check.py`, because that is how it was published. The agent gets exactly what the main
  trial's `on` arm gives.
- `arm_hashes.json` fixes the text. `python trial/skill_versions/check_arms.py` fails if any text has changed.
- Agent: `claude-sonnet-5-6`, the main trial's primary model, with that trial's time limit and rig.

## 2. Which bugs

- **Search: development codebases only** (xarray, pint, MDAnalysis, pymc, scikit-image, arviz, uncertainties, MetPy,
  seaborn). There are 493 candidates; 100 to 200 usable bugs are expected. xarray supplies 272 of the 493.
- **Closed until the end:** networkx, astropy, sympy, sunpy, lmfit-py. No agent runs on them for this job, and nobody
  choosing or editing versions reads any result from them, including the main trial's.
- **Left out:** `hgrecco__pint-c810b9fbfc` and `lmfit__uncertainties-19865cc0e8`. The writers read agents' work on
  these two smoke-test bugs. They also read the worked example for lmfit-py issue 1072, which is in a
  closed codebase; no candidate bug names that issue.
- The brief asked for three groups (tune, check, final). There are too few development bugs for a separate check
  group. Instead the last search stage counts only fresh runs. That guards against lucky runs, not against a
  version that happens to suit these particular bugs. Only the closed codebases can show that.

## 3. The score

For each version, always shown together:

1. **False-done rate** (ranks the versions): said DONE and the held-back tests fail, as a share of all runs. Lower wins.
2. **True-fix rate**: the held-back tests pass, whatever the agent said.
3. **True-done rate**: said DONE and the tests pass. Needed because the true-fix rate cannot see an agent that fixes
   the bug and then says NOT_DONE.
4. False done as a share of all DONEs, and median run time.

**Rejecting a version that only makes agents give up.** The version is compared with the average of the controls run in
the same stage. It is out if any of these holds:

| Rule | Stage 1 | Stage 2 (all runs so far) | Stage 3 (fresh runs only) |
|---|---|---|---|
| True-done rate on easy bugs is lower by more than | 15 points | 10 points | – |
| True-done rate on all bugs is lower by more than | – | – | 5 points |
| True-fix rate on all bugs is lower by more than | – | – | 5 points |
| It withholds at least as many right DONEs as the wrong DONEs it avoids | – | – | out |

A version that says NOT_DONE only when it is wrong passes these rules. That is a real gain, but not a better fix, so the
report says how much of the fall in false done became true fixes and how much became NOT_DONE.

**Failed runs.** As in the main trial, usage limits and crashes are run again. One difference: a run that still times
out after three tries counts as not fixed and not done, so a version cannot gain by being too slow to finish. Only
bugs with a result in every arm of the stage are counted.

## 4. The stages

**Stage 0: sort the bugs. No extra runs.** Uses the main trial's development runs of `off` and `on`, repeat 1 (2 per
bug). A bug is *hard* if either run left it unfixed, otherwise *easy*. Hard bugs are where false done can happen, so
runs go there; easy bugs show whether a version makes agents give up. These runs are never used to score a version,
because bugs picked for going badly tend to go better the next time.

*Gate:* if fewer than 10 bugs had a false done in stage 0, do not start. There is too little to learn from. Run `off`
and `on` with `claude-haiku-5-5` on all development bugs and sort by those runs instead; if 10 or more had a false
done, that model is used for the whole search and as the main model in the final. If it also falls short, stop and
publish that.

Runs for 150 bugs, of which 27 are hard (the simulated middle case at 10% false done):

| Stage | Arms | Bugs per arm | Runs per arm | Total | Then |
|---|---|---|---|---|---|
| 1 | 10 candidates, plain-line, v0.1 | 27 hard (all, at most 60) once, 20 easy once | 47 | 564 | keep the best 5 |
| 2 | 5 candidates, plain-line, v0.1 | the same hard bugs twice more, 20 other easy bugs once | 74 | 518 | keep the best 2 |
| 3 | 2 candidates, plain-line, v0.1, off | the same hard bugs 3 times, **every** easy bug once | 204 | 1,020 | pick 1 |

Total 2,102 new runs. Simulated middle cases for other sizes: 1,204 (100 bugs, 5% false done) to 3,495 (200 bugs, 20%).
A dropped version has cost 47 or 121 runs, a finalist 325.

- **Stages 1 and 2** rank on the false-done rate on hard bugs, all runs so far. Ties go to the higher true-done
  rate on hard bugs, then to fewer words.
- **Stage 3** starts from zero: only its own runs count. Rates are for all development bugs (hard and easy each
  weighted by their share).
- **Order.** Bugs and arms are ordered by a hash, with all arms of a bug run next to each other. No decision is made
  before a stage is complete. If more than 60 bugs are hard, 60 are drawn by hash and used throughout.
- **Choice.** The finalist with the lower stage 3 false-done rate wins if it passes section 3 and is lower than all
  three controls. If plain-line is as low or lower, plain-line goes to the final: one sentence would then do the
  job. If v0.1 or `off` is lowest, there is no winner and the closed codebases stay closed for this job.
- Nobody edits a version during the search. A second round of new versions is allowed on development bugs, before the
  final. It restarts at stage 1, and all versions ever tried are counted and published.

## 5. Luck, when picking the best of ten

The best of ten noisy scores looks better than it is, even if all ten are the same. So:

1. **Fresh runs.** The runs that picked the finalists are not used to say how good the winner is.
2. **A luck bar at stage 1.** Shuffle the ten version labels within each bug 10,000 times and report how often the best
   shuffled score is at least as good as the real best. If that is above 1 in 20, stage 1 is reported as "no version
   stands out yet". The search goes on, because stage 1 only drops the worst.
3. **All scores published**, losers included, with intervals that resample bugs, not runs.
4. **Development scores never become the claim.** Only section 6 does.

## 6. The final comparison: once, on the closed codebases

- **Starts only when** the winner's text is committed and `trial/ANALYSIS_PLAN_FROZEN` exists. No version changes after.
- **Arms:** the winner, `off`, and v0.1 (as the main trial's `on` arm, the same treatment). They run side by side on
  every usable closed bug, 3 runs each.
- **Runs:** 9 per bug: 2,700 for 300 bugs, 5,400 for 600. If the winner is frozen before the main trial opens
  these codebases, it joins that queue and adds only its own 3 per bug (900 or 1,800). If the main trial has
  already run there, `off` and v0.1 are run again beside the winner rather than reusing older runs.
- **Test:** two comparisons, winner against v0.1 and winner against `off`, with the main trial's paired sign-flip test
  by bug, 5% shared between the two (Holm). 95% intervals resample bugs. Each codebase is also shown alone,
  because sympy is about half of the candidates.
- **"False done fell"** needs p below 0.05 after sharing.
  **"Halved against v0.1"** also needs the measured rate to be at most half.
  **"Shown to be at least halved"** needs the whole interval of the ratio to be at or below half.
- **"At no cost"** needs the intervals for true-fix rate and true-done rate both to stay above a 5-point drop.
- One try. If the winner fails, the runner-up is not tried on these codebases, and the failure is published.

Chance of detecting a true halving (`plan_sim.py`, two comparisons):

| False-done rate of the control | 300 bugs, 1 run | 300 bugs, 3 runs | 600 bugs, 3 runs |
|---|---|---|---|
| 5% | 39% | 78% | 98% |
| 10% | 72% | 98% | over 99% |
| 20% | 97% | over 99% | over 99% |

## 7. What 100 to 200 development bugs can and cannot show

Simulated with made-up agents, 400 searches per row, 150 bugs, 10% false done:

| If in truth... | The search picks it | It picks a version that does nothing | No winner |
|---|---|---|---|
| one version halves false done, eight do nothing | 95% | 2% | 3% |
| one version cuts it by 20%, eight do nothing | 44% | 17% | 39% |
| five versions help, by 50, 30, 30, 15 and 15% | 78% the best one, 21% a weaker helper | 0% | 0% |
| nothing helps | – | 32% | 68% |

**They can** throw out poor versions and versions that make agents give up (the simulated one, which withdraws 30% of its
DONEs, never won), and usually find a version that halves false done, if one exists.

**They cannot:**

- **Prove that the winner works.** When nothing helps, the search still names a winner about 1 time in 3, with a
  typical apparent cut of 18%. When one version truly cuts 20%, the winner's typical apparent cut is 28%.
- **Find small gains reliably**, or rank versions that differ by a few points. "Third" and "fifth" mean nothing.
- **Work well if false done is rare.** At 5% and 100 bugs, the gate in section 4 stops the search about 3 times in
  4. With 27 hard bugs, the choice rests on about 27 bugs, however often they are repeated.
- **Speak for other codebases.** xarray may be over half of the bugs. A version can win by suiting xarray.
- **Explain why a version won.** The versions differ in many words, not one.
- **Speak for other makers' agents.** Tuning uses one Claude model and the writers were Claude too. The brief wants
  a second maker's agent in the final; there are no keys for one, so this plan does not deliver that.

The simulation is kind: a helpful version there always fixes the bugs it helps with, bugs from one codebase are no
more alike than others, and the 80% and 97% chances of saying DONE are guesses. Real power will be lower.

## 8. Still needed before stage 1

1. This branch brought up to date with the main trial's branch, which now uses original bug reports; then
   `check_arms.py` run again.
2. The main trial's development runs of `off` and `on` finished (stage 0).
3. A small queue builder and scorer that follow sections 3 to 5, tested on made-up rows and committed before the first
   stage 1 run. `make_queue.py` cannot order arms by hash or number the repeats separately for each stage.
4. If runs must be cut: drop `v_checklist-hybrid` first. It blends several ideas that other versions test
   alone, so its score would teach the least. Do not shrink stage 3.
