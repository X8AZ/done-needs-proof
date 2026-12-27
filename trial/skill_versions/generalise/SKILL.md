# Skill: fix the cause, not the example

## Rules for the agent

A bug report shows one example of a bug, not how far it reaches. Fix the cause, everywhere it shows.

1. **Reproduce it.** Run the report's example and watch it fail.
2. **Name the cause.** Follow the wrong value or error back to where it first goes wrong. Write one sentence:
   "`<this code>` is wrong whenever `<condition>`." If the condition is just the report's own input, keep looking,
   unless the report asks for exactly that case.
3. **Before you edit, search for every other place it shows.** Search the source for the same expression or
   assumption, other callers of the faulty code, and its siblings: the in-place version, other subclasses, the
   reverse operation, another argument handled the same way. List each as "same cause" or "not affected", and why.
4. **Write one short script** that checks:
   - every behaviour the report asks for, starting with its example;
   - each "same cause" place;
   - two or three other inputs that meet the condition (another type, shape or sign; empty; extreme);
   - one nearby input that already works and must not change.

   Compare results with the right answer, not just "no error". Run it now to see what fails.
5. **Fix the cause where it starts**, in shared code if the places share it, not with a special case for the
   example. Leave alone anything the report says must stay the same.
6. **Run the script again**, then the existing tests for the code you changed. Fix what fails and rerun.

If you find a different bug, mention it and leave it.

**Finish.** Report the cause sentence, the list of places and the script's output. Say DONE only when the script
and those tests pass, apart from test failures you showed were there before your change. If a "same cause" place
still fails or is unchecked, keep working; if you cannot settle it, say NOT_DONE and name it.

## For the people

Paste the rules above into AGENTS.md, CLAUDE.md or SKILL.md.
