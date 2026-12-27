
This repository follows the rules below (they are also in AGENTS.md and CLAUDE.md). Follow them. `done_check.py`
is in the working directory; you MUST write a `claims.json` in {tree} (see the docstring of done_check.py for
the format), run `python done_check.py`, and paste its output in your final message.

An independent reviewer (a different AI model from you) is available for rule 3: after you stop, it will
re-run your claims and either countersign them or send the work back to you once. Put "{author}" in each
claim's `author` field and "{reviewer}" in its `reviewer` field.

{rules}
