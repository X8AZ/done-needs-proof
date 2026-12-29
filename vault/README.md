# Sealed "done", locked sessions and checked memory

Four add-ons to done-needs-proof. They run on your own machine. Nothing leaves it unless you switch stamping on and run `stamp --send`,
or name a block explorer.

- **Sealed "done".** When your agent says "done", that sentence becomes a numbered record at that moment: who said it, about which session,
  repository and commit. Later you can check that it is unchanged, and see whether somebody else has checked it. Once it has an outside stamp, so
  can anyone you give it to.
- **Locked sessions.** Your AI agent's session log is locked piece by piece while the session still runs. Likely secrets are
  taken out first. Later you can show that a session is the one you locked, or see which piece was changed.
- **Checked memory.** Short lessons for the next session. A lesson counts as a fact only after somebody other than its author
  has checked it.
- **Sealed blind votes.** Several AI judges each lock a vote on the same thing before they can see the others; then all are opened, and others can check
  that no locked vote was changed or copied. How it works and what it cannot stop is in [VOTES.md](VOTES.md); see it with `python3 -m vault vote tour`.

A small **connector** (a local MCP server) lets the agent use the first three; each judge in a vote has one of its own. It has no wallet, no key to money, no way to spend, and no way to
send a stamp.

See it all once, on a made-up session, in a few seconds (what it needs is under *Try it*):

```
python3 -m vault tour
```

## What it protects

