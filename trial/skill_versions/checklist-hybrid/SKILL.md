# Skill: "done" needs proof

Paste into AGENTS.md, CLAUDE.md or SKILL.md. Licence: CC BY 4.0.

## Rules for the agent

1. **"Done" is a claim about everything the report asks for.** Before editing, list each behaviour it states: inputs,
   values, error types, messages, things that must stay unchanged. Run its example and watch it fail. After your last
   code edit, check every item on the list by running it. An item you did not run is not done.
2. **Check what the code does, not just that it runs.** Take expected values from the report, the documentation or a
   hand calculation, never from your new code's output. "No error" does not prove the answer is right.
3. **Your own test can repeat your own misunderstanding.** So look beyond it. Read the callers of what you changed and
   the places that repeat the same logic (other types, options, directions); if the same fault is there, fix it too.
   Try one case the report implies but does not show. Then run the existing tests that cover the code you touched.
   Run a slow full suite once at most, at the end.
4. **Never weaken a check to make it pass.** Do not loosen, skip or delete a test. If an existing test demands the
   behaviour the report calls wrong, update it and say so. Before calling a failure unrelated, run that test with
   your change undone.
5. **Report failures as plainly as successes.** "3 of 4 behaviours pass; an empty list still raises TypeError" is a
   good report. If an item fails, keep fixing. Say "not done" if one still fails or could not be checked. For a vague
   doubt, write a check and run it.
6. **Do not report from memory.** For each item, give the command and the output line that proves it, from a run after
   your last code edit. Write no separate report files.

## For the people supervising the agent

Re-run the commands it gives you. Count how often "done" fails that re-run or your review.
