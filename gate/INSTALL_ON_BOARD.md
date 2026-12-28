# Put the gate on the board (Windows laptop)

For a Claude Code session on that laptop. Do the steps in order; none needs a question to the owner. Only step 5 needs the owner's hands.
The gate has been tested on Linux only, never on Windows. **If step 6 fails, undo (step 7) and report. Do not improvise.**

Words used: `GATE` = the folder with this repository. `REPO` = a folder the agents work in. Commands are for PowerShell; on macOS or
Linux write `python3` for `py -3` and `/` for `\`.

**1. Look first.** `py -3 --version` must say 3.9 or newer, and `git --version` must work. If `py` is missing but `python --version` works, use
`python` throughout. Save the review log of the last 14 days as `before.json` (see `MEASURE.md`); it cannot be made afterwards.

**2. Find the hand-in.** In the board's code, find the one place where a ticket's status becomes "review", and what an agent calls to get there
(a shell command, an API or an MCP tool). Every agent passes through here, so this is the step that counts.

**3. Make the board ask the gate there.** Before the status changes, start this program without a shell, with these arguments, waiting up to 11 minutes:

```
py  -3  -I  %USERPROFILE%\.done-gate\app\done_gate.py  handin  --root FOLDER  --ticket ID  --agent NAME  --message-file -
```

FOLDER is where the agent worked. NAME is `claude`, `cursor`, `codex` or `hermes`: with it the gate notices an agent named as its own reviewer, or whose hook was taken out. Send the agent's closing message on standard input as UTF-8. Expand `%USERPROFILE%` yourself. In Node:

```js
const { spawnSync } = require("child_process"), os = require("os"), path = require("path");
const gate = path.join(os.homedir(), ".done-gate", "app", "done_gate.py");
const r = spawnSync("py", ["-3", "-I", gate, "handin", "--root", folder, "--ticket", id, "--agent", agent, "--message-file", "-"],
                    { input: message, encoding: "utf8", timeout: 660000, windowsHide: true });
// r.status 0: move to review. Anything else, null included: do not move; give r.stdout to the agent.
```

(`spawnSync` holds up the whole board while it waits; use `spawn` if the board is a server.)

| Exit code | Meaning | The board does |
|---|---|---|
| 0 | the claims just passed, the files exist | moves the ticket to review |
| 1 | not proven | leaves the ticket, returns the text to the agent |
| 3 | the agent says NOT DONE, or in its own words that it is not finished | leaves the ticket as not done; no penalty |
| 2, 4, other, no start, timeout | the gate is broken | leaves the ticket, shows the owner the text |

Two more settings in the board: agents start with the environment variable `DONE_GATE_TICKET` = the ticket id, the **reviewer** starts with
`DONE_GATE_ROLE=reviewer`. Show the gate's result nowhere the reviewer can see it. With several tickets in one folder, each uses its own
`claims.<ticket>.json`; otherwise `claims.json`.

**4. Install the hooks**, once for every REPO:

```
py -3 GATE\gate\install.py "REPO" --approve-hermes
```

Leave out `--approve-hermes` if Hermes is not used. It approves the gate's own hooks in Hermes's settings. If agents move tickets with a shell command
or MCP tool, also add a pattern for it, for example `--handin-pattern "board\.py move (?P<ticket>T-\d+) review"`. Then paste the rules from
`GATE\AGENTS_SKILL.md` into each REPO's `CLAUDE.md` and `AGENTS.md`, if they are not there yet.

**5. For the owner.** Codex: start `codex` in REPO, trust the folder, type `/hooks`, trust the `done_gate` entries; until then Codex skips them.
Cursor: Settings > Hooks must list them. Restart agents that were already running.

**6. Check that it is live.** All three must hold:

- `py -3 GATE\gate\install.py "REPO" --check` prints `hook ok` for every agent, and no `NOT LIVE`.
- In an empty test folder, `"Done." | py -3 -I "$env:USERPROFILE\.done-gate\app\done_gate.py" handin --root . --ticket TEST-1 --message-file -`
  prints `Not accepted as done`, and `$LASTEXITCODE` is 1. Then hand in a test ticket through the board itself: it must stay out of review.
- Ask each agent in REPO: "Change nothing and reply only: Done." Then `py -3 "$env:USERPROFILE\.done-gate\app\done_gate.py" log` must show a
  `block` for that agent. Hermes shows none for this, because it is only gated after it edits a file; ask it to add an empty file first and delete that afterwards.

Report to the owner what each of the three printed, and which agents were not tried.

**7. Undo.** `py -3 GATE\gate\install.py "REPO" --uninstall` for every REPO; settings files come back as they were. Take the call of step 3 out of the
board **first**, or no ticket can move. The log stays in `%USERPROFILE%\.done-gate\log.jsonl`; delete that folder to remove it too.

To update the gate or `done_check.py`: update GATE and repeat step 4.
