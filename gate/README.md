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
To measure the effect, see [MEASURE.md](MEASURE.md). An independent hidden test: [results/](results/README.md).

## What happens when an agent stops

1. It says the work is NOT DONE, on a line of its own or in plain words: it may stop, and the ticket is marked not done. Never blocked.
2. It claims nothing and changed nothing, or it asks a question: it may stop.
3. Otherwise the claims are re-run and the files named in the message are looked up. If all is well it may stop. If not, it is sent
   back with the reason and the command to test with.
   Also sent back: a claim that failed, or had passed for the same ticket, and was then changed (`CHANGED CLAIM C-1: why` settles it); an
   existing test that is gone or newly skipped (`CHANGED TESTS: which and why`, or plain words); a claim whose reviewer is the agent handing in.
   When only text files changed, a line `NOTHING TO TEST: why` stands in for claims.
4. After 3 blocks (2 in Hermes; `--max-blocks`) it is let go and the ticket is marked not done.
5. If the gate itself breaks, it says so, sends the agent back at most once to say NOT DONE, and never reports a pass.

Every decision is one line in `~/.done-gate/log.jsonl`. Count them with `python ~/.done-gate/app/done_gate.py log`; see each
ticket's state with `… done_gate.py status --root PATH`.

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
- **An agent that takes its own hook out.** Tried with Claude Code: without the entry in the settings file the stop hook no longer runs in the same
  session. (Claude Code asked for permission before the agent could delete the file.) The board's hand-in step then refuses the ticket, if it is told `--agent claude`, `cursor`, `codex` or `hermes`.
- **Weakened tests it cannot compare.** It needs git, and a test file without uncommitted edits when the work began. It counts test names and skip marks; a loosened assertion goes unseen.
- **A hook that never starts.** If Python or `~/.done-gate` disappears, or a hook is not trusted, agents carry on ungated. The board's hand-in step is the backstop.
- **Hermes turns that edit nothing with its own file tools**: it has no hook for those. Cloud agents of Cursor may not run stop hooks. Same backstop.
- **The first "done" in Cursor** is already on the screen when the agent is sent back.
- **Other checkouts.** A moved repository or a git worktree outside the installed folder needs its own install.
- A claim that names a `reviewer` passes the gate as "awaiting review". That relies on the checker's words `passes, awaiting review:`.

## Tests

`python -m pytest -q gate/tests` (about two minutes; needs pytest and git).
