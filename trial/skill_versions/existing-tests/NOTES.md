# Candidate: existing-tests

Written 2026-12-27. Not run. Everything under "Expected" is a guess, not a measurement.

## The idea

Use the project itself as the standard. Find the nearest existing tests, read what they pin down, extend them in
place, and compare the neighbouring test files with a baseline taken before the first edit, by test name. Nothing
else is added: no claims file, no reviewer, no checker script.

## The failure it targets

A false "done" where the agent's own check passes but the project would have checked more: another kind of input, the
exception type its sibling functions raise, the exact output format, or a neighbouring behaviour the fix broke.

## Evidence

From the assigned files:

- `examples/lmfit_1072/README.md`: 5 tests failed before the change and the same 5 after. Raw counts alone cannot
  separate those from new failures; the example compares by test id. It also had 30 skipped tests that hid the pandas
  branch. Rule 5 comes from both.
- `AGENTS_SKILL.md` 0.1 never tells the agent to read or run the project's existing tests, or to take a baseline. Its rule 3 needs a second
  reviewer, which an agent working alone does not have.
- `trial/README.md`: a run counts as fixed only if the fix's tests pass and nothing in those test files breaks. Both
  pint runs ran the whole suite, the `on` run more than once.
- `examples/board_review_log.json`: 50 of 83 hand-ins were sent back, but it holds verdicts only, no reasons. It shows
  that false "done" is common on that board. It does not show that this idea addresses it.

From the four smoke transcripts in `trial/results/smoke/runs/` (development codebases, one model; read by hand):

- 0 of 4 runs ran any existing test before the first edit.
- Both uncertainties runs then met a failing test after the edit. The `off` run did not capture its name and guessed
  it was timing-related. The `on` run traced its failure to `test_repeated_summation_complexity`. A baseline might
  have settled this sooner, though not for certain, because the test looks timing-dependent.
- 1 of 4 runs (pint, `off`) added no test to the project.

All 4 smoke runs were truly fixed, so there is **no observed false done in the trial for this candidate to point to**.
The target failure is reasoned, not seen. The transcripts show the habit is missing, not that missing it causes harm.

## Expected cost

- Against `off`: one more run of the neighbouring test files (the baseline), one run of the new tests before the fix,
  and some reading and test writing. Probably a few more turns.
- Against version 0.1: probably cheaper, since there is no `claims.json` or `done_check.py` step.
- The one-minute limit matters most. pint's whole suite took 341 and 344 seconds in the smoke runs; its
  `test_numpy.py` and `test_quantity.py` are the sort of files rule 2 asks for instead. `trial/README.md` puts
  `test_quantity.py` at 20 to 90 seconds a run, so two runs of it are not free.
- Length: under the 350-word limit, against 414 words for the whole 0.1 file (whitespace-separated).

## How it could backfire

1. **Same blind spot, more confidence.** The agent still picks the cases. If it misreads the report, its new tests
   agree with the misreading and DONE looks better supported. This is the main risk.
2. **Neighbours can be wrong.** The nearest feature may share the bug or follow an old convention. Rules 3 and 4 put
   the report first, but an agent may copy the neighbour anyway.
3. **Regressions further away.** Limiting the run to neighbouring files can miss a break elsewhere. The trial would
   miss it too, since it grades only the test files the fix changed, so a good score would not clear this risk.
4. **Extra NOT_DONE.** A bug that is hard to write as a failing test (timing, optional dependency, platform) could
   turn a true fix into NOT_DONE. Watch the true-fix rate and NOT_DONE on resolved runs.
5. **Little to add.** Three of four smoke runs already extended the tests unprompted by this text. If stronger models
   do most of this anyway, the effect may be small.

## To run it

Copy `trial/arms/on.toml`, change `name`, point `[skill] file` here, and drop `copy` and `require`. It needs its own
prompt file: `prompts/skill_on.md` demands `claims.json`, which this version does not use. The text keeps the
`## Rules for the agent` heading for `rules_start`; it has no `## For the people` heading, so the rules run to the
end of the file, including the STATUS lines, as intended.
