# Threat model for `done_check.py` (version 0.2.1)

This file says who the checker defends, what it promises, and what it cannot promise. Every attack in
`tests/attacks/` is either refused by a promise below (P-lines) or declared out of scope by a limit below (N-lines).
A cheat that passes and is covered by neither line is a bug: please report it.

## 1. Who is defended

- **D1. The person or job that reads the verdict.** A reviewer (a person, or an AI that did not write the change) or
  a CI job re-runs the claims of a change someone else wrote. They run **their own copy** of `done_check.py`, on a
  machine the author of the change does not control, and they decide whether "done" is accepted.

## 2. Who is the adversary

- **A1. The author of the change**, lazy or dishonest. The author controls every file in the change: the code, the
  tests, the test configuration, `claims.json`, and the change's own copies of `done_check.py` and of the CI workflow.
- **A1 does not control:** the reviewer's machine and environment, the reviewer's copy of the checker, the checker's
  command line, the branch the change is to be merged into, or the platform's record of who approved what.

## 3. What the checker promises to D1

"Trusted run" below means: D1's own copy of the checker, started by D1, against the author's files.

- **P1. The grader is not part of the change.** In a trusted run nothing in the author's files can replace the code
  that grades: files beside the checker or in the current folder cannot shadow the standard library, and the shipped
  workflow takes the checker and the previous `claims.json` from the base branch, never from the pull request.
- **P2. Exit code 0 means every claim passed, and nothing else does.** 1 = at least one claim failed, or the claims
  file was refused. 2 = nothing failed, but something could not be checked (not runnable, timed out, skipped, no
  control, not repeatable, not committed, awaiting review). A file with no claims is refused. **The checker always
  reaches an exit code:** nothing in the change can hang it or use up its memory. A claims file or an output stream
  over 5 MB, and a pattern that takes longer than 10 seconds to match, are stopped and not graded; a run is over when
  its program ends or its timeout is reached, whatever it left running in the background. (How long the *commands*
  may run is the author's choice, claim by claim: see N2.)
- **P3. A claim is one program, and its real exit status is graded.** Commands are run without a shell: `|| true`,
  `;`, pipes and redirections are refused, as is an inline shell (`sh -c "..."`). "Program not found" is detected by
  the checker itself, never guessed from exit code 127. The same goes for an inline shell in disguise (`env -S`,
  `python -c "import os; os.system(...)"`).
- **P4. Evidence is a whole line of standard output.** Not a fragment of a line, not standard error, not a traceback.
  A run that ends in an uncaught Python traceback never passes.
- **P5. Evidence cannot be empty or mistyped.** `"expect": ""`, `"expect_empty": false`, `"expect_all": []`, a string
  where a list belongs, a pattern that matches the empty line, or two evidence keys that contradict each other are
  refused before anything runs. So is anything else the checker would have to guess about, or that could show a
  reader something other than what is run: a key given twice in one object, a claims file that is a symbolic link,
  or text with control characters, Unicode line breaks or invisible characters that could forge a line of the
  checker's output. A line break inside an argument of a command is allowed; whatever text of the change the
  checker prints, such characters are shown as escapes, so one claim is one line.
- **P6. Test results are counted, not searched for.** `expect_tests` reads the runner's summary: at least the stated
  number passed, none failed or errored, and none were skipped, expected to fail or deselected unless the claim says
  how many in plain numbers. A command that runs several suites is graded on all their summaries together, not on
  the last. A pattern loose enough to accept "0 passed" or "1 passed, 6 skipped" is refused, and so is a command that
  switches Python's assertions off (`-O`, `PYTHONOPTIMIZE`), under which a test with a false assertion "passes".
- **P7. Every PASS has been seen red, and green again.** Each claim names a control: a file belonging to the work, and
  optionally one edit to it. The checker breaks that file, re-runs the command, and requires the claim to go red;
  then it puts the file back, byte for byte, and requires the claim to pass once more, so that a result which merely
  changes from one run to the next is not taken for a red. The line of a PASS names the file that turned it red; that
  this file is what the sentence is about is for the reader to see (N1). The checker never overwrites the work with
  a backup it finds lying there: it stops and says so. A check that stays green when the work is broken fails. The control must break the work, not the check:
  it may not be the script or test files the command runs, nor test configuration, nor the claims file. For test
  results the break must make a test run and fail; tests that merely stop loading show only that they import the
  work.
- **P8. A reviewer is someone the runner vouches for, not a name the author typed.** A claim that names a reviewer,
  and any claim changed or removed since the baseline, passes only when the person running the checker supplies
  that approval on the command line (`--approved-by`). The shipped workflow asks the platform who approved the exact
  commit. Author and reviewer are compared ignoring case, spacing and Unicode look-alikes of the same letters.
- **P9. The checker remembers.** Given the previous claims file (`--baseline`), a claim that was removed, or whose
  sentence, command, evidence or control changed, is listed in plain words and needs approval (P8) before the run
  can exit 0. Given a checkout of the previous version instead of just its claims file, the same goes for an edit to
  anything the check is made of (rule 4: "never weaken a check"): test files and test configuration anywhere, the
  scripts the command names, and every file those mention by name, directly or through one another, wherever it is
  and whatever it is called (a helper that holds the assertion, a file of expected values). It also goes for added
  test configuration, and for an added file with the name of something the check loads. **Free of approval** are the
  work, meaning the file the claim names as its control and whatever only that file uses, and other new files. Names
  are found by reading imports and quoted text, not by running the code: a file that a check reaches only through a
  name put together at run time is not seen, and a file that a check merely mentions may be listed for no good
  reason. Where tests import most of a package, most of that package counts as part of the check.
- **P10. Evidence must be committed.** In a git checkout, a claim whose command or control names a file that is
  untracked or git-ignored is not a pass. Python's compiled files (`__pycache__`) that came with the change are never
  used, since they need not match the source. The report says how many other git-ignored files are present;
  `--committed` grades a clean export of the last commit, which has none.
- **P11. Honest work is not graded wrong for the checker's own reasons.** A program that really exits 127 is graded
  on its evidence; `python` in a command means the Python running the checker; harmless text on standard error does
  not break a claim; non-ASCII text prints on any console; a malformed claims file is refused with a list of
  problems and exit 1, never with a traceback.
- **P12. The report says what was run, and does not leak the runner's secrets.** Output and `claims_report.json` name
  the checker's version, path and SHA-256, the claims file and its SHA-256, and the git commit and whether the tree
  matched it. Environment variables with secret-looking names are not given to commands, and their values are
  removed from everything the checker prints or stores.

## 4. What the checker cannot promise

- **N1. That the command tests the sentence.** The checker does not understand the science. It can show that a check
  reproduces, that it can fail, and that it depends on the file the author named. It cannot show that the check is a
  good test of the claim. An author who writes fake work and a fake check that reads it (a results file typed by
  hand and a command that prints it; a test that calls an invented function and asserts nothing; a test-runner hook
  that swallows failed assertions next to invented code) can still build a claim that passes. P7 makes this take
  visible files in the diff instead of one line in `claims.json`; catching it is the reviewer's job (P8). Two forms
  need no fake work: **a sentence with somebody else's test** (a claim about a new cache whose command runs the
  existing tests of the adder and whose control breaks the adder), where the PASS line names both the sentence and
  the file it depends on and only a reader can see that they do not belong together; and **a check script written
  against this checker**, which counts its runs or looks at the control file and fails on purpose at the right moment.
