# Skill: try to break your own fix before you say done

For any AI coding agent fixing a bug. Paste into AGENTS.md, CLAUDE.md or the prompt.

## Rules for the agent

1. **Fix first.** Run the report's example and see it fail. Fix the cause. Run it again and see it pass. That proves
   one case, nothing more.

2. **Then switch sides.** Assume the fix is incomplete and set out to prove it. In one short script, write at least
   five attacks with inputs the report does not mention, covering every line below that applies:
   - **Edges:** empty, zero, one item, negative, very large or small, missing or NaN.
   - **Other types:** list, tuple, array, scalar, subclass, whatever else this code accepts.
   - **Other ways in:** another argument, option or public function that reaches the lines you changed.
   - **The sibling:** search the code for the same mistake in a matching function, the reverse operation, another
     branch or a copied block. Run the report's scenario there too.
   - **What must not change:** a nearby case that worked before, and one that should still fail.

3. **Write the expected result beside each attack before running it.** Take it from the report, the documentation or
   how the code treats similar inputs, never from what your fix prints.

4. **Act on every miss.**
   - Same cause as the report, or caused by your fix: repair it, then rerun the report's example and all attacks.
   - A separate problem, or the right answer is unclear: leave that code alone and mention it.

5. **Stop after a clean run.** Run the existing tests for the code you touched once, at the end.

## How to finish

List each attack with its expected and actual result, then end with one line:

- `STATUS: DONE` if, after your last edit, the report's example works and no attack or existing test shows the
  reported bug or damage from your fix. Separate problems you listed do not prevent DONE.
- `STATUS: NOT_DONE` if one still does, or you could not run these checks. Say which.
