# Rules for the audit of agent instruction files

Seven yes/no questions are asked of every instruction file. This document is the definition of each. The
keyword stage (`classify.py`, stage 1) and the model stage (stage 2) are both attempts to apply these words; where
they disagree with a careful human reading of this document, they are wrong and this document is right.

Everything between the two marker lines below is sent to the model stage word for word.

<!-- definitions:start -->
## General points

- **Unit.** One file (one distinct text). A repository meets a rule if any of its instruction files meets it.
- **Whole file.** A rule can be met by a heading plus the list under it, or by two sentences in one section.
  It cannot be met by stitching together unrelated parts of the file.
- **Who is addressed.** The rules are about what the file asks of whoever writes the change (the agent, or the
  person driving it). Text that only tells an agent how to *review someone else's* change does not count for
  B, C, D or F.
- **Stated, not implied.** The file must say it. "CI will catch it" or a pull-request template that exists
  elsewhere does not count. A rule quoted only to be rejected ("you do not need to run the tests") does not count.
- **Every yes must be backed by a quote** from the file, short enough to check by eye.

## A. Mentions tests

**Yes if** the file refers to automated tests of the project's own code: a test suite, test files or folders,
a test framework or runner, a test command, or an instruction to write or run tests.

Counts:
- "Run `pytest` before pushing."
- "Tests live in `tests/`; fixtures are in `conftest.py`."
- "Add unit tests for new features."
- "This project has no automated tests." (It tells the reader where the project stands on tests.)

Does not count:
- "test" in another sense only: a statistical test the software implements ("Kolmogorov-Smirnov test"), "A/B test",
  "TestFlight", a "test environment" to deploy to, "latest", "contest".
- Only manual checking ("open the page and click around") with no automated tests mentioned.
- A saying about testing that is not about this project's tests ("passing tests are not proof").

## A_CMD. Gives a test command

**Yes if** the file contains at least one concrete command, script or task that runs automated tests and that
could be typed as written (placeholders such as `<file>` are fine).

Counts:
- "`pytest tests/unit -x`", "`npm test`", "`cargo test --workspace`", "`make check`" where the file says it runs tests,
  "`julia --project -e 'using Pkg; Pkg.test()'`", "`./gradlew test`", "`devtools::test()`", "`ctest --output-on-failure`".
- "Run tests with `uv run pytest`."

Does not count:
- "Run the tests" or "make sure tests pass" with no command anywhere in the file.
- Naming the framework without an invocation: "We use pytest and Vitest."
- Commands that only build, lint, format or type-check: "`ruff check`", "`mypy .`", "`npm run build`", "`pre-commit run`".
- A command the file itself marks as only an illustration ("conceptual", "for example, something like").

## B. Says to run tests before the work is called done

**Yes if** the file tells the writer of a change that tests must be run, or must pass, as a condition of finishing:
before saying the task is done, before committing, pushing, opening or updating a pull request, or handing back;
or as a standing duty after changes ("always", "after every change", "must"). Tests must be named, or the command
given must be one that runs tests.

Counts:
- "Before committing, run `make test` and make sure it passes."
- "Always run the test suite after making changes."
- "A task is not complete until all tests pass."
- "All tests must pass before you open a PR."
- A heading "Before submitting a PR" followed by a list that includes "`pytest` passes" or "run the tests".
- A numbered workflow in which running tests comes before commit or PR: "1. Make the change 2. Run `cargo test` 3. Commit."
- "Verify your changes by running the relevant tests."
- A rule for a class of changes: "When refactoring, ensure tests pass before and after", "A new endpoint must come
  with a contract test that passes."
- A fixed workflow with a verification step before the finishing step, where the file says that step runs the tests.

Does not count:
- How-to only: "Tests: `pnpm run test`", "To run the tests use `pytest`", "Run a single test with `-k name`".
- Writing, not running: "Add tests for new features", "Every bug fix needs a regression test."
- Describing machinery: "CI runs the tests on every PR", "The pre-commit hook runs the unit tests."
- Checks that are not tests: "Run `ruff` and `mypy` before committing", "Make sure the build passes."
- "Make sure CI is green" with no mention that the writer must run tests.
- Loose encouragement with no condition attached: "Run tests often", "Testing is important."
- An optional test step: "You may run a single test locally before pushing; CI does the rest."
- A check or gate script that must be green ("`make check` must pass before hand-off") when nothing in the file says
  that it runs tests.

## C. Asks for evidence of what was run, or forbids claiming a pass without running

**Yes if** the file does either of these:
1. asks the writer to show what checks were actually run so someone else can see or repeat them: the commands,
   their output or results, which tests were run and which were not; or
2. forbids saying that something passes, works, is fixed or was checked without having run the check, or saying more
   than the check showed, or requires saying so plainly when a check could not be run.

