# Candidate: generalise

Status: written, never run. No agent has been given this text, so every expected effect below is a guess.

## The idea

One idea: a bug report is an example, not the extent of the bug. The agent must (1) write the cause as a sentence
with a condition in it, (2) search for every other place that cause shows before editing, (3) check those places,
and a few other inputs that meet the condition, in one script run before and after the fix. DONE is tied to that
list. Left out on purpose: `claims.json`, `done_check.py`, the outside reviewer and the other rules of version 0.1.

## The failure it targets, and the evidence

Target: the agent makes the report's example pass, says DONE, and the same cause still fails elsewhere.

What the files I read show:

- `examples/lmfit_1072/`: a real bug with this shape. The report was about list `data`. `result.json` says `_align`
  "had the same hole for a list independent variable", and `patch.diff` changes both places. The README says the
  suite gave the same counts before and after (819 passed, 5 failed, 30 skipped), so passing existing tests did not
  reveal the bug, in either place. This run found the second place; it is an example of the shape, not of the failure.
- `trial/results/smoke/` (4 runs, one model, 2 bugs, development codebases): from the tool calls in the transcripts,
  1 of 4 searched the source for other uses of the faulty expression (`uncertainties`, arm `on`, a grep for other
  powers of ten). I found no such search in the other 3. All 4 fixes nonetheless passed the held-back tests.
- `trial/prompts/task.md` and `describe.md`: the fix is judged on all the behaviours the maintainers' tests check,
  and the report is told to state each distinct one. Step 4 therefore starts with every behaviour the report asks for.

What they do not show:

- That this is the most common failure. That came with the assignment. The smoke test has 0 false done in 4 runs.
- `examples/board_review_log.json` has 50 of 83 hand-ins sent back in its headline window, but only ticket ids and
  verdicts. It gives no reasons, so it cannot say how many were narrow fixes.

## Expected cost (guesses, not measured)

- Against no skill: one or two searches, one script, two script runs. Perhaps 3 to 6 more tool calls on a small bug,
  more when the search finds many places.
- Against version 0.1: probably cheaper, since there is no claims file or checker to run. In the smoke test the `on`
  arm took 984 s against 384 s on the pint bug and 73 s against 72 s on the uncertainties bug, one run each. The pint
  `on` run ran the full suite more than once. This text asks only for the existing tests for the changed code.

## How it could backfire

- **Over-reach.** The agent changes places that were right, or moves the fix into shared code and breaks something.
  This would lower true fixes. Guards: "not affected" needs a reason, one input that must not change is checked,
  existing tests are run, different bugs are left alone.
- **Wrong for a deliberately narrow report.** The smoke test's pint report wants only all-NaN arrays accepted and
  other arrays still refused; a general fix would be wrong. Guards: the exception in step 2 and the last line of step 5.
- **Too many NOT_DONE.** A place the agent cannot check could turn a good fix into NOT_DONE. Watch the true-fix rate
  and count correct fixes reported as NOT_DONE.
- **Ritual.** A weak model may list places it never opened, or pick inputs it knows will pass. Running the script
  before the fix makes this visible but does not prevent it.
- **Wrong expected values.** The script is the agent's own work. If it misreads the right answer, the script agrees
  with the mistake. This text does not address that.
- **Wasted effort** when the bug has a single place.

## For whoever builds the arm

- The file uses the same two headings as version 0.1, so `rules_start = "## Rules for the agent"` and
  `rules_end = "## For the people"` work unchanged.
- `prompts/skill_on.md` demands `claims.json` and `done_check.py`. This candidate needs its own wrapper prompt without
  them, or the comparison tests something else.

## What I read

The files named in the assignment, plus `result.json` and `patch.diff` of the lmfit example, the smoke-test runs,
and part of `run_queue.py`. lmfit-py is a held-back codebase: its worked example is public and was in the assignment, but it
did shape this text, so treat a gain on lmfit-py with extra care. I did not open any other candidate.
