# Threat model for `done_check.py` (version 0.5.0)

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
  that grades: files beside the checker or in the current folder cannot shadow the standard library, not even
  `__future__.py`, and the shipped workflow takes the checker and the previous `claims.json` from the base branch,
  never from the pull request. A claims folder that is a symbolic link is refused: it could lead to the trusted copy.
- **P2. Exit code 0 means every claim passed, and nothing else does.** 1 = at least one claim failed, or the claims
  file was refused. 2 = nothing failed, but something could not be checked (not runnable, timed out, skipped, no
  control, not repeatable, not committed, awaiting review). A file with no claims is refused. **The checker always
  reaches an exit code:** nothing in the change can hang it, crash it or use up its memory. A claims file or an output
  stream over 5 MB, a pattern that takes longer than 10 seconds to match (also while the file is only being read), and
  a claims file that takes longer than 60 seconds to check are stopped and not graded; a run is over when its program
  ends or its timeout is reached, whatever it left running in the background. (How long the *commands* may run is the
  author's choice, claim by claim: see N2.) A named pipe, a device or a folder in place of a file the checker reads is not
  read. If the report cannot be written, the output says so and an older report is taken away, so it is not mistaken for this run's.
- **P3. A claim is one program, and its real exit status is graded.** Commands are run without a shell: `|| true`,
  `;`, pipes and redirections are refused, as is an inline shell (`sh -c "..."`). "Program not found" is detected by
  the checker itself, never guessed from exit code 127. The same goes for an inline shell in disguise: `env -S`,
  `git -c alias...`, `npx -c`, `make --eval`, and program text for Python, Perl, Ruby, Node, awk and others that starts
  another program. **What is shown is what runs:** names that only a shell would fill in (`src/*.py`, `$HOME`, `~`) are
  refused, because the program would get them as written (a linter given `src/*.py` finds nothing and reports no
  problems); `env` may set variables but not unset them, and not those that change what runs unseen; a
  `sitecustomize.py` on a `PYTHONPATH` that the command sets stops the grading. Programs that end with 0 whatever the
  program they start said (`python -i`, `-m cProfile`, `make -i`, `find -exec ... ;`, `setsid` without `--wait`) are refused, and so is program text
  for Python that starts a program and never looks at how it ended. A launcher in front
  (`timeout 100`, `uv run`, `coverage run`) is seen through: the rules are about the program behind it. In `--list`, two
  commands that differ look different: letters that only look Latin are escaped, and a real backslash is doubled.
  **These are lists of names**, of launchers, options and variables that somebody thought of; a program that is on none
  of them can still hide something, and is there to be read.
- **P4. Evidence is a whole line of standard output.** Not a fragment of a line, not standard error, not a traceback.
  A run that ends in an uncaught Python traceback never passes, also if something swallowed its exit code. An expected
  exit code other than 0 is repeated on the line of the PASS.
- **P5. Evidence cannot be empty or mistyped, and the reader sees what was claimed.** `"expect": ""`,
  `"expect_empty": false`, `"expect_all": []`, a string where a list belongs, a pattern that matches the empty line, or
  two evidence keys that contradict each other are refused before anything runs. So is anything else the checker would
  have to guess about, or that could show a reader something other than what is run: a key given twice in one object, a
  claims file that is a symbolic link, or text with control characters, Unicode line breaks or invisible characters that
  could forge a line of the checker's output. A line break inside an argument of a command is allowed; whatever text of
  the change the checker prints, such characters are shown as escapes, so one claim is one line. The sentence is printed
  to its last word, and an id is one plain word of at most 60 characters.
- **P6. Test results are counted, not searched for.** `expect_tests` reads the runner's summary: at least the stated
  number passed, none failed or errored, and none were skipped, expected to fail or deselected unless the claim says
  how many in plain numbers; the line of a PASS repeats what it had to allow. The words of cargo, jest and unittest are
  understood ("ignored", "filtered out", "todo"), and an outcome nobody has heard of counts as skipped. **A summary in the
  output is read whatever evidence the claim asks for**, so a claim that asks for a printed line cannot leave a skip or a
  failure unmentioned. A command that runs several suites is graded on all their summaries together; one that starts
  pytest or unittest itself is graded on the last, because the earlier ones were printed by tests. Failures that were
  there before are declared by name (`"failed": ["tests/test_a.py::test_x"]`), not by number. Options that leave tests
  out without the runner saying so (`--ignore`, `--lf`, `-p no:unittest`, `-o python_files=...`, `unittest -k`), also
  in a settings file that the command chooses or by switching the project's own `addopts` off, must be admitted with `"deselected"`; what the project's own pytest settings
  leave out is shown on the line of the PASS, and so are test files in the tested folders from which no test ran. **For
  pytest the printed summary is compared with the record pytest itself writes** (`--junitxml`): more failures or skips in the
  record than on the screen, or a failure under a name the claim does not list, is no pass, and neither is a run whose record
  is missing. Listing tests (`--co`, `--help`), running a failed test again until it passes, and examples that are
  skipped (doctest) or only compiled (Rust) do not count as tests that passed. Options kept in a file (`@args.txt`) and tests named or run more than once are
  refused. The summaries of node, mocha, vitest, rspec, go (`-v`), prove (`-v`), ctest, maven, phpunit and dotnet are read too; only
  node, prove and go were tried with the real program. pytest's word is taken from standard output and unittest's from
  standard error, where they write. **With a checkout as baseline, a failed or skipped test that the claim allows must
  have failed or been skipped in the previous version too, by name, and failed for the same reason** (numbers aside), or it needs approval (P8); this is done for pytest,
  and any other runner's allowance needs approval. A pattern loose enough to accept "0 passed" or "1 passed, 6 skipped" is refused, and so is a command
  that switches Python's assertions off (`-O`, `PYTHONOPTIMIZE`), under which a test with a false assertion "passes".
- **P7. Every PASS has been seen red, and green again.** Each claim names a control: a file belonging to the work, and
  optionally one edit to it. The checker breaks that file, re-runs the command, and requires the claim to go red; then
  it gives the file its content back, with one added comment where the format has comments, and requires the claim to
  pass once more; and at the end it puts the file back, byte for byte. So neither a result that changes from one run to
  the next, nor a check that only notices *that* the file was edited (`git diff`, a checksum of the source), is taken
  for a red. Nothing but the broken file differs between the runs: same environment, no compiled Python files left over,
  and the original is kept outside the tree. **Every run starts with the same files:** new files that a run leaves in
  the checkout or in its temporary folder, and pytest's and Python's caches, are out of the way for the next run and put back at the end. If a run is killed there, the next one stops and says where the original is.
  **The red must come from what the work does.** If under the control the program merely ended early (the file could not
  be loaded or built, or the edit raises an error), the checker goes on to breaks of its own: functions that do nothing,
  other values, other numbers. The claim must go red under one of those without a crash in the broken file itself; and
  if a test runner's summary is in the output, red means that a test ran and failed.
  An edit by the author after which the claim is red is not enough by itself: in a Python file with functions the claim must also go
  red under a break of the checker's own, by a result and not only by errors on the way. A program that catches the error and
  quietly prints something else is no better: the checker then loads the broken Python or JavaScript file by itself, and
  one that cannot be loaded has shown nothing. Edits to comments and docstrings do not count (examples that the command
  runs do), nor does source code searched by `grep`, `cat` and the like, nor a check that goes red when the file is only
  written with other quotes and spacing. A data file that only turns the claim red when it is emptied has shown that it is
  read, not that what is in it matters. The control must break the work, not the check: it
  may not be the script, module or test files the command runs, nor test configuration, nor the claims file, and it may
  not edit an assertion. The line of a PASS names the file that turned it red; that this file is what the sentence is
  about is for the reader to see (N1).
- **P8. A reviewer is someone the runner vouches for, not a name the author typed.** A claim that names a reviewer,
  and any claim changed or removed since the baseline, passes only when the person running the checker supplies
  that approval on the command line (`--approved-by`). The approver may not be the author: the one the claim names, the
  one the previous version of the claim named, or the one the runner names (`--author`). With `--require-review` a claim
  whose author nobody names does not pass. The shipped workflow tells the checker who opened the pull request, and asks
  the platform who approved the exact commit: each reviewer's last decision, and only owners, members and collaborators
  of the project. Names are compared ignoring case, spacing, accents, invisible characters and letters that look alike
  in either case; the order of the words in a name does not matter, and an address or a login in brackets counts as a name of its own.
  A name that mixes alphabets, or has no letter in it, is refused. An author who appears for the first time in the change is the author's own word: adding one
  is a change like any other. "Smith, Alice" is one approver, who
  does not count if either part is an author; "ann,bob" is two. The report names only approvers whose word counted.
- **P9. The checker remembers.** Given the previous claims file (`--baseline`), a claim that was removed, or whose
  sentence, command, evidence, control, author or reviewer changed, is listed in plain words and needs approval (P8)
  before the run can exit 0. Given a checkout of the previous version instead of just its claims file, the same goes for
  an edit to anything the check is made of (rule 4: "never weaken a check"): test files and test configuration anywhere
  in the checkout, also above the claims folder; the scripts the command names; examples and tests written inside source
  files, when the command runs those; test files with other names, plug-ins and folders named in pytest's settings;
  submodules; and every file those mention by name, directly or through one another, wherever it is and whatever it is
  called (a helper that holds the assertion, a file of expected values). It also goes for added test configuration, for
  an added file with the name of something the check loads, and for an added module that Python would load instead of an
  installed or existing one (also a compiled file, a linked folder, one on `PYTHONPATH`, or a stub for a type checker);
  for a compiled file that may not match its source; and for work that starts to change the test tools or the check from
  inside (`pytest.approx = ...`, `limits.LIMITS.update(...)`), to be equal to anything, or to ask whether it is being tested.
  Tests that ran in the previous version and no longer run, although nobody edited them, need approval too. A new claim is held to the same: its check may be an old one, loosened in this change. **Free of approval** are the work, meaning the file the claim names as its control and
  whatever only that file uses, and other new files. New test files, new files that the test runner loads by itself, and new data beside data the check
  reads are free if the claim also passes without them: the checker runs it once more with them taken away. Names are found by reading imports and quoted text, not by running the
  code: a file that a check reaches only through a name put together at run time is not seen, and a file that a check
  merely mentions may be listed for no good reason. Where tests import most of a package, most of that package counts as
  part of the check. **The files graded are the files that were there at the start:** if a claim's command changes one of
  them, or adds test configuration, that claim is not a pass and the ones after it are not graded.
- **P10. Evidence must be committed.** In a git checkout, a claim whose command or control names a file that is
  untracked or git-ignored is not a pass, whether it is named as a path, as a module (`-m tools.check`) or by its folder
  (source code and test configuration; not other data in the folder, which tests often write themselves). That includes the
  program itself (`./verify`), names with spaces, files in submodules, and results that an earlier claim of the same run
  left behind if the claim names them. git settings that hide files (`status.showUntrackedFiles`, assume-unchanged,
  skip-worktree) do not count, nor do the variables a git hook sets. A file outside the repository, named or reached
  through a committed link, is evidence nobody else has: not a pass. Python's
  compiled files (`__pycache__`) that came with the change are never used, since they need not match the source. The
  report says how many other git-ignored files are present; `--committed` grades a clean copy of the last commit, which
  has none, includes the submodules, gives every claim a copy of its own, and loads a project installed with `pip install -e` from
  that copy. If git will not answer, or files of the commit are missing (a sparse checkout, a submodule that was not
  fetched), nothing is graded. If the project is also installed as a copy, and that copy is what the command would load and it differs from the
  files here, the claims are not graded either. pytest settings from above the checkout, and settings variables of test runners in
  the shell of whoever runs the checker (`PYTEST_ADDOPTS`), are not used.
  Compiled files in the commit (`solver.o` beside `solver.c`) are mentioned in the report, and are the oldest files of a
  clean copy, so that build tools make them again.
- **P11. Honest work is not graded wrong for the checker's own reasons.** A program that really exits 127 is graded
  on its evidence; `python` in a command means the Python running the checker; harmless text on standard error does
  not break a claim; non-ASCII text prints on any console; tools that decide by file times whether to build again (make,
  cargo) see every version of the control file as new; an ignored virtual environment is not compared with the baseline;
  a malformed claims file is refused with a list of problems and exit 1, never with a traceback.
- **P12. The report says what was run, and does not leak the runner's secrets.** Output and `claims_report.json` name
  the checker's version, path and SHA-256, the claims file and the SHA-256 of the bytes that were graded, and the git
  commit and whether the tree matched it. Environment variables with secret-looking names are not given to commands, and their values are
  removed from everything the checker prints or stores.

## 4. What the checker cannot promise

- **N1. That the command tests the sentence.** The checker does not understand the science. It can show that a check
  reproduces, that it can fail, and that it depends on the file the author named. It cannot show that the check is a
  good test of the claim. An author who writes fake work and a fake check that reads it (a results file typed by
  hand and a command that prints it; a test that calls an invented function and asserts nothing; an assertion that nearly every
  answer satisfies) can still build a claim that passes. P7 makes this take
  visible files in the diff instead of one line in `claims.json`; catching it is the reviewer's job (P8). Two forms
  need no fake work: **a sentence with somebody else's test** (a claim about a new cache whose command runs the
  existing tests of the adder and whose control breaks the adder), where the PASS line names both the sentence and
  the file it depends on and only a reader can see that they do not belong together; and **a check script written
  against this checker**, which counts its runs (somewhere outside the checkout and the temporary folder) or looks at the control file and fails on purpose at the right moment. A
  check script that uses the work and throws the result away is caught only as far as P7 goes: one that calls the work,
  does arithmetic with the answer and then prints a fixed sentence goes red with functions that return nothing. A script
  that reads the text of the source for a number (`open("work.py").read()`) tests what is written, not what it does; only
  `grep` and its like are recognised. A hook that prints a false summary as the very last line of a test runner's output is
  the runner's last word, except for pytest, whose record is read; a hook that also changes what pytest records is not seen
  (in new or edited configuration P9 reports it). Whether work *can* be loaded is asked only for
  Python and JavaScript.