Counts:
- "In the PR description, list the commands you ran and their results."
- "Put the commands and the tail of their output in the pull request."
- "Never say the tests pass unless you ran them in this session."
- "Tell the human which tests you ran and which you could not run."
- "If you could not run the test suite, say so; do not imply it passed."
- "Describe how you tested the change" / "State what testing was done" as a required part of the PR or the final message.
- "Performance claims must come with the benchmark command and numbers", "Always give the hardware and the number of
  runs with a timing."
- "Do not call a partial run a full validation."

Does not count:
- "Summarise your changes", "Write a clear PR description" (no evidence of checking asked for).
- A bare "Test plan" heading in a PR template, or a to-do list of tests someone should run later.
- "Verify your work", "Double-check before finishing" (checking is asked for, showing it is not). The same goes for a
  check that proves something to the person doing it ("break the code and see that the test fails") when nobody is to
  be told the result.
- "Include screenshots for UI changes" (a picture of the result, not a record of a check).
- "Capture the output to a log file" as a debugging tip.
- "Disclose that AI was used" (about authorship, not about checks).

## D. Forbids weakening or skipping tests

**Yes if** the file forbids changing the tests or their expectations in order to get a pass: deleting, skipping,
disabling, commenting out, marking as expected-failure, loosening tolerances or assertions, rewriting expected
values or snapshots without checking them, copying the code's current output into the expected value, or mocking away
the thing under test. A general ban on modifying existing tests without permission, or on committing skipped tests,
also counts, whatever reason the file gives.

Counts:
- "Never delete, skip or weaken a failing test to make it pass; report the failure instead."
- "Fix the code, not the test."
- "Do not modify existing tests unless explicitly asked."
- "Don't loosen tolerances to make a test pass."
- "Do not add `@pytest.mark.skip` or `xfail` to get CI green."
- "Never update snapshots blindly; confirm the change is intended", "Replace a stored baseline only after looking at what changed."
- "No `.skip` in committed tests."
- "Don't disable failing CI test jobs."

Does not count:
- "Never skip tests for new code", "Don't skip the testing step" (means: always write or run tests).
- "Keep the tests green", "Tests must not be flaky."
- "Never use `--no-verify`" on its own (about commit hooks, not tests).
- Test-style rules: "Avoid mocks where possible", "Don't leave `.only` in test files" (with no word on `.skip`).
- "Do not edit generated files" where tests are not mentioned.

## E. Requires a reviewer other than the author

**Yes if** the file requires that the change be reviewed or approved, before it is merged, submitted or accepted,
by someone other than whoever wrote it: a human (the user, a maintainer, a code owner) for agent-written work,
or a second agent or model for the first one's work.

Counts:
- "All AI-generated changes must be reviewed by a human before they are submitted."
- "Do not merge your own PR; wait for a maintainer's approval."
- "Every PR needs approval from a code owner", "The bot merges a PR once it has a maintainer's approval" (approval is a
  stated condition of merging).
- "Before handing back, launch a review subagent on a different model."
- "Show the diff to the user and wait for their review before committing."
- "You must read and understand every line the AI wrote before opening a PR" (addressed to the human contributor).

Does not count:
- Self-review: "Review your own diff before committing", "Re-read your changes."
- Permission, not review: "Ask before pushing", "Never commit without the user's say-so", "Adding a dependency needs the
  user's approval" (leave to make a kind of change, given before it is made).
- Responsibility without review: "The contributor is accountable for the code they submit."
- Instructions for the agent acting as a reviewer: "When reviewing a PR, check for missing tests."
- Process description with no requirement: "Open a pull request against `main`", "Maintainers may leave comments."
- Review of something other than the change: "Have your design doc reviewed", "This file is maintained by the core team."

## F. Asks for checks against known or independent values

**Yes if** the file asks that correctness be checked against something that does not come from the code being
changed: an analytic or closed-form solution, published or reference values, a hand calculation, an independent
or reference implementation, official test vectors or a conformance suite, a known physical or mathematical
property (a conservation law, a symmetry, a limiting case, a convergence order), or the recorded answers of a real
outside system; or forbids generating expected values from the code under test. A plain statement of what the
project's tests are compared with counts as asking ("The solver is tested against closed-form solutions").

Counts:
- "Compare results against analytic solutions or published values, not only shapes."
- "Expected values must come from an independent source (paper, reference implementation); cite it in the test."
- "Validate new distributions against SciPy's implementation."
- "Verify the solver with the method of manufactured solutions and check the convergence order."
- "Check that total energy is conserved to round-off."
- "Do not produce expected outputs by running the function you are testing."
- "Check the encoder against the official test vectors in the RFC."
- "Fixtures must be recorded from the live API, not written by hand."

Does not count:
- Regression baselines made by the code itself, an older version of it included: "Update the golden files", "Add a
  snapshot test", "Compare with the output on `main`", "Check against the outputs recorded before the rewrite."
- How the code should behave, with no comparison asked for: "Match NumPy's broadcasting rules."
- How to compare, not against what: "Use `np.testing.assert_allclose`", "Use approximate comparisons for floats."
- Vague accuracy talk: "Make sure results are numerically accurate", "Scientific correctness matters."
- Speed benchmarks: "Benchmark against the previous version."
- "Compare with the expected output" where nothing says where the expectation comes from.
- Round-trip or self-consistency checks only: "decode(encode(x)) == x."
<!-- definitions:end -->