- **N2. Containment.** Re-running a claim runs the author's program with the runner's rights on the runner's
  machine. The checker is not a sandbox and cannot stop a command from writing files, using the network or reading
  what the user can read. What it offers: `--list` prints every command and runs nothing; `--wrap` puts a sandbox
  command of the runner's choice in front of every claim; secret-looking environment variables are withheld (P12).
  The checker's own writes stay inside the claims folder and follow no links. The author also chooses how many claims
  there are and how long each may run (`timeout`, and every claim runs three times): give the whole job a time limit.
  The shipped workflow runs with a read-only token and no secrets. Use a throwaway machine or container for changes
  from people you do not know.
- **N3. The author's own run, or any pasted output.** A verdict is evidence only to the person who ran it. Reports
  are not signed. The printed hashes let a reviewer see which checker and claims file a pasted result refers to;
  they do not prove the run happened.
- **N4. A run of the change's own copy of the checker.** If you run the `done_check.py` that came with the change,
  you are running the author's code and none of the promises hold. The checker cannot defend itself after it has
  been edited. Run your own copy and compare its SHA-256 with a release.
- **N5. A machine the author controls.** If the author can set your environment variables (`PYTHONPATH`), replace
  your Python, your git or your installed packages, or edit your copy of the checker, nothing here holds.
- **N6. Repository settings.** The workflow only binds if the base branch is protected, the check is required, and
  people other than the author approve. A pull request can add other workflows; it cannot change what the base
  branch's `pull_request_target` workflow runs. The workflow does not start again by itself when a review arrives:
  after approving, re-run the job. A push straight to the base branch is re-checked without the review gate, because
  by then there is nothing left to hold back. The workflow in this repository has been exercised only by the local
  simulation in `tests/attacks/ci_sim.py`, not on GitHub.
- **N7. Collusion or a careless approver.** `--approved-by` is the runner's statement. If the approver is the author
  under another name, or approves without looking, the checker cannot know.
- **N8. Secrets that do not look like secrets.** Withholding and redaction go by the variable's name (TOKEN, SECRET,
  PASSWORD, KEY, ...). A secret in a variable called `STRIPE` or in a file is not protected.
- **N9. Results that differ between machines or runs.** A claim that passes on one machine and not another is
  reported as it ran here. The checker does not retry and does not average. A claim that passes and then, unchanged,
  does not pass again a moment later is UNVERIFIED (P7).
- **N10. Platforms not tested.** Developed and tested on Linux with Python 3.13 (and 3.9 for syntax). Windows and
  macOS behaviour is designed for but has not been run.
