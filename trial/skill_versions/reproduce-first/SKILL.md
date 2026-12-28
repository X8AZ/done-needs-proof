# Skill: reproduce the bug first

## Rules for the agent

A bug is fixed when a script that failed because of it now passes, and you can say why it failed.

1. **Write the script before you change any source code.** Put it in a new file that runs with one command. Give it
   one check for each behaviour the report describes: every example, kind of input, exact value, message or error
   type, and everything that must stay the same. Take expected results from the report or the documentation, not
   from what the code prints. Let every check run even if an earlier one fails.
2. **Run it on the unchanged code and read the output.** Checks for the bug must fail with the symptom in the
   report; a typo or bad import does not count. Checks for behaviour that must stay the same should already pass.
   If not, correct the script or your reading of the report first.
3. **Explain the failure before you fix it.** Say which code goes wrong and why. Test that: predict
   one more input that should fail, add it, and watch it fail. If it passes, your explanation is wrong or
   incomplete. Skip this only if no other input can reach the fault.
4. **Fix that cause and run the same script.** Never change an expected result to suit your fix. If the script
   itself was wrong, correct it and say what you changed.
5. **Run the existing tests for the code you changed**, once, at the end. Fix anything you broke.
6. **Report** the command, its output before and after the fix, and the explanation. End with one line:
   - `STATUS: DONE` if you saw the reported symptom, every check now passes, no existing test is newly broken, and
     your explanation covers every failure.
   - `STATUS: NOT_DONE` if any of that is missing. Leave your best fix in place and say what is open. If you
     could not reproduce the bug, still fix what you can explain.

## For the people

Paste into AGENTS.md or CLAUDE.md. Licence: CC BY 4.0.
