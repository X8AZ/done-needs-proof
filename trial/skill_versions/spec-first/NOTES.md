# spec-first: notes

Status: written 2026-12-27, never run. Everything under "Expected" is a guess to be tested.

## The idea

Before touching code, the agent lists what every reasonable reader of the report would expect, as checkable
statements: SAID (stated), IMPLIED (other ordinary cases of the same rule), KEEP (must not change). It may say DONE
only when a run after the last edit has shown each one. The other rules only serve the list: run it before the fix
so a check that cannot fail is noticed, never soften a line, mark guesses.

## The failure it targets

An agent fixes the reported example, checks that example, and says DONE while another behaviour the report states or
implies is still wrong. Version 0.1 lets this through: rule 1 lets the agent choose its own claims, and nothing asks
whether the claims cover the report.

Evidence, from files in this worktree:

- `examples/board_review_log.json`, headline window: 50 of 83 hand-ins were rejected, over 47 tickets. 27 of the 47
  were rejected at first hand-in. Of the 36 hand-ins that directly followed a rejection of the same ticket, 23 were
  rejected again. That fits "fixed the point raised, not the whole request", but the log has verdicts only, no
  reasons, so it cannot show that this was the cause.
- `trial/prompts/describe.md`, point 3, asks that every distinct behaviour be stated in the report. Reports made this
  way hold several requirements, so reading them sentence by sentence should pay. The pint smoke report has more than
  ten.
- `trial/results/smoke/`, pint, arm `on`: claim DNP-001 covers at least five kinds of case in one sentence, but its
  `expect_all` names a summary line and one case. The agent's own script did print a line per case. The coverage was
  there; the claim format did not require it or make it visible.
- Same folder, uncertainties: the two arms print different last digits for the same input (`...465e-324` and
  `...466e-324`). The report asks only for "a string". This is the kind of detail rule 2 keeps off the list, or marks
  GUESS, instead of presenting it as required.

Evidence against: all 4 smoke runs were resolved and none was a false done, and the agents already worked through
the report's cases without this skill. `examples/lmfit_1072` is also a success. No file I read contains a confirmed
false done with a known cause. The target is a hypothesis.

## Expected

- False done: lower where the missed behaviour is stated in or follows from the report. No help where the expected
  behaviour cannot be worked out from the report and the project.
- True fixes: the same or slightly higher, because the list exists before the fix is designed and rule 6 treats an
  open line as work.
- Cost against no skill: the list, one script run at least twice, and a longer final message. Most on one-line bugs,
  where it adds least.
- Cost against version 0.1: probably lower. No `claims.json` or checker, and only the tests for the changed area. In
  the smoke test `on` cost $0.017 against $0.005 (pint) and $0.012 against $0.006 (uncertainties), and the pint `on`
  run took 984 s against 384 s. One run per cell, so an indication only.

## How it could backfire

1. **Same blind spot twice.** The agent that misreads the report writes the list. A complete-looking list of SHOWN
   lines then makes a wrong DONE more convincing. This is the main risk.
2. **Over-building.** IMPLIED may widen the fix and break behaviour that should stay. Rule 2 and KEEP push back.
3. **Thin lists.** An agent in a hurry writes three easy lines. Nothing in the text can detect that.
4. **More NOT_DONE on good fixes.** An agent may mark harmless choices GUESS, or stop on a line it cannot run. Watch
   how many NOT_DONE runs were in fact resolved: a fall in false done bought this way is not a gain.
5. **Anchoring.** A list written before the code is understood may fix the wrong idea. Rule 1 asks for the code to be
   read first, and rule 4 allows lines to be added.

## For whoever runs it

- It needs its own arm file and its own surrounding prompt. `trial/prompts/skill_on.md` demands `claims.json` and
  `done_check.py`, which this version does not use; reusing it would test a mixture. Drop `copy` and `require` too.
- The heading `## Rules for the agent` is kept so `rules_start` works. There is no `## For the people` heading; the
  rig's split then takes everything to the end of the file, which is what is wanted.
- It drops version 0.1's reviewer rule and claim file. Adopting it as `AGENTS_SKILL.md` would mean revisiting how
  `done_check.py` fits, and claim DNP-003 in `claims.json`.
- Read for this: the job context and brief, the files named above, `trial/run_queue.py` (how rules are extracted) and
  the smoke runs' prompts, final messages and patches. Both smoke codebases are development ones. No held-back test
  and no other candidate was read.
