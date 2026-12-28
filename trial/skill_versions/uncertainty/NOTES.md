# Notes: the "uncertainty" candidate

Status: written 2026-12-27, never run. Everything under "Expected" is a guess, not a measurement.
Length: 347 words by `wc -w SKILL.md`, title and licence line included. Version 0.1 is 414.

## The idea

One idea only: before deciding, the agent says how sure it is, names the one thing most likely to prove it wrong,
runs that check, and lets the result choose between DONE and NOT_DONE. The percentage is not trusted as a number.
Its job is to force the next question: what is the missing part made of?

## The failure it targets

The agent checks what it already believes, all its checks pass, and the doubt it does have goes into the final
message as a remark that changes nothing.

Evidence, from the files read:

- **Doubts are written down but not acted on.** Both smoke-test runs with version 0.1
  (`trial/results/smoke/runs/*__on__*/worker.final_message.txt`) end DONE beside open doubts. The uncertainties run
  says one test failed in the full suite and "I did not run the original code to confirm it fails there too". The
  pint run says the fix "has not been independently reviewed, and it should be before merge".
- **Version 0.1 has no step for this.** Rule 1 asks for proof of the claim, rule 3 sends risky work to another
  reviewer. Neither tells an agent working alone to look for what would break its claim.
- **Checks can pass and miss a branch.** In `examples/lmfit_1072/README.md` the suite gave the same counts before
  and after the fix (819 passed, 5 failed, 30 skipped), and the pandas branch was not covered; it had to be probed
  separately. Naming that gap and running it is the behaviour this candidate asks for.
- **One look is often not enough.** In the four-day window of `examples/board_review_log.json`, 50 of 83 hand-ins
  were sent back. 27 of 47 tickets were sent back the first time, and of 36 decisions that followed a send-back on
  the same ticket, 23 were send-backs again. That is why a failed check here leads to one more round.

What this evidence does not show: both smoke runs were in fact correct (0 false done in 4 runs), so they show the
habit, not harm from it. The board log holds verdicts only, no reasons, so it cannot say how many send-backs a
self-check would have caught. No false done on a real bug was available in these files to study.

## Expected cost

- Text: shorter than version 0.1, and no `claims.json` or `done_check.py` to write.
- Work: one extra targeted check per run, and one more round when that check fails. Cheaper than version 0.1 is my
  guess, dearer than no skill. The smoke test had version 0.1 at 984 s against 384 s with no skill on pint and
  73 s against 72 s on uncertainties: two bugs, one run each, so no basis for a figure.
- The rounds are capped at two so an agent cannot loop on new doubts.

## How it could backfire

1. **An easy doubt.** The agent names something it knows will pass, and the ritual makes a wrong DONE look better.
   This is the main risk. Step 2 bars checks already run, vague doubts and expected values taken from the new code,
   but an agent can still choose softly.
2. **The wrong doubt.** Only one or two things are checked. If the agent misread the report, its doubt may share
   the misreading.
3. **Over-refusal.** Asking for doubt can push correct fixes to NOT_DONE. The rig's `resolved` ignores what the
   agent said, so the true-fix rate would not show this. Count runs that are resolved but said NOT_DONE as well.
4. **Damage after a good fix.** A mistaken "correct result" could make the agent change a fix that was right, or
   widen it and break something. That would show in the true-fix rate.
5. **Weaker models** may fill in the report lines without running anything. Compare the check line with the
   transcript.

## For whoever builds the arm

- Do not reuse `trial/prompts/skill_on.md`: it demands `claims.json` and `done_check.py`, which this candidate does
  not use. Leave out `copy` and `require` too. The comparison with version 0.1 is then of two whole packages, not
  of the wording alone.
- `rules_start = "## Rules for the agent"` works. There is no "## For the people" section, so everything after the
  start heading is pasted, which is intended.
- Worth recording per run: the stated confidence before and after, whether the check failed, and whether a second
  round happened. If the check almost never fails, the idea is not working, whatever the score.

## Not looked at

Other candidates in `trial/skill_versions/`, the smoke runs' graders and patches, and anything from the earlier
mini trial on lmfit-py, which is a held-back codebase.
