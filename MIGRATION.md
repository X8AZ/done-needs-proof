# Moving from done_check 0.1 to 0.2

Version 0.1 checked that a string the author chose appears in the output of a command the author chose. A red-team
run on 2026-12-26 found 39 ways to get a wrong verdict out of it (see `CHECKER_RESULTS.md`). Version 0.2 closes them
by changing what a claim is. An old `claims.json` still loads, but most old claims will now be refused or come out
UNVERIFIED until they are updated. Nothing is graded more kindly than before.

## What to change in a claims file

| In 0.1 | In 0.2 | Why |
|---|---|---|
| no `control` | `"control": {"file": "work.py", "find": "old text", "replace": "new text"}` or `{"file": "data.json"}` (empties the file) | A claim that reproduces but has no control is UNVERIFIED (exit 2). The checker applies the break, re-runs the command, requires red, and puts the file back. The control must be a file of the work: not the script or tests the command runs, not test configuration, not the claims file. For `expect_tests` claims the break must make at least one test fail, so use an edit, not an emptied file. |
| `"expect": "50"` matched anywhere in stdout or stderr | `expect` / `expect_all` must equal a **whole line** of **standard output** | "validation not passed" contained "passed"; "150" contained "50"; a traceback contained anything. |
| `"expect_regex": "\\d+ passed"`, `"reject_regex": "\\d+ (failed\|error)"` | `"expect_tests": {"passed": 12}` (at least 12 passed, none failed or errored; add `"skipped": 2`, `"xfailed": 1`, `"xpassed": 0`, `"deselected": 0` to allow that many) | The old pair accepted "0 passed" and "1 passed, 6 skipped", and rejected an honest "3 passed, 0 failed". A pattern that would accept such a summary is now refused. Works with pytest's summary line, unittest's "Ran N tests", or any runner that prints "N passed, M failed". |
| `expect_regex` searched anywhere | `expect_regex` must match a whole line of standard output | Same reason as `expect`. Add `.*` where you mean "anything here"; a reviewer can then see it. |
| `"cmd": "pytest -q \| tail -3"`, `"... \|\| true"`, `"a; b"`, `"x > /dev/null"`, `sh -c "..."` | one program: `"cmd": "python -m pytest -q tests"`, or a list `["python", "tools/check.py", "--strict"]`. Put pipelines in a committed script. | Commands are run without a shell, so the exit code graded is the program's own. |
| `python` had to be on PATH | `python` / `python3` as the first word means the Python running the checker | Machines with only `python3`. |
| exit code 127 meant "command not found" | the checker itself looks for the program; 127 is an ordinary exit code | A real program exiting 127 was UNVERIFIED; any failure could be softened with `\|\| exit 127`. |
| `"expect_empty": false`, `"expect": ""`, `"expect_all": []`, `"expect_all": "text"` | refused | They checked nothing. `expect_empty` can only be `true`, alone, and looks at standard output only. |
| `"reviewer": "agent-codex"` was enough | the name counts only when whoever runs the checker passes `--approved-by agent-codex` | The author typed it. Until confirmed the claim is UNVERIFIED ("awaiting review"). |
| a claim without `claim` text | `claim` (the sentence) is required | A claim is a sentence plus a check. |
| `"timeout": 30` (whole numbers only) | any positive number, also as text (`"0.5"`) | `"0.5"` crashed the run. |
| `--jobs N` | removed | A control edits a file in place for one run, so claims run one at a time. |
| an empty `"claims": []` passed | refused, exit 1 | Nothing claimed is nothing proven. |

New command-line options: `--baseline PATH` (the previous claims file, or a checkout of the previous version:
removed or changed claims, and with a checkout also edited tests and added test configuration, need
`--approved-by`), `--approved-by NAMES`, `--require-review`, `--committed` (grade a clean export of the last commit),
`--list` (print every command, run nothing), `--wrap CMD` (your sandbox in front of every command), `--pass-env NAME`.

Added in 0.2.1, after a second set of attacks (`CHECKER_RESULTS.md`, "Round 1"):

- A claim runs three times: as it is, with the control applied, and again with the control undone. A command that
  cannot be run twice in the same folder (it fails if its output folder exists, for example) is UNVERIFIED.
- `python -O`, `PYTHONOPTIMIZE=`, `env -S`, and `os.system` or `shell=True` inside `python -c` are refused in `cmd`.
- With `--baseline` and a folder, helpers and data files that a test mentions count as part of the check, not only
  files named like tests.
- Every test summary in the output counts, not only the last.
- A left-over `<file>.done_check_backup` stops the run. It used to be moved back without asking.
- A claims file that is a symbolic link, output over 5 MB, and a pattern that runs for more than 10 seconds are not graded.
- Commands get an empty cache for Python's compiled files, so the first import of a large package is slower.

Other behaviour that changed:

- Environment variables whose names look secret (TOKEN, SECRET, PASSWORD, KEY, AUTH, ...) are not passed to commands
  and their values are removed from the report. `--pass-env NAME` passes one.
- A run that ends in an uncaught Python traceback is a FAIL even if `expect_exit` matches the crash's exit code.
- In a git checkout, a claim that names an untracked or git-ignored file is UNVERIFIED.
- `claims_report.json`: `output_tail` became `stdout_tail` and `stderr_tail`; new top-level fields `checker`,
  `claims_file`, `tree`, `baseline`, `approved_by`, `removed_with_approval`; passing claims carry `control_run`.
- Exit codes are unchanged in meaning: 0 all PASS, 1 any FAIL or a refused file, 2 anything not verified.

## What happened to this repository's own files

| 0.1 | 0.2 |
|---|---|
| DNP-001 `python -m pytest -q tests` with the regex pair | `expect_tests` with the exact number of unit tests as the minimum, and a control that edits `done_check.py` |
| DNP-002 printed `validate(...)` and looked for "duplicate id" | runs the unit test that proves an invalid file is refused **and nothing in it is run** |
| DNP-003 three key words anywhere in the skill file | four whole lines of the rules; rewriting rule 3 to say the opposite now fails |
| DNP-004, DNP-005 re-counted the log with a one-line `python -c` | `examples/recount.py` re-counts the log **and** checks that `README.md` states those numbers |
| (none) | DNP-006 pins the review log by a fingerprint of its content; DNP-009 pins the CI workflow's trusted-checker lines |
| (none) | DNP-007 (slow) runs the 39-hole attack suite; DNP-008 (slow) runs the planted-break suite |
| `tests/test_done_check.py`, 7 tests | the same 7 names, migrated, plus the tests for 0.2. `test_missing_command_is_unverified_not_pass` used to assert `grade(..., 127, ...) == UNVERIFIED`, which was hole 29; it now runs a program that does not exist. |
| `.github/workflows/done-check.yml` ran the pull request's own `done_check.py` on `pull_request` | runs the base branch's `done_check.py` on `pull_request_target`, with the base branch's checkout as baseline and GitHub's list of approvers |
| `examples/lmfit_1072/`, `examples/board_review_log.json` | unchanged. The worked example has no claims file of its own, so there was nothing to migrate. |

## Two things to know before switching a repository over

1. **The pull request that introduces 0.2 is not checked by 0.2.** Until it is merged the base branch still holds the
   0.1 workflow. Someone has to read that one pull request by hand. From the next pull request on, the base branch's
   0.2 checker is the one that runs.
2. **The first run against an old baseline flags every claim as changed.** That is correct: adding controls and
   changing evidence is a change to the checks, and it needs one approval (`--approved-by`).
