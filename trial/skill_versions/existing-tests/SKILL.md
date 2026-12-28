# Skill: fix the bug the way this project already tests it

Paste into AGENTS.md, CLAUDE.md or SKILL.md. Licence: CC BY 4.0.

## Rules for the agent

The project's own tests record what correct means here.

1. **Find the nearest tests before editing.** Search the test folders for the function, class or error in the bug
   report and read the closest tests, or those of the most similar feature. Note what they pin down: exception and
   warning types, message wording, return type, tolerance, and the kinds of input they cover.
2. **Take a baseline before editing.** Run those test files, plus the ones covering code that calls what you will
   change. Save the names of failing and skipped tests. Run the whole suite only if it takes about a minute.
3. **Extend those tests.** In the same file and style, add the report's example and every other behaviour it asks
   for. If the neighbouring tests cover several kinds of input, cover each kind the report applies to. Take expected
   results from the report, the documentation or a similar feature, never from your new code's output. Before the
   fix, the tests for the bug must fail for the reported reason.
4. **Fix the code to match its neighbours.** Where the report leaves a choice open, do what the most similar feature
   does.
5. **Compare with the baseline by test name.** Run the same files again. Whatever passed before must still pass. A
   test that failed before is not yours: name it and move on. If a result changes between runs, say so.
   A skipped test has checked nothing.
6. **Leave existing expectations alone** unless the report says they are wrong. If you change one, say why.

Report the test command, the results before and after, and the tests you added. End with one line:

- `STATUS: DONE` if the tests for the bug failed before and pass now, and nothing that passed in the baseline fails.
- `STATUS: NOT_DONE` if, after trying to fix it, that is still not true. Say what fails.
