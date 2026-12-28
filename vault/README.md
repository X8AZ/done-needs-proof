# Locked sessions and checked memory

Two add-ons to done-needs-proof. Both run on your own machine and send nothing anywhere.

- **Locked sessions.** Your AI agent's session log is locked piece by piece while the session still runs. Likely secrets are
  taken out first. Later you can show that a session is the one you locked, or see which piece was changed.
- **Checked memory.** Short lessons for the next session. A lesson counts as a fact only after somebody other than its author
  has checked it.

A small **connector** (a local MCP server) lets the agent use both. It has no wallet, no key to money and no way to spend.

## What it protects

| If this happens | You are covered because |
|---|---|
| Somebody copies your store of locked sessions | They cannot read it without a key. The lock is [age](https://age-encryption.org), a published format, with its post-quantum keys |
| One session has to be shown to someone | `share` gives that session's own key. It opens no other session |
| One session must become unreadable | `destroy` deletes its only key. The other sessions stay readable |
| Somebody edits, swaps, removes or replaces a piece | `verify` names the piece |
| Somebody edits a lesson, or cuts off the block that cancelled it | The memory does not load at all, and says why |
| An agent marks its own lesson as checked | It does not count. A verdict needs the signature of a checker you trust, who is not the author |

## What it does not protect

- **A seal shows "not changed since". It never shows "true".** A session can be faked before it is locked. Locking in small
  pieces while it runs makes that harder, not impossible.
- **The seal here is a stand-in.** It is a numbered list in a file on your machine (`journal.jsonl`). It catches mistakes and
  outsiders. It does not show anything against you, the owner, unless the reader kept an older copy of that file. An outside
  stamp is being built in `app/` and is not connected yet.
- **Finding secrets is guessing.** It misses some; see the numbers below. Look at `scan LOG --reveal` before you share
  anything. Names, addresses and other personal data are not looked for.
- **Your unlocked log stays where it was.** Claude Code keeps its logs under `~/.claude/projects`. This tool never deletes them.
- **Someone who controls your account** can read the owner key and the logs themselves, and can add a trusted checker. Keep
  checkers' keys on another account or machine if the agent might misuse them.
- **Two names, one person.** An author who also has a trusted checker's key under another name is not noticed.
- **What you shared is out.** A shared key cannot be called back, and `destroy` does not reach copies or backups.
- **Text in memory is marked as data, not orders.** A model may still be swayed by it. Checkers should read a lesson with that in mind.
- Anyone can see how many pieces a session has, how big they are, and the times in the records.
- The signatures on verdicts are ordinary SSH signatures. They are not post-quantum. The locks are.

## The two keys: read this once

`init` makes an **owner key** (stays in the vault) and a **recovery key** (goes where you say; it must be outside the vault).
Each of them alone opens every session.

- Lose **one**: nothing is lost. `recover` makes a new pair from the one that is left.
- Lose **both**: every locked session is gone for good. Nobody can help, not even the people who wrote this.
- Lose the **vault folder**: the recovery key opens nothing by itself. Back up the folder too, and not in the same place as the key.
- Someone **stole** one: run `recover` as well, but count the sessions in any older copy of the vault as read.

Move the recovery key off the computer today, then prove that it works:

```
python3 -m vault drill --recovery /media/usb/recovery.key
python3 -m vault recover --with /media/usb/recovery.key --new-recovery /media/usb/recovery2.key     # after losing the owner key
```

`drill` opens every session's key, and one piece of each, with the recovery key.

## Try it in five minutes

You need Python 3.11 or newer on Linux (tested with 3.13; macOS should work and was not tried; Windows does not), `age` and `age-keygen` 1.3 or newer (`age --version`; many systems still ship 1.1 or
1.2), and for memory `ssh-keygen`. Get age from <https://github.com/FiloSottile/age/releases>, or with
`go install filippo.io/age/cmd/...@v1.3.2`. If the tools are not on the PATH, set `DONE_VAULT_TOOLS` to their folder.

Run this from the top folder of this repository. It uses a throw-away vault.

```
export DONE_VAULT=/tmp/try/vault && mkdir -p /tmp/try/usb
python3 -m vault init --recovery /tmp/try/usb/recovery.key

printf 'building\nDB_PASSWORD=blue-Lamp-42\ndone, 12 tests pass\n' > /tmp/try/log.txt
python3 -m vault scan /tmp/try/log.txt           # what would be removed
python3 -m vault add /tmp/try/log.txt            # locks it; prints the session's id
python3 -m vault list
ID=$(python3 -m vault list | cut -d' ' -f1)
echo 'one more line' >> /tmp/try/log.txt
python3 -m vault close $ID                       # locks the rest
python3 -m vault read $ID                        # the password is gone
python3 -m vault verify $ID                      # RESULT   The same as what was sealed.

printf x >> /tmp/try/vault/store/$ID/000002.age  # now spoil the second piece
python3 -m vault verify $ID                      # CHANGED  piece 2 was changed
```

Memory, with one lesson and one checker:

```
python3 -m vault memory save "The build needs a clean cache." --evidence /tmp/try/log.txt --author my-agent
python3 -m vault memory load                     # 0 checked lessons, 1 not checked
ssh-keygen -q -t ed25519 -N '' -f /tmp/try/bob
python3 -m vault memory trust bob /tmp/try/bob.pub
python3 -m vault memory check 1 --verdict passed --checker bob --key /tmp/try/bob --how "built it twice"
python3 -m vault memory load                     # now it is a fact
```

For a real session, leave this running beside your agent. It locks new lines once a minute:

```
python3 -m vault watch ~/.claude/projects/YOUR-PROJECT/YOUR-SESSION.jsonl
```

If you know some secrets of yours, put them in a file, one on each line or as `NAME=value`, and add `--known FILE`. They are then
always removed.

## The connector

```
pip install -r vault/requirements-connector.txt
```

```json
{"mcpServers": {"done-vault": {
  "command": "python3",
  "args": ["-m", "vault", "--vault", "/home/you/.done-vault", "connector", "--author", "my-agent"],
  "env": {"PYTHONPATH": "/path/to/this/repository"}}}}
```

| Tool | What it does |
|---|---|
| `seal_done` | Locks what is new in the running session, then seals the agent's "done" with the commit and the session, before anyone checks it |
| `save_lesson` | Writes a lesson down as **not checked** |
| `load_memory` | The checked lessons, within a size limit |
| `verify_record` | Is this claim, session or memory unchanged? |

Trusting a checker, giving a verdict, sharing and destroying are not in it. Those stay with a person at the command line. The author's name
comes from your settings, so an agent cannot pick another one.

## How memory decides

A **lesson** block holds one statement, a link to its evidence, its author, what it builds on, and the fingerprint of the block before. A
**verdict** block repeats all of that with the verdict and the checker, and is signed. Nothing is edited; everything else is a new block.

A lesson loads as a fact only if all of this holds:

1. The whole chain is unbroken and sealed as written, and no block this machine has seen before is missing.
2. A trusted checker who is not the author has passed it, and no trusted checker has it as failed.
3. It is not cancelled, and nobody has objected since it was passed. Anyone may object; only a trusted checker can end the matter.
4. Everything it builds on is a fact too.
5. Its evidence, if it is a file on this machine, is still the file that was checked.

All other lessons are counted, kept apart, and shown only when you ask (`--unchecked`), with a label. The loaded text is at most 6,000
bytes unless you say otherwise. It ends with the number and fingerprint of the newest block: give them to a new machine
(`memory load --seen NUMBER:FINGERPRINT`) and it will notice if later blocks were cut off.

If you put back an old backup of the memory on purpose, loading is refused because newer blocks were seen. Delete `seen.json` in the vault to
accept the old state.

## What was measured

**Secrets found and missed.** Four test sets of made-up sessions were written by other AI models that could not see the detector (their
instructions are in `results/planted_prompt.txt`). Each was scored once before the detector's author looked at it. This is the honest number:

| Set, written by | Secrets found | Harmless look-alikes kept |
|---|---|---|
| a, Claude Sonnet | 93 of 105 | 157 of 164 |
| b, Claude Fable | 109 of 116 | 155 of 174 |
| c, Claude Opus | 95 of 110 | 111 of 116 |
| d, Claude Opus | 103 of 116 | 107 of 108 |
| **All** | **400 of 447 (89%)** | **530 of 562 (94%)** |

By difficulty: 215 of 220 plain ones, 145 of 152 awkward ones, 40 of 75 very hard ones. **So expect about one secret in ten to be missed**,
mostly passwords with no word near them that says so: in loose sentences, in unlabelled columns, as a bare argument of a script.
After each score the author fixed what could be fixed. The detector now finds 437 of the same 447, but that is not a blind number any more
and says little about your logs. The four sets come from models of one company, and so does the author.

**Time and size**, on 24.6 MB of real helper-agent logs (23 files; totals only, nothing from them is in this repository). For each MB of log:
about 1.5 seconds of processor time to clean, lock and seal; 0.04 seconds to unlock and check; 0.23 MB stored in pieces of 256 KB, or 0.43 MB in
pieces of 8 KB. Every piece carries about 1.7 KB of lock, so many tiny pieces cost space. The detector took something out 152 times, 6 for
each MB. The author looked at the most frequent ones and nearly all were false alarms, such as links and file names. Nobody knows how many
real secrets were in those logs, so nothing can be said about misses there.

**Tokens.** The index of a memory with 100 made-up lessons is 5,720 bytes, 2,318 tokens, and shows 32 of the 100; the rest are found
with `--about WORD`. The middle one of the 23 logs had filled 166,863 tokens of its model's context by its own count. So loading the memory costs
about a seventieth of rereading one such session. This says nothing about whether the lessons are as useful as the session. That was not
measured. Checking and loading those 100 lessons took 2.3 seconds.

Not measured: any effect on an agent's work; other machines; logs from other tools than Claude Code. The connector was tried with the official
Python client and once with a real Claude Haiku session.

Recount: `python3 -m vault.measure secrets vault/results/planted_*.json.gz`, `python3 vault/results/rescore.py` (first looks), and
`python3 -m vault.measure logs YOUR-LOGS...`. The raw figures are in `results/`.

## Storage places

Locked pieces are kept in a local folder. Other places are plug-ins behind four calls (`put`, `get`, `delete`, `estimate`, in `storage.py`).

| Place | State | A 2 MB session would cost |
|---|---|---|
| Local folder | works | nothing |
| Walrus | **not built** | about 0.2 cents a month, rented |
| Arweave | **not built** | about 11 to 17 cents once; can never be deleted |
| Zcash | **not built** | about $31 to $153 once; can never be deleted |

"Not built" means: no code that connects, no account, no key, no wallet. Trying to use one gives an error. The prices are estimates from
28 December 2026 and move daily. The names only say which service is meant. None of them has endorsed this project or has any part in it.
Be careful with personal data on a public chain, even locked: it cannot be taken back.

## Connecting another sealer

Everything sealed here goes through three calls in `seals.py`: `seal(fingerprint)` gives a proof for 32 bytes, `check(fingerprint, proof)` says
what it is worth, `newer(fingerprint, proof)` fetches a more complete one. Only fingerprints are handed over, never text. Every record has a
random salt, so a fingerprint cannot be matched by guessing. The fingerprint of a whole log (`log-line ID`) uses the same formula as the
sealed history in `app/`, so the same line works in a commit message there.

## Files

| File | What is in it |
|---|---|
| `redact.py` | Finding likely secrets |
| `age.py` | Calls the published age programs. There is no cryptography of our own |
| `sessions.py` | Pieces, keys, sharing, destroying, recovering, checking |
| `chain.py`, `seals.py`, `base.py` | Numbered records, the sealer agreement, small helpers |
| `memory.py`, `done.py` | Lessons and verdicts; sealed "done" claims |
| `connector.py` | The MCP server |
| `storage.py` | Storage places and prices |
| `measure.py`, `results/` | The measurements above |

Tests: `python3 -m pytest vault/tests`. They stop with a message if age 1.3 is missing, and fail if anything tries to use the network.