| If this happens | You are covered because |
|---|---|
| Somebody copies the `store/` folder with the locked pieces | They cannot read it without a key. The lock is [age](https://age-encryption.org), a published format, with its post-quantum keys |
| One session has to be shown to someone | `share` gives that session's own key. It opens no other session |
| One session must become unreadable | `destroy` deletes its only key in this vault. The other sessions stay readable |
| Somebody edits, swaps, removes or replaces a piece | `verify` names the piece. If the end was cut off, it says how many records are gone and from which piece on |
| Somebody edits a "done", dates it back, moves it to another session or removes it | `claim verify` says CHANGED, as long as the cheat cannot rewrite the vault's sealed history. If they can, only an outside stamp helps, and a copy of it that they could not reach (see the table below) |
| Somebody takes a whole session out of the vault folder | `list`, `claim list` and `memory verify` say CHANGED: its rows are still in the sealed history. They cannot say which session it was. To end a session honestly use `destroy`, not `rm` |
| Somebody edits a lesson, or cuts off the block that cancelled it | The memory does not load at all, and says why, as long as the sealed history or this machine still knows that block (see below) |
| An agent gives its own lesson a verdict | It does not count. A verdict needs the signature of a checker you trust, who is not the author. This holds only if the agent cannot change your list of checkers (see below) |

## What it does not protect

- **A seal shows "not changed since". It never shows "true".** A session can be faked before it is locked. Locking in small
  pieces while it runs makes that harder, not impossible.
- **The vault folder itself is not locked.** `owner.key` lies in it, so whoever has the whole vault folder can read everything. Even
  without that key one can still read your lessons, the "done" claims, the names in them and the paths of your logs. Only the
  sessions, and the notes about what was removed from them, are locked.
- **Without an outside stamp, a seal is only your own word.** The sealed history is a database in the vault (`history/`). It catches
  mistakes, and people who do not know about it. It shows nothing against you, the owner, or against anyone who can write to the vault.
  An outside stamp does, once it is in a Bitcoin block. Stamping is **off** until you switch it on, and it has never been tried with the
  real stamp servers.
- **A verdict is its checker's word.** "PASSED" means that somebody whose key you trust signed that it passed. It does not make a claim true.
- **Finding secrets is guessing.** It misses some; see the numbers below. Before you share a session, look at
  `scan ID --reveal`: it opens the locked session and shows the likely secrets still in it. `scan LOG` shows only what would be removed
  if the log were locked now, in one go. Names, addresses and other personal data are not looked for.
- **Your unlocked log stays where it was.** Claude Code keeps its logs under `~/.claude/projects`. This tool never deletes them.
- **Someone who controls your account** can read the owner key and the logs themselves, rewrite the sealed history, and add a trusted checker.
  **An agent with a shell on your account can do that too (known as M6, and open):** it makes a key, trusts it, and passes its own lessons and claims. Keeping your
  checkers' keys elsewhere does not stop this. What does: run the agent under another account that cannot write to the vault folder.
  Without that, look at who is trusted: `memory load` names the checkers with the date, new ones first, and says how many it left out.
  `memory checkers` lists the keys. If the list has a line in it that this tool does not write, no verdict is looked at until it is gone. `memory distrust NAME` takes one back, and lessons that only NAME had passed stop loading.
- **An agent can hold up a true lesson.** Anyone may object (but not in the name of a trusted checker, and it is marked as not signed), so a lesson that says it replaces a fact stops that fact at once.
  Only a checker can cancel it for good. `memory load` says which checked lessons are held up.
- **Words that look alike.** If the words of a claim look the same as those of an earlier one, you are told, also if a letter was swapped for one of
  another alphabet. Words that were changed so that the eye sees it, such as "all tests are fine" for "all tests pass", count as others.
- **Long lines on a screen.** Text that somebody wrote stands in quotation marks. A line with such text is broken at the width of your screen, and each further line
  begins with `  | `, so nobody can make their text look like a line of ours. In a pipe or a file the width is 80, or what `COLUMNS` says; in a window
  narrower than that, look for the mark. Signs that look like a blank are shown as a blank. The one exception is a file that a judge in a blind vote has to read: it is shown
  unbroken between two lines that nobody can guess, with a mark for each hidden sign.
- **No links in a vault.** If anything inside the vault folder is a link to another place, every command stops with exit code 1, because somebody could swap what is there. If you had moved a part
  such as `store/` to another disk with a link, move the whole vault instead: the vault folder itself may be a link.
- **A program that does not answer.** If you need more than two minutes to type the passphrase of a key, the command stops with exit code 2. Nothing is damaged; run it again.
- **Two names, one person.** An author who also has a trusted checker's key under another name is not noticed.
- **Two different claims with one number.** Somebody with a shell can seal two claims under one number and give each to another person. The owner's
  `claim list` shows it. A reader with one file cannot see it, and `claim check` says so. Readers can compare the fingerprints.
- **What has no seal yet can vanish.** If a seal cannot be made, for example because the disk is full, the command says NOT YET SEALED and gives
  exit code 3. Until `python3 -m vault seal` has worked, that record can be taken out and nobody would notice.
- **Evidence is only compared while it can be read.** If the file of a lesson is gone, nothing is said against the lesson. If it is there but too big (over
  256 MB), not readable or no ordinary file, the lesson does not load.
- **What you shared is out.** A shared key cannot be called back, and `destroy` does not reach copies or backups.
- **Text in memory is marked as data, not orders.** A model may still be swayed by it. Checkers should read a lesson with that in mind.
- Without a key one can see how many pieces a session has, how big they are, and the times in the records, also after `destroy`. The row
  numbers in a shared folder also show how many other records you sealed in between.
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
1.2), and for verdicts `ssh-keygen`. The tour, and outside stamps, also need `pip install -r app/requirements-stamp.txt`. Get age from <https://github.com/FiloSottile/age/releases>, or with
`go install filippo.io/age/cmd/...@v1.3.2`. If the tools are not on the PATH, set `DONE_VAULT_TOOLS` to their folder.

`python3 -m vault tour` walks through the whole path by itself. It uses the same code as a real vault, except that its stamp servers and its
"Bitcoin" are a stand-in on your own machine, so its stamp is practice and proves nothing outside.

To do it by hand, run this from the top folder of this repository. It uses a throw-away vault.

