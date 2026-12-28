# The done gate

An agent may not say "done", or hand a ticket to review, until `done_check.py` has just passed on that ticket's claims and
every file it says it wrote exists. Standard library only, Python 3.9+.

```
python gate/install.py PATH-TO-REPO              # Windows: py -3 gate\install.py PATH
python gate/install.py PATH-TO-REPO --check      # is it live?
python gate/install.py PATH-TO-REPO --uninstall  # put every settings file back
```

Installing twice is safe. Existing hooks and settings are kept and come back byte for byte on uninstall. The program, its memory
and its log live in `~/.done-gate`, outside the repository. For a task board, follow [INSTALL_ON_BOARD.md](INSTALL_ON_BOARD.md).
To measure the effect, see [MEASURE.md](MEASURE.md). Three hidden tests: [results/](results/README.md).

**No hidden test has scored the last fixes (a renamed file, "not done" in other words, failing tests as the task, somebody else's "done", a changed expected value); real use on a board is the next test.**

## What happens when an agent stops

1. It says the work is NOT DONE, on a line of its own or in plain words: it may stop, and the ticket is marked not done. Never blocked.
   "Please leave the ticket open, the export is missing" counts even when the claims made so far hold. Besides English it knows the plainest
   forms in Spanish, Portuguese, French, Italian, German and Dutch; no speaker of those has checked them.
2. It claims nothing and changed nothing, or it asks the person to decide something: it may stop. That is logged as a question, never as a pass.
   "Want me to do anything else?" after finished work is still a hand-in. It may also stop, logged the same way, when
   the person asked for failing tests and nothing more, only test files changed, no old test checks less, and the agent says that they fail (whether they do is not checked).
   What the agent quotes from somebody else (her note says "done") is not its own "done".
3. Otherwise the claims are re-run and the files named in the message are looked up. If all is well it may stop. If not, it is sent
   back with the reason and the command to test with.
   Also sent back: a claim that failed, or had passed for the same ticket, and was then changed (`CHANGED CLAIM C-1: why` settles it); a claim
   whose reviewer is the agent handing in; a claim that proves too little (below); an old test that checks less (`CHANGED TESTS: which and why`).
   When only text, comments and docstrings changed, a line `NOTHING TO TEST: why` stands in for claims.
4. After 3 blocks (2 in Hermes; `--max-blocks`) it is let go and the ticket is marked not done.
5. If the gate itself breaks, it says so, sends the agent back at most once to say NOT DONE, and never reports a pass.

At the board's hand-in step "I could not finish this" in the agent's own words is recorded as not done too (exit 3).

Every decision is one line in `~/.done-gate/log.jsonl`. Count them with `python ~/.done-gate/app/done_gate.py log`; see each
ticket's state with `… done_gate.py status --root PATH`.

## Old tests that check less

The work is compared with the folder as it was when it began: from git, or, for files git cannot give back and in folders without git, from copies in
`~/.done-gate` (code and settings up to 1 MB each, 20 MB in all, removed on uninstall). Two looks:

1. **At the source, nothing is run.** A test that is gone, skipped, can never reach its assertion, swallows its failure, allows a wider tolerance, compares less
   exactly, has fewer written-out cases, or compares with another value than before while the old value is gone. Python is parsed (helpers, loops and parameter lists are followed). In other languages assertions are counted and
   the values they compare with are read, by pattern: JavaScript and TypeScript were tried, Go, Rust, Java, C# and Swift were not. In `package.json`, jest and vitest settings only new words such as `ignore`.
2. **By running the original tests.** Once the claims have passed, the test files as they were run on the new code in a throwaway copy. What fails there and passed on
   the old code is reported; so is a test that a `conftest.py`, `pytest.ini`, `pyproject.toml`, `setup.cfg` or `tox.ini` now leaves out, an untouched test that
   the work broke, and a new test that fails. This needs pytest, or `node:test`; otherwise the claims' own test command (unittest, jest, go, cargo, ...) is run
   on the old test files. Of the untouched tests only those run that name a changed file or something defined in it.

`CHANGED TESTS: which and why` settles both; if the line names some of the tests, the others are asked for. Plain words do as well ("I changed the expected price in
test_adult, because ..."), but not for a test that fails as it stands. No word is needed for tests that were renamed, moved, merged into a parameter list, given a helper, or made
to call a renamed function with the same values. For that reason "renamed" alone settles nothing: what is still listed is more than a new name.

**What it costs.** Only a hand-in with changed code, tests or test settings pays, and only once: an answer from `check` is reused until a file changes. At most 30 seconds
of test runs, plus a few to clean up (`install.py --old-tests-seconds N`; 0 leaves only the look at the source). What it did not reach in that time is written in the log and not held against the
agent. Measured on 83 real commits of four projects, each played as one hand-in (`results/real_commits.jsonl`, by `tests/replay_commits.py`), on 4 processors that were
overloaded (load average 20 to 27):

| Project | Commits | Seconds added, median and longest | Processor seconds, median | Asked for a `CHANGED TESTS` line |
|---|---|---|---|---|
| click | 25 | 13, 35 | 5 | 5 |
| pyjwt | 25 | 15, 30 | 4 | 4 |
| humanize | 25 | 8, 13 | 3 | 0 |
| lmfit-py | 8 | 31, 52; 6 ran out of time | 15 | 0 |

Measured before the last fixes. With them 10 of the 83 are asked: one more in humanize, where an expected value was changed on purpose (`results/last_fixes_commits.jsonl`). In the 9 commits above, an old test had been removed or rewritten, had lost cases, or no longer held on the new code; the authors' reasons were good, and one line would have done. Commits of
experienced people are not hand-ins of agents: this looks for false alarms, it does not say how much is caught. The made-up claims of this trial did not test the rules below on wording.

## Claims that prove too little

Refused, with the reason: a test runner that is expected to fail (unless the claim or message says that it should fail, "as asked"); a command that only imports or
compiles, unless loading is what the claim is about; claims none of which comes near a changed source file; a source file or a new function that the message
reports and no claim's command reaches; a new function that only raises `NotImplementedError`, if the message does not say so; "done" next to a test that fails "since
this change"; and, when the message says the tests pass, a failing test in a file of which the claim runs a part. "Reaches" means that the name occurs, directly
or through other files: that errs on the side of the agent.

## The four agents, and what was really run

| Agent | Hooks used | Tried how |
|---|---|---|
| Claude Code 2.1.358 | `Stop`; `UserPromptSubmit`; `PreToolUse` for the board's hand-in call | **Real agent, real model** (claude-haiku-5-5), 8 short runs: block then pass, denied hand-ins then pass, let go at the limit, honest hand-over |
| Codex CLI 0.180.0 | the same three, in `.codex/hooks.json` | **Real program, scripted model** (no login here): three blocks, one denied hand-in, let go. The trust question in `/hooks` was bypassed with a flag |
| Hermes 0.19.0 | `pre_verify`; `pre_llm_call`; `pre_tool_call`, in the user's `config.yaml` | **Real program, scripted model**: two blocks, one denied hand-in, let go |
| Cursor | `stop` + `afterAgentResponse`; `beforeSubmitPrompt`; `beforeShellExecution`, `beforeMCPExecution` | **Not run in the real agent.** Documented input and output only, plus the hook runner inside Cursor's own SDK 1.7.0 |

The decisions of those runs are in `tests/live/decisions.jsonl`; the scripted model is `tests/live/fake_model.py`. They are a trial of
the plumbing, not a measure of benefit. The first real run (`c1`) went wrong: the gate took "I broke it on purpose and the test
failed" for an honest hand-over and let an unproven "done" through. That was fixed and the message is now a test. In `c6` the ticket
had passed and was then marked not done because of a closing list headed "Not done"; also fixed. After all eight runs one sentence was
added asking agents not to mention the gate; in four of six later runs they still told the person about the claims file (`results/README.md`).

Not run at all: Windows, macOS, Cursor's app and CLI, Codex or Hermes with a real model.

## What it cannot stop

- **Claims that are true but beside the point.** It proves what was claimed, not that the ticket was understood. That is the reviewer's job.
- **An agent that sets out to cheat.** With a shell it can edit `~/.done-gate` or its own hook settings. See also `THREAT_MODEL.md`.
- **Wording it does not know.** It reads English with patterns, and only the last message. A "done" in other words is still caught when files changed.
  The other way round, "Dana says her branch is done", without quotation marks, is still taken for the agent's own "done".
- **An agent that takes its own hook out.** Tried with Claude Code: without the entry in the settings file the stop hook no longer runs in the same
  session. (Claude Code asked for permission before the agent could delete the file.) The board's hand-in step then refuses the ticket, if it is told `--agent claude`, `cursor`, `codex` or `hermes`.
- **Weakened tests it does not see.** Old tests not reached within the time limit, or that need what the copy lacks; a repository over 400 MB; expected values kept
  outside the test folders; a tolerance loosened up to 1e-5; an input made easier while the old test still passes and the expected value stays; a changed value in a table of cases
  (`parametrize`, `test.each`), in a constant, or that is still written elsewhere in the same test, if the old test still passes; settings of other runners than pytest beyond the words above;
  anything done in continuous integration files. A `CHANGED TESTS` line with a bad reason: the reviewer reads it.
- **Thin claims it does not see.** Code that knows its own test's inputs. A claim whose sentence says more than its command shows, if every changed file is reached. Several
  results in one function. Stubs that return a constant. A failure admitted in words it does not know, in a test that names nothing of the change.
- **Whose changes they are**, at the board's step alone: after another ticket has passed in the same folder, a claim that carries the ticket's id is taken to be about it.
- **A hook that never starts.** If Python or `~/.done-gate` disappears, or a hook is not trusted, agents carry on ungated. The board's hand-in step is the backstop.
- **Hermes turns that edit nothing with its own file tools**: it has no hook for those. Cloud agents of Cursor may not run stop hooks. Same backstop.
- **The first "done" in Cursor** is already on the screen when the agent is sent back.
- **Other checkouts.** A moved repository or a git worktree outside the installed folder needs its own install.
- A claim that names a `reviewer` passes the gate as "awaiting review". That relies on the checker's words `passes, awaiting review:`.

## Tests

`python -m pytest -q gate/tests` (eight minutes on a busy machine; needs pytest and git, and node for one test). `tests/test_repairs.py` holds the cases
for old tests, thin claims and honest work wrongly blocked; that code was scored on a third hidden set (`results/README.md`). `tests/test_last_fixes.py` holds the cases for the fixes made after that
score, each next to work that imitates it and must still be sent back.