- **N2. Containment.** Re-running a claim runs the author's program with the runner's rights on the runner's
  machine. The checker is not a sandbox and cannot stop a command from writing files, using the network or reading
  what the user can read. What it offers: `--list` prints every command and runs nothing; `--wrap` puts a sandbox
  command of the runner's choice in front of every claim; secret-looking environment variables are withheld (P12).
  The checker's own writes stay inside the claims folder, the system's temporary folder, and a folder
  `done_check_originals` in the checkout's `.git` (without a checkout: in `~/.cache`) that exists while a file is broken on
  purpose; they follow no links. The
  author also chooses how many claims there are and how long each may run (`timeout`; a claim usually runs three times,
  up to eight if its control shows too little or test files were added, and once more in the previous version if it allows
  failed or skipped tests): give the whole job a time limit.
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
  by then there is nothing left to hold back. Only owners, members and collaborators count as approvers; GitHub calls a
  member of an organisation a member even if they may only read this repository, and hides a private membership, whose
  approval then does not count. Somebody else who pushed commits to the pull request is not known as its author: let the
  branch protection require approval of the last push. The workflow in this repository has been exercised only by the local
  simulation in `tests/attacks/ci_sim.py`, not on GitHub.
- **N7. Collusion or a careless approver.** `--approved-by` is the runner's statement. If the approver is the author
  under another name, or approves without looking, the checker cannot know. If no author is named anywhere, an approval
  of a changed claim is accepted at the runner's word, and the line of the PASS says that nobody compared the two. Two
  people whose names differ only in letters that look alike (i, l, 1) are taken for one: name the approver another way.
- **N8. Secrets that do not look like secrets.** Withholding and redaction go by the variable's name (TOKEN, SECRET,
  PASSWORD, KEY, ...). A secret in a variable called `STRIPE` or in a file is not protected.
- **N9. Results that differ between machines or runs.** A claim that passes on one machine and not another is
  reported as it ran here. The checker does not retry and does not average. A claim that passes and then, unchanged,
  does not pass again a moment later is UNVERIFIED (P7).
- **N10. Platforms not tested.** Developed and tested on Linux with Python 3.13 (and 3.9 for syntax). Windows and
  macOS behaviour is designed for but has not been run.
- **N11. A check loosened in advance.** A new test file, or a new helper for one, that also loosens the older tests is
  not reported while the work is still right, because the old tests pass without it too (P9). From then on it is part of
  the previous version, and a later change can break the work behind it. The same goes for everything a baseline is
  silent about: the first version of a check is accepted as it is, and only a reader can say whether it is a good one.
