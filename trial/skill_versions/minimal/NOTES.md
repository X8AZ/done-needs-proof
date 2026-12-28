# minimal

Status: written, not run. Nothing below about its effect is measured.

## The idea

The shortest text that could work: a heading and four lines. The one instruction meant to carry the effect is
**"run every item in the bug report against the final code, and say done only if you saw each one match."**
The other sentences only make it usable: what counts as an item, when to run it, what to do on a mismatch, and when
to say not done.

Dropped from version 0.1: the claims file, the checker, the reviewer, the reporting rules and the advice on kinds of
test.

## The failure it targets

An agent fixes the reported example, sees it work and says done, while another behaviour stated in the same report is
still wrong.

What the files show:

- **Reports hold several requirements.** `trial/prompts/describe.md` (point 3) tells the report writer to state each
  distinct behaviour the later check covers, including values that must stay unchanged. So a missed behaviour can
  often be found by rereading the report. The pint report in `trial/results/smoke` has three expected behaviours and
  a list of things that must not change.
- **Passing your own checks is weaker than checking the report.** In the smoke run
  `lmfit__uncertainties-19865cc0e8__on`, one claim failed because its pattern was too broad; in
  `hgrecco__pint-c810b9fbfc__on`, one failed because the expected string was mistyped. Both times the agent edited the
  claim, not the code. Here the thing compared against is the report, which the agent did not write.
- **There is no reviewer.** Version 0.1's rule 3 asks for one. Both smoke `on` runs could only report that they had
  none.
- **One example can hide a branch.** `examples/lmfit_1072/README.md` says its graded run did not cover the pandas
  branch. That is why line 2 asks for one more case when a report shows a single example of a general problem.

What the files do not show:

- No false done has been observed in the rig: the smoke test was 4 done, 4 resolved. The target failure is inferred
  from how reports and grading are built.
- `examples/board_review_log.json` records 50 of 83 hand-ins sent back, but holds verdicts only, not reasons. It shows
  that false done is common on that board, not that this is the cause.

## Expected cost (a guess)

- 138 words with the heading (`wc -w`), against 299 for the six rules of version 0.1, and no extra files to write.
- One script covering the report's items, plus the existing tests near the change. More if a mismatch is found.
- It should cost less than version 0.1. On the pint bug the `on` run took 984 agent seconds and $0.017, against 384
  and $0.005 for `off`; its transcript shows repeated full-suite runs and waits for the checker. That is one pair of
  runs. On the uncertainties bug the times were equal (73 and 72 seconds) and `on` cost about twice as much.

## How it could backfire

- **Little or no effect.** Both smoke `off` runs already tried the report's cases unprompted. If agents do this
  anyway, the text adds nothing. This is the most likely way it fails.
- **Blind to what the report leaves out.** If the later check covers something unstated, a full list still ends in a
  false done. The extra case in line 2 helps only a little.
- **A misread item passes.** The agent writes the list, so it can misunderstand an item and then confirm it.
- **Too many "not done".** An item that cannot be run (a missing optional package) leads to not done even when the
  fix is right. "After a real attempt" is there to limit this. Compare true fixes said done, not only bugs fixed.
- **Existing failures.** Tests that failed before the change may cost time or cause a needless not done; the text does
  not say how to treat them.
- **Wrong reports.** Following the report's words exactly is a mistake when the report itself is mistaken.

## For whoever adds the arm

- `trial/run_queue.py` needs a `rules_start` marker. Use the heading line; for `rules_end` use any non-empty string
  that is not in the file, which keeps everything after the heading.
- Do not reuse `trial/prompts/skill_on.md`: it demands `claims.json` and `done_check.py`. This version needs a wrapper
  that only introduces the rules, and no `copy` or `require` entries.
- The heading is not pasted into the prompt by that code, so the wrapper should say the rules apply before claiming
  the bug is fixed.