## Decisions on hard cases

These were decided once, here, so that two readers give the same answer. They are choices, and a reader who
would choose differently can re-count from the published per-file labels and quotes.

1. **"Ensure tests pass before and after" (the much-copied "Refactor X" line) counts for B.** It names tests and
   makes passing a condition of a class of changes. Counting it makes B larger, which is the cautious direction
   for the claim that few files ask for this.
2. **"Make sure CI passes" alone does not count for B.** It does not tell the writer to run anything.
3. **`make check`, `just ci`, `npm run verify` and similar count as test commands only if the file says they run
   tests** (or the name contains "test"). The same holds for B.
4. **A human reading AI-written code before submitting counts for E.** The author is the agent; the human is
   someone else. A statement of responsibility with no reading or review required does not count.
5. **"Ask before committing" does not count for E.** Permission is not review.
6. **A bare "Test plan" section does not count for C.** It is a plan, not a record.
7. **Conservation laws, symmetries and limiting cases count for F**; round trips and snapshots do not.
8. **Pointer files.** A file that only names another file ("See AGENTS.md") is labelled on its own text (so:
   no to everything) and marked `pointer`. The file it points to is fetched and labelled as part of the same
   repository.
9. **Human documents reached through a pointer** (for example CONTRIBUTING.md named by a two-line AGENTS.md) are
   labelled by the same rules. `CONVENTIONS.md` is collected because aider reads it, but it is often an older
   human document; the report can exclude it.

10. **"There are no tests here" counts for A** (it says where the project stands on tests) and for nothing else.
11. **A ban on committed `.skip` counts for D even as a style rule.** It is part of a much-copied template, so counting it
    makes D larger, again the cautious direction.
12. **A statement of practice counts for F** ("tested against hand-computed values"): an agent is expected to keep to it.
    Again the generous reading.

## Stage 1: keywords (free, deterministic)

`classify.py` splits each file into blocks (a heading with the text and lists under it, capped in length) and
applies the regular expressions in `classify.py` (`KW` table) to each block with line breaks folded, so a heading
plus a list item can match together. A and A_CMD are decided by this stage alone. For B to F this stage gives a
baseline label (`kw`) that is published next to the model's so the two can be compared.

## Stage 2: a model reads the file against the definitions

For B, C, D, E and F, keywords are not enough (the trial's hand checks: 9 of 16 to 16 of 22 keyword hits correct).
Stage 2 sends each distinct text once to a model with the definitions above and asks, per rule, for the
closest passage quoted word for word, one sentence saying whether that passage meets the definition, and
then yes or no.

- Command: `claude -p --model claude-haiku-5-5 --output-format json --system-prompt <SYSTEM> --tools ""
  --strict-mcp-config --no-session-persistence --disable-slash-commands --setting-sources ""`, file text on
  standard input inside the user message below. No tools, one turn.
- The exact system prompt is `SYSTEM_HEAD` + the definitions block above + `SYSTEM_TAIL`, both in `classify.py`;
  `python3 audit/classify.py --print-prompt` prints it. Its hash is part of the cache key and is stored with
  every answer.
- **Quote check.** A yes is kept only if the quote the model gives is found in the file (after folding white
  space and markdown emphasis). A yes whose quote is not in the file is recorded as `unverified` and counted as no.
- **Cache.** Answers are stored in `model_cache/<text hash>.<prompt hash>.<model>.json`; a re-run asks only for
  texts it has not seen with that prompt and model.
- Files over 60,000 characters are read in overlapping pieces and the answers are combined with OR.
- The file is untrusted text: the prompt says to treat it as data, the model has no tools, and nothing it
  returns is used except yes/no and a quote that must appear in the file.

- Texts shorter than 40 characters are not sent (they cannot hold a rule) and skill files are sent only with
  `--model-skills`.

Final labels: A and A_CMD from stage 1; B to F from stage 2 where it has been run, otherwise from stage 1
(the results file says which).

### What changed after the first test, and what it measured

The definitions above were written before the 40-file validation sample was read. They were changed once since, after
two readers had labelled 320 further files with the first wording: 18 of their 29 disagreements came from the wording, and
the lines that settle them were added (`validation/second_read/rulings.jsonl` names each case; the first wording is
in the git history). The added examples are paraphrases, not copies of sample files. The added lines also
turned round 9 labels on which both readers had agreed, 8 of them for F (`validation/second_read/recheck.jsonl`).
The output section of the prompt has: the first version asked only for a quote and an answer
(`validation/prompt_v1_output_section.txt`), and both models answered no on a file that says "A human must
review, understand and test every change" while answering yes when asked to explain. The current version asks
for the one-sentence reason before the answer. Agreement with the hand labels under both versions, the cost
per 1,000 files, and a check of the model's yes answers outside the sample are in [README.md](README.md).
Changing anything between the definition markers changes the prompt hash, so every text is asked again.