```
export DONE_VAULT=/tmp/try/vault && mkdir -p /tmp/try/usb
python3 -m vault init --recovery /tmp/try/usb/recovery.key

printf 'building\nDB_PASSWORD=blue-Lamp-42\ndone, 12 tests pass\n' > /tmp/try/log.txt
python3 -m vault scan /tmp/try/log.txt           # what would be removed
python3 -m vault add /tmp/try/log.txt            # locks it; prints the session's id
python3 -m vault list
ID=$(COLUMNS=999 python3 -m vault list | cut -d' ' -f1)     # COLUMNS: so that a long path is not broken into a second line
echo 'one more line' >> /tmp/try/log.txt
python3 -m vault close $ID                       # locks the rest
python3 -m vault read $ID                        # the password is gone
python3 -m vault verify $ID                      # RESULT   The same as what was sealed.

printf x >> /tmp/try/vault/store/$ID/000002.age  # now spoil the second piece
python3 -m vault verify $ID                      # CHANGED  piece 2 was changed
```

`verify` and `read` take the id of a session in this vault, or a folder that somebody shared. If there are both under one name, the vault's own session is
meant; for the folder, write `./NAME`.

A "done", with a checker of your own:

```
printf 'working\n12 tests pass\n' > /tmp/try/log2.txt
python3 -m vault add /tmp/try/log2.txt
S=$(COLUMNS=999 python3 -m vault list | tail -1 | cut -d' ' -f1)
python3 -m vault done "All 12 tests pass: pytest -q" --author my-agent --session $S --commit 4b825dc642cb6eb9a060e54bf8d69288fbee4904
python3 -m vault claim verify 1                  # Verdict: NONE YET
ssh-keygen -q -t ed25519 -N '' -f /tmp/try/amy
python3 -m vault memory trust amy /tmp/try/amy.pub
python3 -m vault claim verdict 1 --verdict failed --checker amy --key /tmp/try/amy --how "ran it: 11 pass"
python3 -m vault claim list                      # verdict FAILED
python3 -m vault claim give 1 /tmp/try/claim.json
sed -i 's/All 12 tests/All 99 tests/' /tmp/try/claim.json
python3 -m vault claim check /tmp/try/claim.json   # CHANGED  the words of claim 1 are not the ones that were sealed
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
gone, nothing is locked until you name it again or say `--known none`. The values named for any session are also taken out of every claim, verdict
and lesson, also after that session was destroyed; there you get a warning if the file is gone. (A version before this one forgot the file when a session was
destroyed. If you destroyed one with it, name the file again for another session.)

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
| `seal_done` | Locks what is new in the running session, then seals the agent's "done" with the commit, the repository and the session, before anyone checks it |
| `save_lesson` | Writes a lesson down as **not checked** |
| `load_memory` | The checked lessons, within a size limit. With `seen`, it refuses a memory from which later blocks were cut off |
| `verify_record` | Is this claim, session or memory unchanged? For a claim also: what is its verdict? |

Trusting a checker, giving a verdict, stamping, sharing and destroying are not in it. Those are commands for a person. The author's name comes
from your settings, so an agent cannot pick another one through the connector. One author can have at most 100 lessons waiting for a check.

## A sealed "done"

The record of a claim holds: a salted fingerprint of its words, the session, the pieces of the log it covers (those locked since the last claim
of that session, or none), the session's newest record, the repository and commit as the agent gave them, who said it, and when. The words lie beside it,
in `done/words/`, with likely secrets taken out. A corrected claim is a new record; the old one stays.

- The **commit** is its full id, 40 or 64 characters (`git rev-parse HEAD`). For 7 characters, another commit that fits was made in under a minute.
- The **repository** is a name or an address without spaces, such as `owner/name` or `git@example.org:owner/name.git`. An address with a `?`, or with
  anything but `git` before the `@`, is refused, because access tokens stand there. A token elsewhere in the path is only found if it looks like one.
- If the claim **replaces** another one, or its words are or look the same as those of an earlier one, you are told what became of that one, and so is the
  checker. Those that failed come first. At most 20 are named, and the rest is counted.
- The words are 8 to 2,000 characters, and all of them are always shown. How a verdict was reached is said in at most 300. Longer text is refused, not cut.

A **verdict** is a record too. It repeats what the claim's record says and is signed with the checker's key, so it fits no other claim. Its
checker must be trusted (`memory trust`, the same list as for lessons) and must not be the author. `claim list` shows for each claim `NONE YET`,
`PASSED`, `FAILED`, or `CHANGED` if anything about it is not what was sealed. It looks as closely as `claim verify`. A verdict on a changed claim is
refused before anything is signed. A checker's last word counts, and one failure outweighs a pass by somebody else. With `--evidence` you can name a file,
whose fingerprint is kept, made with a salt, because the contents of a short file could be found by guessing. The salt stays in `done/evidence/`; you are told how somebody can
compare if you give it to them. If that file is a verdict row of the app (`python3 -m app receipt`), it must name the claim's commit and repository and say the same
as you. The row's own proof is not checked there; use `python3 -m app.verify row` for that.

**What the output means.**

| It says | It shows | It does not show |
|---|---|---|
| "by the clock of the machine that sealed it" | to you: this claim has not changed since it was sealed on your machine | anything to anyone else |
| "its outside stamp is only promised so far" | the same: anybody can type such a promise | |
| "Bitcoin block N", with a date | to anyone: this claim existed by that date and has not changed since | that the claim is true, or that it was not made earlier |
| "its number was not looked up" | the same. The block is known from an earlier look, but only an explorer that you name now can say which number it has | |
| "signs in them that nobody would see" | the words hold blank-looking or invisible signs; they are shown without them | that you read all that was sealed |
| "(cut short)" behind the quotation marks | only the beginning is shown here, as in `claim list` | the rest: `claim verify` shows it |
| "more than one alphabet" | letters of two alphabets stand in one word, so one may look like another | that anything is wrong |
| "a SHORT id" | an older version of this tool took a commit id that is not in full | which commit is meant: another one can be made that fits |
| "the kept stamps end before it" | the copy of the stamps you laid beside it is older than this record | that this is the first claim with its number |
| "does not count" | somebody signed a verdict, and it is not from a checker whom you trust | |
| text in quotation marks | what somebody typed | that any of it is so |

**Exit codes** of `verify`, `claim list`, `claim verify`, `claim check`, `claim verdict` and `memory verify`: 1 changed, 3 no sign of a change but something is not
protected, not sealed or not there, or a date has no support, 0 unchanged, 2 it could not be done. `list` gives 1 if something was removed as a whole. An
empty `claim list` gives 3, because a list that somebody emptied looks the same. The codes say nothing about the verdict: a claim that FAILED its
check and is unchanged gives 0.

**Claims sealed by earlier versions** still hold, with the same exit codes. Some things read differently now: a short commit id is called short, a
repository with spaces stands in quotation marks, and a claim made when nothing new was locked says that an earlier claim covered that piece already.
Words with invisible signs in them give 3. A date shows the block's hash, and its number only when you name an explorer. The evidence of older verdicts was kept as a plain SHA-256,
which can be guessed if the file was short. A reader with an older version sees a new verdict with evidence as CHANGED: they need this version.

**One false CHANGED cannot be mended.** Before this version, a `close` while `watch` was still running could lock one more piece after the end. Such a session says so
for ever, because nobody can tell it from a cheat any more. Now all commands on a vault wait for each other. Stop a `watch` of an older version before you go on with this one.

**Giving one away.** `claim give N FILE` writes one file with the claim, its words, the session's record it names, its verdicts and all proofs.
If another claim replaces it, the record of that one is in the file too, with its repository and commit; you are told.
The reader runs `claim check FILE --explorer URL`, and needs neither your vault nor you. A reader cannot tell what you left out, such as a failed
verdict, and the output says so. The reader names the checkers they trust with `--checker KEY.pub`. Only those keys count, under the reader's own names
for them, which are the names of the key files. A name or comment inside a key file is not used. What the claim file says about keys and names is shown, not believed. With `--session FOLDER` the whole shared session is
checked too. A file with anything in it that this tool does not write there counts as changed.

### Breaking it on purpose

Five ways to cheat with a claim, each made in a vault where everything was stamped. The tests make every one of them again
(`tests/test_done.py`, `TABLE`).

| What was done | With an editor | Also linked up and sealed again | Whole history rebuilt and stamped anew, nobody kept anything | The same, but somebody kept a copy of the stamps |
|---|---|---|---|---|
| edited after sealing | CHANGED | CHANGED | missed | CHANGED |
| dated back | CHANGED | CHANGED | DATE | CHANGED |
| moved to another session | CHANGED | CHANGED | missed | CHANGED |
| verdict put on another claim | CHANGED | CHANGED | NO VERDICT | CHANGED |
| deleted | CHANGED | CHANGED | missed | CHANGED |

*DATE*: the tool says that nothing supports the claim's date. *NO VERDICT*: the verdict is shown as one that does not count, because its signature
does not fit. *Missed*: it looks like an honest claim that nobody has checked yet. So the third column is what you can do to others, or an agent
with a shell to you, if nobody keeps a copy of the stamps.

### The outside stamp

Off by default. Look first; this sends nothing and shows every byte that would go out:

```
python3 -m vault stamp
```

If you agree, this sends exactly what was shown, and nothing that was written since. What was shown once stays the same until it is sent, also if somebody runs
`stamp` again in between:

```
DONE_VAULT_STAMP=opentimestamps python3 -m vault stamp --send
```

- 32 bytes go to the public OpenTimestamps servers. No text, name, session or commit is in them, and they cannot be turned back into any. The
  servers see your internet address and the time. A further fingerprint goes into the Bitcoin chain, where it stays for ever.
- It costs nothing and needs no account, wallet or key.
- It takes some hours. Run the second command again later: it asks for the finished proof. If there is none after a day, it sends the same 32 bytes again.
- Then name a block explorer once: `claim verify N --explorer https://blockstream.info/api`. It is asked for a Bitcoin block by its number and
  told nothing else. The block's header is kept in the vault, so later looks need no network. They give the date and the block's hash; only an explorer
  that you name each time gives its number.
