# Notes: "adversary" candidate

## The idea
One idea only: before saying done, the agent changes sides and tries to break its own fix with inputs the report did
not mention (edges, other types, other ways in, the sibling function, and what must not change). The rest serves
that step: expected results are written before the attack runs, a miss has a fixed response, and a clean run ends it.
It drops version 0.1's `claims.json`, `done_check.py` and reviewer rules, so a difference in score between the two
cannot be put down to the attack step alone.

## The failure it targets
A fix that works for the report's example and nowhere else, with a check drawn from that same example.

Evidence in the files read:
- **A real sibling.** `examples/lmfit_1072`: the report was about list `data` reaching a boolean mask in
  `Model.fit`. `result.json` says "`_align` had the same hole for a list independent variable". The patch fixes both
  places. The record does not say whether fixing only the first would have passed the report's example.
- **The tests can be blind to it.** Same example: the suite read 819 passed, 5 failed, 30 skipped both before and
  after the fix. It did not notice the bug, so "the suite passes" says little about whether a fix is complete. The
  pandas branch was not covered by the graded run at all and needed a separate probe.
- **Version 0.1 does not ask for this.** Its rule 2 asks for a real check on "a small known input"; no rule asks for
  inputs beyond the report or for a search for the same mistake elsewhere.
- **Checks do follow the report.** In the smoke test's `uncertainties` run with version 0.1, the two behaviour claims
  in `claims.json` use 3e-324 and 1e-324, both from the report. (Its added test did go further, to a negative value
  and a non-zero uncertainty.)

What the evidence does not show:
- No false done has been observed on this rig: the smoke test had 4 runs, 4 DONE, 4 resolved.
- The board log (50 of 83 hand-ins sent back) holds verdicts, not reasons. It shows false done is common on that
  board, not that narrow fixes cause it.
- Agents already do some of this unprompted. The skill-off `uncertainties` run tried 1e308 and two ordinary values;
  the skill-off `pint` run tried many cases, most of them listed in its report. The gain may therefore be small, and
  would have to come from the sibling search, the expected-first rule and the rule for misses.

## Expected cost (a guess, not measured)
- Text: under 350 words, against 414 for the whole version 0.1 file.
- Work: about 2 to 5 extra tool calls against no skill: one search, one script, one or two runs, sometimes one more
  edit. Attack scripts are usually quick; a repair round is the main extra cost.
- Against version 0.1 it could be cheaper: no `claims.json`, and existing tests run once, for the touched code only.
  In the smoke test, version 0.1 took 984 s against 384 s with no skill on `pint` (the full suite ran more than once)
  and 73 s against 72 s on `uncertainties`. That is one run per cell.

## How it could backfire
1. **Overreach, the main risk to the true-fix rate.** Hunting for breaks can push an agent to widen behaviour that
   should stay strict. The `pint` report says mixed NaN, empty and string arrays must still raise. Guards: the "what
   must not change" attack, and leaving separate or unclear problems alone.
2. **Too many NOT_DONE.** An agent could hold back a good fix over an unrelated oddity. Guard: listed separate
   problems do not prevent DONE.
3. **Excusing a miss as "separate".** The same guard is a loophole: a real gap can be listed and DONE still claimed.
   Read the attack lists of false-done runs for this first.
4. **Soft attacks.** The author picks the attacks and shares its own blind spots; five easy ones give false comfort
   and a more confident wrong DONE.
5. **Wrong expectations.** If the agent guesses the right answer wrongly, it may "repair" correct code.
6. **It does not help** when the agent misread the report itself, or when a requirement stated in the report was
   skipped. The attacks look beyond the report, not back at it.

## Using it in the rig
The arm needs its own prompt file: `skill_on.md` demands `claims.json` and `done_check.py`, which this version does
not use, so drop `copy` and `require` too. Set `rules_start = "## Rules for the agent"`. The file has no "For the
people" heading; `skill_rules()` in `run_queue.py` then keeps everything to the end, which is wanted, because "How to
finish" is part of the rules. Not run: no agent has been given this text.
