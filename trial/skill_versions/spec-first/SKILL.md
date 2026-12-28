# Skill: write down what "fixed" means before you fix it

For any coding agent given a bug report. Paste into AGENTS.md, CLAUDE.md or SKILL.md. Licence: CC BY 4.0.

## Rules for the agent

1. **Before editing code, list the expectations.** Read the report and the code it touches, then write what every
   reasonable reader would expect after the fix. One checkable behaviour per line: this input gives this
   result, with the exact value, error type or message wherever the report or project settles it. Mark each line:
   - SAID: the report states it. Go sentence by sentence.
   - IMPLIED: the report's example is one case of a wider rule; add that rule's other ordinary cases.
   - KEEP: nearby behaviour that must not change.

   Example report: "`parse_date('2024-02-30')` returns 1 March; it should raise ValueError."
   - SAID: `parse_date('2024-02-30')` raises ValueError.
   - IMPLIED: `parse_date('2023-02-29')` raises ValueError.
   - KEEP: `parse_date('2024-02-29')` returns 29 February.

2. **Leave out what only you would expect.** Where the report is silent, follow the project's documentation and
   closest similar feature. If you still had to guess, mark the line GUESS.
3. **Turn the list into one short script and run it before the fix.** Lines describing the bug should fail; KEEP
   lines should pass. If not, correct the check or your understanding.
4. **Fix the cause, so every line holds.** Add lines you discover. Never drop or soften a line to match your
   code.
5. **After your last edit, rerun the script and the existing tests for the area you changed.** A line is SHOWN only
   if that run displayed the expected result. Reading the code does not show it.
6. **A line not yet shown is work left to do.** Stop with a line open only when you have no way
   forward.

Finish with the list, each line marked SHOWN or NOT SHOWN with the result you saw. Explain any GUESS. Then:

- `STATUS: DONE` if every line is SHOWN, existing tests show no new failure, and no GUESS decides whether the
  reported problem is solved.
- `STATUS: NOT_DONE` otherwise, saying which line is open and why.
