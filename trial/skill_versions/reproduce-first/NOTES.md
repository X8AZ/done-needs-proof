# reproduce-first: notes

Status: written 2026-12-27, never run. Everything under "Expected" is a guess, not a measurement.

## The idea

Turn the bug report into a failing script before touching the source. "Done" means that script now passes and the
agent can say why it failed before. Two details carry most of the weight:

- one check per behaviour in the report (rule 1), not one check for the headline symptom;
- the explanation has to predict another failing input, seen to fail before the fix (rule 3), so a fix for only the
  reported example shows up while there is still time to widen it.

One line goes beyond the idea: rule 5, run the existing tests for the changed code once. All four smoke runs already
ran existing tests; without the line, defining "done" by the script alone might make agents stop doing so.

## The failure it targets

A check written after the fix, by the agent that wrote the fix, tends to agree with the fix. It passes, the agent
says DONE, and a case that the report described or implied is still broken.

What the files show:

- **Agents check after the fix, not before.** In the four smoke transcripts (`trial/results/smoke/runs/*/worker.transcript.jsonl`),
  three agents ran the report's main example on the unfixed code, as a throwaway one-liner. The fourth (pint, skill
  off) edited the source at tool call 3 and first ran anything at call 4. In none of the four was the check script
  or regression test the agent kept ever run on the unfixed code; all were written after the source edit.
- **Version 0.1 does not ask for it.** None of its six rules says to reproduce the bug or to see a check fail first.
  A `claims.json` entry that would also have passed on the broken code satisfies `done_check.py`. The reviewer
  prompt (`trial/prompts/review.md`) does ask "Would it have failed on the unfixed code?", but here there is no
  reviewer, so the author has to ask it.
- **One precedent.** The lmfit #1072 example reproduced first with the reporter's own script (red, then green). Its
  diagnosis also found the same hole in a second place, `_align`, which the reported example did not name. That is
  the pattern rule 3 asks for. It is one run, with no control.

What the files do not show:

- No false "done" caused by this. The smoke runs were 4 of 4 resolved with 0 false done, and both
  bugs were fixed with the skill off as well as on.
- `examples/board_review_log.json` has 50 of 83 hand-ins sent back, on 27 tickets, 14 of them more than once. It
  records verdicts, not reasons, so it shows that false "done" is common on that board, not that this is why.

## Expected cost

- Against no skill: one extra script, one run of it before the fix and one or two after. Perhaps 3 to 6 more tool
  calls and a longer final message.
- Probably cheaper than version 0.1, which needs `claims.json` and `done_check.py`. In the smoke test 0.1 took 23
  and 17 tool turns against 7 and 11 with no skill, and on pint 984 s against 384 s, mostly because the full test
  suite was run three times. Rule 5 says once, and only the tests for the changed code. Two bugs, one run each: a
  direction, not a rate.

## How it could backfire

- **The script inherits a misreading of the report.** The agent writes both, so a wrong expected value goes red, then
  green, and the DONE looks better supported than it is. This is the main limit of the idea; rule 1's "from the
  report or the documentation" only reduces it.
- **False confidence.** Red then green on the reported example may make an agent surer of a narrow fix. If rule 3 is
  skipped with "no other input can reach the fault", nothing catches it. Look for that phrase in transcripts.
- **More NOT_DONE on bugs that were fixed.** Some bugs are hard to reproduce (platform, timing, missing optional
  package). Rule 6 tells the agent to leave its best fix in place, so the fix still counts, but its DONE is lost.
  Report the NOT_DONE rate on resolved runs beside false done.
- **Over-wide fixes.** Hunting for one more failing input could lead to changing behaviour nobody reported. Watch
  broken existing tests.
- **Time on small bugs.** For a one-line fix the script can cost more than the fix.
- **Skipped order.** An agent can edit first and write the script afterwards. The transcript shows this (first run
  of the script against first source edit), so compliance can be counted.

## To run it

`SKILL.md` keeps the two headings `trial/arms/on.toml` cuts at, so `rules_start` and `rules_end` need no change.
The arm needs its own prompt file: `trial/prompts/skill_on.md` demands `claims.json` and `done_check.py`, which this
version does not use. Leave `copy` and `require` empty. The file has no YAML header; a tool that loads skills by
name needs one added.
