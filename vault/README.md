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
| Somebody copies the `store/` folder with the locked pieces | They cannot read it without a key. The lock is [age](https://age-encryption.org), a published format, with its post-quantum keys |
| One session has to be shown to someone | `share` gives that session's own key. It opens no other session |
| One session must become unreadable | `destroy` deletes its only key in this vault. The other sessions stay readable |
| Somebody edits, swaps, removes or replaces a piece | `verify` names the piece. If the end was cut off, it says how many records are gone and from which piece on |
| Somebody edits a lesson, or cuts off the block that cancelled it | The memory does not load at all, and says why, as long as the journal or this machine still knows that block (see below) |
| An agent gives its own lesson a verdict | It does not count. A verdict needs the signature of a checker you trust, who is not the author. This holds only if the agent cannot change your list of checkers (see below) |

## What it does not protect

- **A seal shows "not changed since". It never shows "true".** A session can be faked before it is locked. Locking in small
  pieces while it runs makes that harder, not impossible.
- **The vault folder itself is not locked.** `owner.key` lies in it, so whoever has the whole vault folder can read everything. Even
  without that key one can still read your lessons, the "done" claims, the names in them and the paths of your logs. Only the
  sessions, and the notes about what was removed from them, are locked.
- **The seal here is a stand-in.** It is a numbered list in a file in the vault (`journal.jsonl`). It catches mistakes, and people who
  do not know about that file. It does not show anything against you, the owner, unless the reader kept an older copy of it. An
  outside stamp is being built in `app/` and is not connected yet.
- **Finding secrets is guessing.** It misses some; see the numbers below. Before you share a session, look at
  `scan ID --reveal`: it opens the locked session and shows the likely secrets still in it. `scan LOG` shows only what would be removed
  if the log were locked now, in one go. Names, addresses and other personal data are not looked for.
- **Your unlocked log stays where it was.** Claude Code keeps its logs under `~/.claude/projects`. This tool never deletes them.
- **Someone who controls your account** can read the owner key and the logs themselves, rewrite the journal, and add a trusted checker.
  **An agent with a shell on your account can do that too:** it makes a key, trusts it, and passes its own lessons. Keeping your
  checkers' keys elsewhere does not stop this. What does: run the agent under another account that cannot write to the vault folder.
  Without that, look at who is trusted: `memory load` names every checker with the date and marks new ones, and
  `memory checkers` lists the keys. `memory distrust NAME` takes one back, and lessons that only NAME had passed stop loading.
- **An agent can hold up a true lesson.** Anyone may object, so a lesson that says it replaces a fact stops that fact at once.
  Only a checker can cancel it for good. `memory load` says which checked lessons are held up.
- **Two names, one person.** An author who also has a trusted checker's key under another name is not noticed.
- **What you shared is out.** A shared key cannot be called back, and `destroy` does not reach copies or backups.
- **Text in memory is marked as data, not orders.** A model may still be swayed by it. Checkers should read a lesson with that in mind.
- Without a key one can see how many pieces a session has, how big they are, and the times in the records, also after `destroy`. The
  journal in a shared folder also shows how many other records you sealed, and when.
- The signatures on verdicts are ordinary SSH signatures. They are not post-quantum. The locks are.

## The two keys: read this once

`init` makes an **owner key** (stays in the vault) and a **recovery key** (goes where you say; it must be outside the vault).
Each of them alone opens every session.

- Lose **one**: nothing is lost. `recover` makes a new pair from the one that is left.
- Lose **both**: every locked session is gone for good. Nobody can help, not even the people who wrote this.
- Lose the **vault folder**: the recovery key opens nothing by itself. Back up the folder too (see below).
- Someone **stole** one: run `recover` as well, but count the sessions in any older copy of the vault as read.
- `recover` was **cut off** (power, a closed window): run it again, with a new file name for the new recovery key. Until all new keys are
  written down the old pair counts, after that the new one, never half of each. If two recovery key files are left, `drill` tells which one works.

Move the recovery key off the computer today, then prove that it works:

```
python3 -m vault drill --recovery /media/usb/recovery.key
python3 -m vault recover --with /media/usb/recovery.key --new-recovery /media/usb/recovery2.key     # after losing the owner key
```

`drill` opens every session's key, and one piece of each, with the recovery key. It refuses the owner key, in case you copied the wrong file.

**Backups.** Leave the owner key out, so that a stolen backup does not open the sessions, and keep it apart from the recovery key:

```
tar --exclude='*owner.key*' -czf /media/backup/vault.tar.gz ~/.done-vault
```

To use such a backup, unpack it and run `recover` with the recovery key. Lessons and claims in it are readable to anyone. `destroy` does not
reach into a backup.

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

If you know some secrets of yours, put them in a file, one on each line or as `NAME=value` (with or without `export`), and add
`--known FILE`. Each value of 4 characters or more is then removed wherever it stands in one line, also in its form for web addresses,
HTML or JSON. It is not found if the log broke it over two lines or turned it into something else, such as base64 with other text. The session
remembers where that file is, so the connector and `done` use it too; the values themselves are never written into the vault. If the file is
gone, nothing is locked until you name it again or say `--known none`.

A password that is a short plain word, a bare number or an id is removed next to its name but left elsewhere, because it would take half the
log with it. You get a warning with the lines. Put such a value in the `--known` file.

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
| `load_memory` | The checked lessons, within a size limit. With `seen`, it refuses a memory from which later blocks were cut off |
| `verify_record` | Is this claim, session or memory unchanged? |

Trusting a checker, giving a verdict, sharing and destroying are not in it. Those are commands for a person. The author's name comes
from your settings, so an agent cannot pick another one through the connector. One author can have at most 100 lessons waiting for a check.

## How memory decides

A **lesson** block holds one statement, a link to its evidence, its author, what it builds on, and the fingerprint of the block before. A
**verdict** block repeats all of that, and adds the verdict, the checker, the evidence file as it was then, and which lesson it cancels. It is
signed. Nothing is edited; everything else is a new block.

A lesson loads as a fact only if all of this holds:

1. The whole chain is unbroken, its own blocks have a seal, and no block is missing that was sealed or that this machine has seen before.
2. A trusted checker who is not the author has passed it, and no trusted checker has it as failed.
3. It is not cancelled, and nobody has objected since it was passed. Anyone may object; only a trusted checker can end the matter.
4. Everything it builds on is a fact too.
5. Its evidence, if it was a file on this machine when it was saved or checked, has not changed since. If the file is not there now, nothing is
   said against the lesson. Web addresses are not looked at. You are told when nobody watches the evidence.

**For the checker.** `memory show NUMBER` tells what else you should know: what the lesson builds on, what it is meant to replace, whether the same
words were rejected before. If it is meant to replace another lesson, you have to say what happens to that one: `--cancels NUMBER` ends
it for good, `--keeps NUMBER` does not.

All other lessons are counted, kept apart, and shown only when you ask (`--unchecked`), with a label. The loaded text is at most 6,000
bytes unless you say otherwise. What did not fit is listed by number; `--about "3 7"` or a word brings it up. The text ends with the number and
fingerprint of the newest block: give them to a new machine (`memory load --seen NUMBER:FINGERPRINT`) and it will notice if later
blocks were cut off.

**Older copies.** Which block was the newest is noted in `~/.local/state/done-vault`, outside the vault, after every save, check and load. So this
machine also refuses an older copy of the whole vault, in which a cancelled lesson would be a fact again. If you put one back on purpose:
`memory accept-older --yes`. Another machine, or one where that folder was lost too, cannot know. Neither can anyone tell if the whole memory is
deleted: it then loads as empty.

## What was measured

**Secrets found and missed.** Five test sets of made-up sessions were written by other AI models that could not see the detector (their
instructions are in `results/planted_prompt.txt`). Each was scored once before the detector's author looked at it. This is the honest number:

| Set, written by | Secrets found | Harmless look-alikes kept |
|---|---|---|
| a, Claude Sonnet | 93 of 105 | 157 of 164 |
| b, Claude Fable | 109 of 116 | 155 of 174 |
| c, Claude Opus | 95 of 110 | 111 of 116 |
| d, Claude Opus | 103 of 116 | 107 of 108 |
| e, Claude Fable | 110 of 118 | 119 of 125 |
| **All** | **510 of 565 (90%)** | **649 of 687 (94%)** |

By difficulty: 275 of 282 plain ones, 184 of 193 awkward ones, 51 of 90 very hard ones. **So expect about one secret in ten to be missed.**
After each score the author fixed what could be fixed. The detector now finds 552 of the same 565, but that is not a blind number any more
and says little about your logs. The sets come from models of one company, and so does the author.

An attacker then wrote 74 formats meant to get through, and 28 did. After fixing, 2 do; that is not blind either. The repairs did not help
on set e, which was scored after them: the detector from before found 111 there, one more.

Known to get through:
- a password in a sentence or a column with nothing near it that says so, or as a bare argument of a script;
- a bare string of 32 or 64 characters `0-9a-f`: it looks just like a checksum;
- a random-looking value under a field name such as `id` or `version`;
- anything in pictures, in packed files, in long base64 that is not text, or spelled out letter by letter;
- in a Claude Code log, a name in one message and its value in the next;
- formats nobody here thought of.

**Time and size**, on 24.6 MB of real helper-agent logs (23 files; totals only, nothing from them is in this repository). For each MB of log:
about 1.8 seconds of processor time to clean, lock and seal; 0.04 seconds to unlock and check; 0.23 MB stored in pieces of 256 KB, or 0.43 MB in
pieces of 8 KB. Every piece carries about 1.7 KB of lock, so many tiny pieces cost space. The detector took something out 150 times, 6 for
each MB. The author looked at the most frequent ones and nearly all were false alarms, such as links and file names. Nobody knows how many
real secrets were in those logs, so nothing can be said about misses there.

**Tokens.** The index of a memory with 100 made-up lessons is 5,850 bytes, 2,379 tokens, and shows 32 of the 100; the rest are found
with `--about WORD`. The middle one of the 23 logs had filled 166,863 tokens of its model's context by its own count. So loading the memory costs
about a seventieth of rereading one such session. This says nothing about whether the lessons are as useful as the session. That was not
measured. Checking and loading those 100 lessons took 2.8 seconds.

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
| Zcash | **not built** | about $31 to $156 once; can never be deleted |

"Not built" means: no code that connects, no account, no key, no wallet. Trying to use one gives an error. The prices are estimates from
28 December 2026 and move daily. The names only say which service is meant. None of them has endorsed this project or has any part in it.
Be careful with personal data on a public chain, even locked: it cannot be taken back.

## Connecting another sealer

Everything sealed here goes through four calls in `seals.py`: `seal(fingerprint, history)` gives a proof for 32 bytes, `check(fingerprint, proof)`
says what it is worth, `newer(fingerprint, proof)` fetches a more complete one, `sealed(history)` lists what was sealed in one history, so that
a missing end is noticed. `history` is the fingerprint of the first record. A sealer that cannot list may answer `None`; then a missing end is noticed
only by a machine that has seen it. Only fingerprints of whole records are handed over, never text. Every record has a random salt, so nobody who
sees only the sealer's side can find the text by guessing. Whoever has the record has the salt too. The fingerprint of a whole log (`log-line ID`) uses the same formula as the
sealed history in `app/`, so the same line works in a commit message there.

## Files

| File | What is in it |
|---|---|
| `redact.py` | Finding likely secrets |
| `age.py` | Calls the published age programs. There is no cryptography of our own |
| `sessions.py` | Pieces, keys, notes, sharing, destroying, recovering, checking |
| `chain.py`, `seals.py`, `base.py` | Numbered records, the sealer agreement, small helpers |
| `memory.py`, `done.py` | Lessons and verdicts; sealed "done" claims |
| `connector.py` | The MCP server |
| `storage.py` | Storage places and prices |
| `measure.py`, `results/` | The measurements above |

Tests: `python3 -m pytest vault/tests`. They stop with a message if age 1.3 is missing. A test fails if any Python program in it, the commands
and the connector included, tries to use the network. The `age` and `ssh-keygen` programs are not watched.
