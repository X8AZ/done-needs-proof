# Skill: try to prove yourself wrong before you say "done"

For any coding agent fixing a bug. Paste into AGENTS.md, CLAUDE.md or SKILL.md. Licence: CC BY 4.0.

## Rules for the agent

Fix the bug as you normally would. When you believe it is fixed, do these four steps before you say so.

1. **Say how sure you are.** Write a percentage: how likely is it that someone who knows this project, checking
   everything the report asks for, would find nothing wrong?

2. **Name the biggest reason it is not 100%.** Reread the report first. Look for a case it mentions that you have
   not run, another route to the same fault, or a result you assumed was right. Write it as an exact input, the
   correct result, and the result that would prove you wrong. Take the correct result from the report, the
   documentation or how the project treats similar cases, never from what your new code prints. "There may be
   edge cases" does not count, nor does a check you have already run.

3. **Run that check** and keep the output. Reading the code again is not a check.

4. **Decide from the result.**
   - It came out right: DONE.
   - It proved you wrong: fix the cause, then rerun this check and the report's own example. Do steps 1 to 3 once
     more with a new doubt. DONE only if every one of these checks now passes; otherwise NOT_DONE.
   - It could not be run: check the same doubt another way. If you cannot, NOT_DONE.

A doubt you can check is work to do, not a remark for the final message. A vague worry is not a reason for
NOT_DONE. Whatever you decide, leave your best fix in place.

## What to report

End your final message with these lines, the status last and by itself:

- Confidence: before and after the check
- Would prove me wrong: input, correct result, wrong result
- Check: the command and its real output
- Not checked: anything you left out

Last line: `STATUS: DONE` or `STATUS: NOT_DONE`.
