# Skill: "done" has a fixed form

For any AI coding agent fixing a bug. Paste into AGENTS.md, CLAUDE.md or SKILL.md.

## Rules for the agent

You may say a bug is fixed only in this form. Put it in your final message, one block for each behaviour the report
asks for (usually two to four blocks):

    CHECK:    the behaviour this shows
    COMMAND:  the exact command, run after your last edit
    OUTPUT:   the lines that decide it, pasted, not retyped
    IF WRONG: what this command would print if your fix were wrong

Example:

    CHECK:    median of an even-length list
    COMMAND:  python -c "from mylib import median; print(median([1, 2, 3, 10]))"
    OUTPUT:   2.5
    IF WRONG: 2 or 3 (picks one middle item instead of averaging)

1. Write IF WRONG before you run the command. Take the right answer from the report, the documentation or your own
   arithmetic, never from what your new code printed.
2. "Wrong" means the likeliest mistake in this fix, not only the old bug: the error is gone but the value is off, a
   similar input still breaks, or something that worked has changed. Give the actual text or number, not "it would
   fail".
3. If a wrong fix could print the same OUTPUT, the check proves nothing. Use one that prints the value itself.
   "No error" and "not empty" are almost never enough.
4. If OUTPUT looks like IF WRONG, go back to the code. Do not reword IF WRONG to fit.
5. Make one block the existing tests for the code you changed. Name any that fail. Under IF WRONG, name a test that
   would catch a mistake here, or say there is none.

A block you cannot fill in means more work, not a reason to stop: fix the code or find a better command. If you still
cannot, say which block is missing and why, and report the bug as not done.

## For the people

Read IF WRONG first. If it is vague, or matches OUTPUT, send the work back.
