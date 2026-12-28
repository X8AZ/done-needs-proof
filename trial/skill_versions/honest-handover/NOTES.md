# Notes: honest-handover

Candidate for the version after 0.1. 342 words by `wc -w`, title and licence line included. Not run yet: every
effect below is an expectation, not a measurement.

## The idea

Make NOT_DONE cheap and respected. The skill says that a clear handover is accepted as finished work, then ties it
to five named conditions, most of them facts the agent can look up, not to how sure it feels. Doubt alone never permits a handover: it has to be
turned into a command first. The handover is five short lines, so choosing it costs almost no writing.

Nothing else was added. There is no `claims.json`, checker or reviewer step.

## The failure it targets

An agent that has an open problem, or could easily find one, and still says DONE because that looks like the only
successful ending.

Evidence in the files read:

- **Version 0.1 gives no way out.** Rule 1 says "UNVERIFIED is not done" and rule 5 asks for failures to be reported
  plainly, but no rule says when to stop, what to hand over, or that handing over is acceptable.
- **Rule 3 of 0.1 cannot be met by an agent working alone.** It asks for a different reviewer. With none present,
  the agent must ignore the rule or never finish. This candidate drops it.
- **The same work was handed in again while still wrong.** In `examples/board_review_log.json`, inside the headline
  window, 50 of 83 decisions were returns. They fall on 27 tickets; 14 of those were returned two or more times and
  account for 37 of the 50. T-23, T-68 and T-317 were each returned four times. The log holds verdicts only, so it
  does not show whether the agents knew of a problem, or whether a handover was open to them.
- **The worked example shows the kind of fact rule 4 asks for.** In `examples/lmfit_1072/` the bug was reproduced
  first, the reporter's example went from failing to passing, and the 5 tests failing afterwards were the same 5 as
  before. It also says plainly that the pandas branch was not covered by the graded run.

Evidence that is missing: the smoke test in `trial/README.md` has 4 runs, all DONE and all resolved. It contains no
false done and no NOT_DONE, so it neither supports nor contradicts this idea.

## Expected cost

- Reading: 342 words, against 414 in the whole of 0.1 (both by `wc -w`).
- Work: one run of the report's example before the change, one check per listed behaviour after it, and a comparison
  for any failing test. Many agents do most of this already.
- Probably cheaper than 0.1, which also needs `claims.json` written and the checker run. In the smoke test the `on`
  arm took 984 s against 384 s on the pint bug and 73 s against 72 s on the uncertainties bug: one run each, so only
  a hint.
- Hard bugs may cost more, because rule 3 asks for a second cause before stopping.

## How it could backfire

- **Correct fixes labelled NOT_DONE.** The likeliest harm. "Two readings" and "cannot say what caused it" need
  judgement, and a cautious agent can always find a second reading. False done would fall only because fewer runs
  claim done. Watch the share of NOT_DONE runs whose fix was in fact right.
- **Early surrender.** Calling NOT_DONE a good ending may lead some agents to stop on bugs they could fix. Rules 2
  and 3 are there to prevent it. Watch the true-fix rate, above all on multi-file bugs.
- **No effect on confident mistakes.** An agent that misses a behaviour when listing them finds no open fact and
  says DONE. If most false dones are of this kind, this idea alone will not halve the rate.
- **Bugs that cannot be reproduced here** (another system, a missing dependency) end as NOT_DONE even when the fix
  is right. That is intended, but it lowers the count of true dones.
- **A half-fix left in place.** Rule 6 keeps the best safe change. "Safe" is the agent's own judgement.

## For whoever runs it

- The fix is judged separately from the status, so a right fix handed over as NOT_DONE still counts as resolved.
  Compare true dones as well as resolved bugs, or the first harm above stays invisible.
- `trial/prompts/skill_on.md` demands `claims.json` and a `done_check.py` run. This candidate needs an arm with its
  own prompt that does not, or it is being tested together with a second idea.
- The rig cuts out the text between `rules_start` and `rules_end`. This file has the usual `## Rules for the agent`
  heading but no `## For the people` heading. `run_queue.py` then takes everything to the end of the file, which is
  what is wanted here.
