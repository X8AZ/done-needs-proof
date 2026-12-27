# checklist-hybrid: version 0.1 with only the weak parts rewritten

Not run or scored. Everything under "Expected" is a guess.

## The idea

Keep 0.1's shape (six numbered rules, the same two headings, the same subjects in the same order) and change a rule
only where it costs time without catching anything, or where an agent working alone cannot follow it.

| 0.1 rule | What happened to it | Why |
|---|---|---|
| 1. `claims.json`, `done_check.py`, paste output | Rewritten: list the behaviours in the report, see the example fail, run every item after the last edit | The file cost time and caught no code fault in the runs below. It also does not exist where only the text is pasted |
| 2. Check what the code does | Kept, shortened; adds "never from your new code's output" | Sound, but "published number, earlier trusted version" rarely fits a bug report |
| 3. A different reviewer must check | Replaced: look beyond your own test, at callers, repeated logic, one implied case and the existing tests | Nobody is there to review |
| 4. Never weaken a check | Kept; adds what to do when an old test encodes the bug, and when a failure looks unrelated | Both come up in ordinary bug fixing |
| 5. Report failures plainly | Kept; adds when to say "not done", and to turn doubt into a check | 0.1 never says which status an unfinished item means |
| 6. Not from memory | Kept; now carries the evidence that `claims.json` carried | One place for evidence |

## The failure it targets

"Done" said after fixing the report's main example while another behaviour it states, or the same fault next door,
is still broken. Rules 1 and 3 carry this.

**No file I read shows this failure happening.** All 4 smoke runs (`trial/results/smoke/`) and all 8 runs of the
earlier lmfit trial (`big-bets/scouts/trial.md`, session scratch) were truly fixed, so there were 0 false "done" to
learn from. The board log (`examples/board_review_log.json`) shows false "done" is common there: 50 of 83 decisions
in the headline window were send-backs. They fall on 27 tickets, 14 of which were sent back more than once. The log
gives no reasons, so it cannot say which rule would have helped. The target is therefore my judgement.

## Evidence for the cuts

From the two skill-on smoke runs (`claude-haiku-5-5`, one run each, so anecdotes):

- **The checker flagged only the agent's own typing.** `done_check.py` reported one failure in each run: pint DNP-002
  (expected `[3. 4.]`, NumPy prints `[3.0 4.0]`) and uncertainties DNP-003 (the pattern `failed` matched `xfailed`).
  Both were cured by editing the claim. Neither was a code fault.
- **It was slow on pint.** From writing `claims.json` (18:29:52) to the end (18:37:46) took 474 of the run's 984
  seconds. The full suite ran three times: once by hand and twice inside the checker. The skill-off run took 384
  seconds in all. Part of the 474 seconds was fixed-length sleeping, not computing.
- **On uncertainties it cost no time** (73 against 72 seconds). Reported cost rose on both: $0.017 against $0.005, and
  $0.012 against $0.006.
- **Rule 3 could not be met.** Both final messages say there was no reviewer to name. The lmfit trial notes say the same.
- **An unproven "unrelated" failure.** The uncertainties skill-on run called a failing timing test unrelated and
  admitted it had not run the original code. Hence the last sentence of rule 4. The baseline method in
  `examples/lmfit_1072/README.md` is the same idea.

## Expected

- Time and cost: below 0.1, mostly from dropping the claims file and repeated full-suite runs. Above no skill, because
  of the list, the search for repeated logic and the final re-check.
- False "done": lower than 0.1 only if false "done" mostly comes from missed behaviours or missed neighbouring code.
- True fixes: level or slightly up, since rule 3 sends the agent to more of the faulty code.

## How it could backfire

- **Rule 3 can widen the patch.** "Fix it too" may change neighbouring code that was right, and break something.
- **The list is only as good as the reading.** A behaviour the agent misreads is misread in the list and in its check.
- **Rule 5 can lower honest "done".** An item that cannot be run (a missing optional package) forces "not done" on a
  correct fix.
- **Rule 4 opens a door.** Permission to update an old test could be used to excuse a regression.
- **No machine-readable record.** Without `claims.json`, `done_check.py` has nothing to re-run; a supervisor must
  re-run the commands by hand. If this version wins, the project has to decide how the checker fits in.
- **"Once at most" can miss a late regression** if the agent edits after its one full run.

## To score it

- Its arm needs its own surrounding prompt: `trial/prompts/skill_on.md` orders the agent to write `claims.json` and run
  `done_check.py`, which would put back the cost this version removes. The arm should also drop `copy` and `require`.
- The headings `## Rules for the agent` and `## For the people` are kept, so `rules_start` and `rules_end` still work.
- I did not open the other candidates' files.
