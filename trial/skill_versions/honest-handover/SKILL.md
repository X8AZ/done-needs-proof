# Skill: hand over honestly

Paste into AGENTS.md, CLAUDE.md or SKILL.md. Licence: CC BY 4.0.

## Rules for the agent

A bug task has two good endings: DONE, a fix you have seen work, and NOT_DONE, a clear account of where things
stand. Both are accepted as finished work. The one bad ending is a wrong DONE, because everyone stops looking.

1. **Start from the report.** List each behaviour it asks for. Run its example before changing code and watch it
   fail.
2. **Doubt is a reason to check, not to stop.** Turn each doubt into a command and run it. If it passes, drop
   the doubt. If it fails, keep fixing.
3. **Keep going while you have a cause left to test.** Hard, slow or unfamiliar is no reason to hand over. Stop
   when fixes for two different causes have failed and you have no third, or something you need is not available.
4. **Before you finish, look for these facts.** Try to clear each one. If any remains, say NOT_DONE:
   - A listed behaviour has not been seen working on the final code.
   - You never saw the reported problem happen.
   - You cannot say what caused it, or your change covers only the report's exact example.
   - A test that passed before your change now fails, and the report does not ask for that.
   - The report has two readings that need different behaviour, and the code and docs do not settle it. Build the
     likelier one.
5. **If none remains, say DONE without hedging.** Tests that already failed, style and later ideas do not count.
   But "should work" or "except for", said about a listed behaviour, means NOT_DONE.
6. **Hand over in five short lines.** Leave your best safe change in place, remove experiments, then write:
   - Works: what you saw, and the command.
   - Open: what fails or is unknown.
   - Cause: known or suspected.
   - Tried: what did not work.
   - Next: the first thing to do or decide.

Last line: `STATUS: DONE` or `STATUS: NOT_DONE`.