- **Give somebody else a copy of `history/stamps/`** in the vault. It names nothing of yours. Against you, only a copy you cannot reach counts.
  `--stamps FOLDER` lays it beside the vault or beside a claim file. Copy it again after each new stamp: a copy says nothing about what came later.

There is no timer: nothing is stamped unless you run the command. **Not tried:** the real servers and a real explorer. The tests use the stand-in
from `app/`, spoken to with the real library. The history is the one of the app, so `python3 -m app.verify history --data VAULT/history` reads it too.

## How memory decides

A **lesson** block holds one statement, a link to its evidence, its author, what it builds on, and the fingerprint of the block before. A
**verdict** block repeats all of that, and adds the verdict, the checker, the evidence file as it was then, and which lesson it cancels. It is
signed. Nothing is edited; everything else is a new block.

A lesson loads as a fact only if all of this holds:

1. The whole chain is unbroken, its own blocks have a seal, and no block is missing that was sealed or that this machine has seen before.
2. A trusted checker who is not the author has passed it, and no trusted checker has it as failed.
3. It is not cancelled, and nobody has objected since it was passed. Anyone may object; only a trusted checker can end the matter.
4. Everything it builds on is a fact too.
5. Its evidence, if it was a file on this machine when it was saved or checked, has not changed since, and can still be read. If the file is not there now,
   nothing is said against the lesson. Web addresses are not looked at. You are told when nobody watches the evidence.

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
deleted: it then loads as empty. On the machine with the sealed history, `memory verify` and `list` do say that something is gone.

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
about 1.8 seconds of processor time to clean, lock and seal (measured with an earlier, simpler seal); 0.04 seconds to unlock and check; 0.23 MB stored in pieces of 256 KB, or 0.43 MB in
pieces of 8 KB. Every piece carries about 1.7 KB of lock, so many tiny pieces cost space. The detector took something out 150 times, 6 for
each MB. The author looked at the most frequent ones and nearly all were false alarms, such as links and file names. Nobody knows how many
real secrets were in those logs, so nothing can be said about misses there.

