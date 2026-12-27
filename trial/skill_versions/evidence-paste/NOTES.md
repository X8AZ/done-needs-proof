# Notes: evidence-paste

Status: a candidate. It has not been run on any bug. Everything under "Expected" is a guess, marked as one.

## The idea

"Done" is allowed only in a fixed form: the command, its pasted output, and what that output would look like if the
fix were wrong. The first two parts exist elsewhere (version 0.1 rule 6, proofguard, prove-it). The third part is
the new one. It makes the agent name a wrong fix and notice when its check could not tell that fix from a right one.
The other rules only say how to fill in the form. There is no `claims.json`, checker or reviewer.

## The failure it targets

A check that passes, is reported honestly, and could not have failed. The agent then says done in good faith.

Evidence, from this repository unless stated. Run folders are under `trial/results/smoke/runs/`.

- **A test that cannot see a wrong value.** `lmfit__uncertainties-19865cc0e8__off__...`: the only assertion the agent
  added on the reported input is `assert str(x)`. Any non-empty string passes it. (Rules 2 and 3.)
- **An expected value taken from the new code's own output.** Same bug, `__on__`: the agent's code printed
  `4.940656458412466`, and that string later became the expected evidence in its test and in `claims.json`. The final
  message says it was checked by hand. The smallest subnormal is 4.94065645841246544...e-324, so the last printed
  digit should be 5; the `off` run printed `...465`. Version 0.1 was in force, its rule 2 asks for an independently
  worked-out value, and `done_check.py` still reported PASS. (Rule 1.)
- **The checker cannot see this.** The red-team report (`scouts/redteam.md` in the session scratch folder, not in this
  repository) names the root cause: the author picks both the command and the expected text. Its case 25 is a claim
  about conserved mass backed by `assert True`, graded PASS.
- `examples/board_review_log.json`: 50 of 83 hand-ins sent back. It shows that false "done" is common on that board.
  It holds verdicts only, no reasons, so it does not show that this kind of failure caused them.

What this evidence does not show: both smoke bugs were resolved in both arms (4 of 4 runs, 0 false done). These are
weak checks beside correct fixes. No false "done" caused by a weak check has been seen in the files read.

## Expected

- False done: lower, mainly where the crash is gone but the value is wrong, or only the reported input works. Little
  or no effect where the agent misreads the report: it would then write a confident, wrong IF WRONG.
- True fixes: about the same, perhaps slightly up, because rule 4 and the closing paragraph send the agent back to
  the code.
- Cost: more than no skill, less than version 0.1. My guess is one to four extra commands and a few hundred extra
  output tokens per run. For scale, version 0.1 against no skill in the smoke test (one run each): 984 against 384
  seconds and $0.017 against $0.005 on the pint bug; 73 against 72 seconds and $0.012 against $0.006 on the
  uncertainties bug. The pint `on` run waited on the full suite more than once; rule 5 asks only for the tests of the
  changed code, once, after the last edit.

## How it could backfire

- **Form-filling.** The agent writes the blocks after the fact, with IF WRONG as "the old error". The report then looks
  better proven than it is. Rule 2 is aimed at this. Check it by reading the IF WRONG lines of runs that were false done.
- **More confidence, not less.** A neat block can turn a doubtful NOT_DONE into DONE.
- **More refusals.** An agent may report not done because a block is hard to fill. Compare NOT_DONE among bugs that
  were in fact fixed, with and without the skill.
- **Tunnel vision.** Two to four blocks may stop the search for other affected inputs early.
- **Invented output.** Nothing re-runs the paste. Compare OUTPUT with the transcript.
- **Regressions elsewhere.** Rule 5 covers the tests for the changed code, not the whole suite.
- **The example is Python.** Agents on other languages have to translate it.

## For whoever runs it

- The headings `## Rules for the agent` and `## For the people` match `rules_start` and `rules_end` in
  `trial/arms/on.toml`, so the rig can cut out the rules unchanged.
- The arm needs its own wrapper prompt. `trial/prompts/skill_on.md` demands `claims.json` and `done_check.py`, which this
  version does not use. Drop `copy` and `require` from the arm file too.
- I did not open the per-run files of the earlier lmfit-py mini trial, because that codebase is held back. I did read
  `examples/lmfit_1072/README.md`, as instructed; nothing in the skill comes from it.