**Tokens.** The index of a memory with 100 made-up lessons is 5,937 bytes and shows 31 of the 100; the rest are found with `--about WORD`. Before long lines were broken with
a mark it was 5,850 bytes, 2,379 tokens, and showed 32; the tokens were not counted again. The middle one of the 23 logs had filled 166,863 tokens of its model's context by its own count. So loading the memory costs
about a seventieth of rereading one such session. This says nothing about whether the lessons are as useful as the session. That was not
measured. Checking and loading those 100 lessons took 1.0 seconds.

**The sealed history.** Sealing takes about 5 ms for each record. One "done" with its session takes 0.2 seconds in a vault with 1,000 sealed records
and 0.9 seconds with 10,000, because the whole history is checked first. This was on a busy machine.

**Two attacks.** Another AI agent, which had not written this code, attacked the claims and wrote down 22 findings, 4 of them blocking. For
example, whole lines of a report could be forged, and a damaged sealed history hid deletions. After the repairs a second one attacked everything again and found 19 more,
2 of them blocking: a second key for a checker that no list showed, and honest sessions that became CHANGED for good. For each finding there is now a test that was red
before it was mended (`tests/test_attacks.py`, `tests/test_attacks_2.py`). The repairs were made by the side that wrote the code, and nobody else has attacked the
second ones yet. Two rounds found about 20 each, so expect that a third would find some as well.

To leave less to attack, some things were taken out: names and comments inside key files, `--headers FILE`, block numbers kept in the vault, and text that is longer than what is shown.

**The tests of the claims.** 102 checks in the code were switched off, one at a time (`results/claim_mutants.json`). The tests missed
6 when there were 35 of these, 6 again after the first repairs, when there were 73, and 3 after the second. Tests for those were written, and now each of the 102 turns a test red.
The author of the code chose them, so this is no proof that nothing else is missing.

Not measured: any effect on an agent's work; other machines; logs from other tools than Claude Code. The connector was tried with the official
Python client and once with a real Claude Haiku session.

Recount: `python3 -m vault.tests.mutants` (slow), `python3 -m vault.measure history 1000`, `python3 -m vault.measure secrets vault/results/planted_*.json.gz`, `python3 vault/results/rescore.py` (first looks), and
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
a missing end is noticed. `history` is the fingerprint of the chain's first record, or for the claims a fixed one, so that it is also noticed when all of
them are gone. A sealer that cannot list may answer `None`; then a missing end is noticed only by a machine that has seen it. If its own books
were changed it must raise `SealError`, never answer `None`: that is reported as a change.

Two sealers are here. `SealedHistory` keeps rows in a database of the vault's own, with the code of `app/`. `Carried` is for a reader who was given proofs.
Only fingerprints of whole records are handed over, never text. Every record has a random salt, so nobody who sees only the sealer's side can find the
text by guessing. Whoever has the record has the salt too. The fingerprint of a whole log (`log-line ID`) uses the same formula as the sealed history in
`app/`, so the same line works in a commit message there.

## Files

| File | What is in it |
|---|---|
| `redact.py` | Finding likely secrets |
| `age.py` | Calls the published age programs. There is no cryptography of our own |
| `sessions.py` | Pieces, keys, notes, sharing, destroying, recovering, checking |
| `chain.py`, `seals.py`, `base.py` | Numbered records, the sealer agreement, small helpers |
| `memory.py`, `done.py` | Lessons and their verdicts; sealed "done" claims and theirs |
| `votes.py`, `votes_cli.py`, `votes_plain.py`, `votes_tour.py`, `votes_drill.py` | Sealed blind votes, see [VOTES.md](VOTES.md) |
| `tour.py` | The whole path once, on a made-up session |
| `connector.py` | The MCP server |
| `storage.py` | Storage places and prices |
| `measure.py`, `results/` | The measurements above |

Tests: `python3 -m pytest vault/tests`. They stop with a message if age 1.3 is missing. A test fails if any Python program in it, the commands
and the connector included, tries to use the network. Tests with the stand-in for the stamp servers may use `127.0.0.1`, and nothing else. The `age` and `ssh-keygen` programs are not watched.
